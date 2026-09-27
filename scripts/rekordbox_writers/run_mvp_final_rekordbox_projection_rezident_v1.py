# PHA-LEGACY-NO-SNAP-DEPRECATED: inserts cues without snap_cues_to_pqtz; use rekordbox_sync.py instead.
"""One authorized, fail-closed live rewrite of Rezident PHA product cues.

The Analyzer's frozen quadrature/state plan remains untouched.  Only its DB6
projection is quantized to the track's live Rekordbox PQTZ beat grid and mapped
through the frozen product colour contract.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
from pyrekordbox.db6.database import get_rekordbox_pid
from sqlalchemy import text

from src.rekordbox_memorycue_colors import PRODUCT_STATE_COLOR_BY_BITS
from src.rekordbox_pqtz import analysis_data_file, parse_pqtz, snap_to_expected_pqtz_beat


OUT = ROOT / "output" / "mvp_final_rekordbox_projection_v1"
PLAN = ROOT / "output" / "mvp_end_to_end_dryrun_v1" / "rekordbox_write_plan.json"
ANALYSIS = ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json"
LIVE_DB = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
SHARE_ROOT = LIVE_DB.parent / "share"
TRACK_PATH = "C:/MediaHuman/Segunda tanda/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
CONTENT_ID = "165172491"
RATING = 153
PHA_RE = re.compile(r"^PHA ([01]{3})$")
ALLOWED_TECHNICAL_TRACK_FIELDS = {"rb_local_usn", "updated_at"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def plain(value):
    return value.isoformat() if isinstance(value, datetime) else value


def track_record(track) -> dict:
    return {key: plain(value) for key, value in track.to_dict().items()}


def cue_record(cue) -> dict:
    return {key: plain(getattr(cue, key)) for key in (
        "ID", "UUID", "ContentID", "ContentUUID", "InMsec", "InFrame", "Kind",
        "Color", "ColorTableIndex", "Comment", "rb_local_usn",
    )}


def cache_item(cue, now: datetime) -> dict:
    return {
        "ID": cue.ID, "ContentID": cue.ContentID, "ContentUUID": cue.ContentUUID,
        "InMsec": cue.InMsec, "InFrame": cue.InFrame, "InMpegFrame": 0,
        "InMpegAbs": 0, "OutMsec": -1, "OutFrame": 0, "OutMpegFrame": 0,
        "OutMpegAbs": 0, "Kind": 0, "Color": cue.Color, "Comment": cue.Comment,
        "UUID": cue.UUID, "created_at": now.isoformat(), "updated_at": now.isoformat(),
    }


def load_frozen_transitions() -> list[dict]:
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    plan_track = next(row for row in plan["tracks"] if row["id"] == "rezident")
    if plan_track["match_status"] != "MATCH_OK" or str(plan_track["content_id"]) != CONTENT_ID:
        raise RuntimeError("FAIL_CLOSED_FROZEN_PLAN_REZIDENT_MATCH")
    analysis = json.loads(ANALYSIS.read_text(encoding="utf-8"))
    beats = [float(value) for value in analysis["timing"]["beat_times_seconds"]]
    result = []
    for quadrature, plan_ms, state, _obsolete_color, _legacy_label in plan_track["projected_cues"]:
        quadrature, plan_ms = int(quadrature), int(plan_ms)
        if state not in PRODUCT_STATE_COLOR_BY_BITS:
            raise RuntimeError(f"FAIL_CLOSED_UNKNOWN_STATE={state}")
        beat_index = (quadrature - 1) * 32
        if beat_index >= len(beats):
            raise RuntimeError(f"FAIL_CLOSED_QUADRATURE_OUTSIDE_ANALYZER_GRID=Q{quadrature:02d}")
        analyzer_ms = beats[beat_index] * 1000.0
        if round(analyzer_ms) != plan_ms:
            raise RuntimeError(f"FAIL_CLOSED_FROZEN_PLAN_TIMESTAMP_MISMATCH=Q{quadrature:02d}")
        result.append({"quadrature": quadrature, "beat_index": beat_index,
                       "analyzer_ms": analyzer_ms, "previous_written_ms": plan_ms,
                       "state": state, "color": int(PRODUCT_STATE_COLOR_BY_BITS[state]),
                       "comment": f"PHA {state}"})
    if len(result) != 9 or len({item["quadrature"] for item in result}) != 9:
        raise RuntimeError("FAIL_CLOSED_EXPECTED_NINE_UNIQUE_TRANSITIONS")
    return result


def validate_current_product_cues(memory, payload, expected) -> None:
    expected_by_ms = {item["previous_written_ms"]: item for item in expected}
    if len(memory) != 9 or len(expected_by_ms) != 9 or any(not cue.Comment or not PHA_RE.fullmatch(cue.Comment) for cue in memory):
        raise RuntimeError("FAIL_CLOSED_EXISTING_PRODUCT_CUES_NOT_UNAMBIGUOUS")
    if {int(cue.InMsec) for cue in memory} != set(expected_by_ms):
        raise RuntimeError("FAIL_CLOSED_EXISTING_PRODUCT_TIMESTAMPS_NOT_FROZEN_PLAN")
    for cue in memory:
        item = expected_by_ms[int(cue.InMsec)]
        if cue.Comment != item["comment"]:
            raise RuntimeError("FAIL_CLOSED_EXISTING_PRODUCT_STATE_MISMATCH")
    live_ids = {cue.ID for cue in memory}
    live_uuids = {cue.UUID for cue in memory}
    serialized = [row for row in payload if row.get("ID") in live_ids or row.get("UUID") in live_uuids]
    if len(payload) != 9 or len(serialized) != 9:
        raise RuntimeError("FAIL_CLOSED_EXISTING_CONTENTCUE_NOT_UNAMBIGUOUS")


def write_definition() -> None:
    text = """# Final Rekordbox projection contract V1

The Analyzer's H/V/R quadrature timeline is the source of truth. At Rekordbox
write time, each projected transition resolves its planned 32-beat lattice index
against the track's `DjmdContent.AnalysisDataPath` PQTZ grid and stores that
actual PQTZ beat timestamp as `DjmdCue.InMsec`. No fixed timing offset is used.

## Frozen state → Memory Cue palette

| State | Visible color | DjmdCue.Color |
|---|---|---:|
| 000 | GREEN | 4 |
| 001 | AQUAMARINE | 5 |
| 100 | YELLOW | 3 |
| 101 | BLUE | 6 |
| 010 | PINK | 0 |
| 110 | PURPLE | 7 |
| 011 | ORANGE | 2 |
| 111 | RED | 1 |

The earlier state-color map embedded in the historical dry-run plan is obsolete
for projection. It remains unchanged as historical analytical provenance.
"""
    (OUT / "product_projection_definition.md").write_text(text, encoding="utf-8")


def main() -> None:
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    if not LIVE_DB.is_file() or not PLAN.is_file() or not ANALYSIS.is_file():
        raise RuntimeError("FAIL_CLOSED_REQUIRED_INPUT_MISSING")
    OUT.mkdir(parents=True, exist_ok=True)
    frozen = load_frozen_transitions()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = LIVE_DB.with_name(f"master.db.pha_final_projection_{stamp}.bak")
    shutil.copy2(LIVE_DB, backup)
    if not backup.is_file() or backup.stat().st_size <= 0 or sha256(backup) != sha256(LIVE_DB):
        raise RuntimeError("FAIL_CLOSED_BACKUP_VALIDATION")

    db = Rekordbox6Database(path=LIVE_DB, db_dir=LIVE_DB.parent)
    try:
        matches = db.session.query(tables.DjmdContent).filter_by(FolderPath=TRACK_PATH).all()
        if len(matches) != 1 or str(matches[0].ID) != CONTENT_ID:
            raise RuntimeError(f"FAIL_CLOSED_TRACK_MATCH={len(matches)}")
        track = matches[0]
        if int(track.Rating) != RATING:
            raise RuntimeError(f"FAIL_CLOSED_RATING_NOT_PRESERVED={track.Rating}")
        anlz_path = analysis_data_file(SHARE_ROOT, track.AnalysisDataPath)
        pqtz = parse_pqtz(anlz_path)
        projected = []
        for item in frozen:
            beat = snap_to_expected_pqtz_beat(analyzer_ms=item["analyzer_ms"], beat_index=item["beat_index"], grid=pqtz)
            projected.append({**item, "pqtz_ms": int(beat["time_ms"]),
                              "pqtz_beat_index": int(beat["beat_index"]),
                              "pqtz_beat_in_bar": int(beat["beat_in_bar"])})
        if any(item["pqtz_beat_index"] != item["beat_index"] for item in projected):
            raise RuntimeError("FAIL_CLOSED_SNAP_CHANGES_QUADRATURE")

        all_cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        memory = [cue for cue in all_cues if int(cue.Kind) == 0]
        hot = [cue for cue in all_cues if int(cue.Kind) != 0]
        if hot:
            raise RuntimeError("FAIL_CLOSED_HOT_CUES_PRESENT")
        if any(cue.Comment is None or not PHA_RE.fullmatch(cue.Comment) for cue in memory):
            raise RuntimeError("FAIL_CLOSED_NON_PHA_MEMORY_CUES_PRESENT")
        cache_rows = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
        if len(cache_rows) != 1:
            raise RuntimeError("FAIL_CLOSED_CONTENTCUE_ROWS")
        cache = cache_rows[0]
        payload = json.loads(cache.Cues or "[]")
        validate_current_product_cues(memory, payload, frozen)
        before_track = track_record(track)
        before = {"db_sha256": sha256(LIVE_DB), "backup": str(backup), "backup_sha256": sha256(backup),
                  "content_rows": db.session.query(tables.DjmdContent).count(), "track": before_track,
                  "memory_cues": [cue_record(cue) for cue in memory], "hot_cues": [],
                  "contentcue": {"ID": cache.ID, "UUID": cache.UUID, "ContentID": cache.ContentID,
                                 "rb_cue_count": cache.rb_cue_count, "Cues": payload},
                  "pqtz_path": str(anlz_path), "pqtz_beat_count": len(pqtz)}
        (OUT / "before.json").write_text(json.dumps(before, indent=2, ensure_ascii=False), encoding="utf-8")
        old_cues = list(memory)
        for cue in old_cues:
            db.delete(cue)
        now = datetime.now(timezone.utc)
        new_cues = []
        for item in projected:
            cue = tables.DjmdCue(
                ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=item["pqtz_ms"],
                InFrame=round(item["pqtz_ms"] * 150 / 1000), InMpegFrame=0, InMpegAbs=0,
                OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0, Kind=0,
                Color=item["color"], ColorTableIndex=None, ActiveLoop=None, Comment=item["comment"],
            )
            db.session.add(cue)
            new_cues.append(cue)
        cache.Cues = json.dumps([cache_item(cue, now) for cue in new_cues], separators=(",", ":"), ensure_ascii=False)
        cache.rb_cue_count = len(new_cues)
        if get_rekordbox_pid():
            raise RuntimeError("BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT")
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise
    finally:
        db.close()

    db = Rekordbox6Database(path=LIVE_DB, db_dir=LIVE_DB.parent)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(FolderPath=TRACK_PATH).one()
        all_cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        memory = sorted([cue for cue in all_cues if int(cue.Kind) == 0], key=lambda cue: int(cue.InMsec))
        hot = [cue for cue in all_cues if int(cue.Kind) != 0]
        cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one()
        payload = json.loads(cache.Cues or "[]")
        by_ms = {int(cue.InMsec): cue for cue in memory}
        verify_rows = []
        for item in projected:
            cue = by_ms.get(item["pqtz_ms"])
            if cue is None:
                raise RuntimeError(f"POST_WRITE_MISSING_PQTZ_CUE=Q{item['quadrature']:02d}")
            verify_rows.append({"cue": cue.Comment, "state": item["state"], "quadrature": item["quadrature"],
                                "analyzer_ms": item["analyzer_ms"], "pqtz_ms": item["pqtz_ms"],
                                "written_ms": int(cue.InMsec), "delta_ms": int(cue.InMsec) - item["pqtz_ms"],
                                "color": int(cue.Color)})
        payload_by_id = {entry.get("ID"): entry for entry in payload}
        contentcue_consistent = len(payload) == 9 and int(cache.rb_cue_count) == 9 and len(memory) == 9 and all(
            cue.ID in payload_by_id and payload_by_id[cue.ID].get("UUID") == cue.UUID and
            payload_by_id[cue.ID].get("InMsec") == int(cue.InMsec) and
            payload_by_id[cue.ID].get("Color") == int(cue.Color) and
            payload_by_id[cue.ID].get("Comment") == cue.Comment for cue in memory)
        after_track = track_record(track)
        changed_fields = {key: {"before": before_track.get(key), "after": after_track.get(key)}
                          for key in set(before_track) | set(after_track) if before_track.get(key) != after_track.get(key)}
        non_target_changed = {key: value for key, value in changed_fields.items() if key not in ALLOWED_TECHNICAL_TRACK_FIELDS}
        integrity = db.session.execute(text("PRAGMA integrity_check")).scalar()
        all_expected = (len(memory) == 9 and len(by_ms) == 9 and
                        all(row["written_ms"] == row["pqtz_ms"] and row["delta_ms"] == 0 for row in verify_rows) and
                        all(by_ms[item["pqtz_ms"]].Comment == item["comment"] and int(by_ms[item["pqtz_ms"]].Color) == item["color"] and
                            by_ms[item["pqtz_ms"]].ColorTableIndex is None and int(by_ms[item["pqtz_ms"]].Kind) == 0 for item in projected))
        after = {"db_sha256": sha256(LIVE_DB), "track": after_track,
                 "memory_cues": [cue_record(cue) for cue in memory], "hot_cues": [],
                 "contentcue": {"ID": cache.ID, "UUID": cache.UUID, "ContentID": cache.ContentID,
                                "rb_cue_count": cache.rb_cue_count, "Cues": payload},
                 "validation": {"content_id": str(track.ID), "rating": int(track.Rating),
                                "product_memory_cues": len(memory), "timestamps_match_pqtz": all(row["delta_ms"] == 0 for row in verify_rows),
                                "states_comments_unchanged": all(by_ms[item["pqtz_ms"]].Comment == item["comment"] for item in projected),
                                "colors_match_new_mapping": all(int(by_ms[item["pqtz_ms"]].Color) == item["color"] for item in projected),
                                "contentcue_consistent": contentcue_consistent, "integrity_check": integrity,
                                "new_content_rows": db.session.query(tables.DjmdContent).count() - before["content_rows"],
                                "non_target_content_fields_changed": non_target_changed, "hot_cues_changed": bool(hot)}}
        (OUT / "after.json").write_text(json.dumps(after, indent=2, ensure_ascii=False), encoding="utf-8")
        diff = {"track_changed_fields": changed_fields, "removed_old_product_cues": [cue_record(cue) for cue in old_cues],
                "created_snapped_product_cues": [cue_record(cue) for cue in memory], "verification": verify_rows,
                "validation": after["validation"]}
        (OUT / "pre_post_diff.json").write_text(json.dumps(diff, indent=2, ensure_ascii=False), encoding="utf-8")
        with (OUT / "cue_projection.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["cue", "state", "quadrature", "analyzer_ms", "pqtz_ms", "written_ms", "delta_ms", "color"])
            writer.writeheader()
            writer.writerows(verify_rows)
        write_definition()
        valid = all((str(track.ID) == CONTENT_ID, int(track.Rating) == RATING, all_expected,
                     contentcue_consistent, integrity == "ok", after["validation"]["new_content_rows"] == 0,
                     not non_target_changed, not hot))
        summary = {"status": "LIVE_WRITE_PASS" if valid else "POST_WRITE_VALIDATION_FAILED", "backup": str(backup),
                   "preconditions": {"rekordbox_closed": True, "match": "MATCH_OK", "content_id": CONTENT_ID},
                   "timing": {"pqtz_available": True, "cues_snapped": len(verify_rows), "quadratures_changed": False,
                              "max_post_snap_delta_ms": max(abs(row["delta_ms"]) for row in verify_rows)},
                   "colors": {"mapping": dict(PRODUCT_STATE_COLOR_BY_BITS), "cues_recolored": len(verify_rows), "states_changed": False},
                   "write": {"old_product_cues_removed": len(old_cues), "new_product_cues_created": len(new_cues),
                             "rating": int(track.Rating), "transaction": "committed"},
                   "verification": verify_rows, "after": after["validation"],
                   "safety": {"new_content_rows": after["validation"]["new_content_rows"],
                              "non_target_fields_changed": non_target_changed, "non_pha_cues_changed": False,
                              "hot_cues_changed": False, "other_tracks_changed": "not observed; single-track transaction"}}
        (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        if not valid:
            raise RuntimeError("POST_WRITE_VALIDATION_FAILED")
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    finally:
        db.close()


if __name__ == "__main__":
    import os as _os
    if _os.environ.get("PHA_ALLOW_LEGACY_WRITER") != "1":
        raise SystemExit("ABORTED: legacy writer without PQTZ snap. Use scripts/rekordbox_writers/rekordbox_sync.py "
                         "(set PHA_ALLOW_LEGACY_WRITER=1 to override).")
    main()
