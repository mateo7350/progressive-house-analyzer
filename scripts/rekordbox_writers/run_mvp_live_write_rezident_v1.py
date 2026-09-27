# PHA-LEGACY-NO-SNAP-DEPRECATED: inserts cues without snap_cues_to_pqtz; use rekordbox_sync.py instead.
"""One authorized, fail-closed live DB6 write for the Rezident MVP validation."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text
from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
from pyrekordbox.db6.database import get_rekordbox_pid

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "mvp_live_write_rezident_v1"
PLAN = ROOT / "output" / "mvp_end_to_end_dryrun_v1" / "rekordbox_write_plan.json"
LIVE_DB = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
TRACK_PATH = "C:/MediaHuman/Segunda tanda/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
CONTENT_ID = "165172491"
QUAD_RE = re.compile(r"^PHA QUAD (?:0[1-9]|1[0-9]|2[0-3])$")
ALLOWED_TRACK_FIELDS = {"Rating", "rb_local_usn", "updated_at"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def plain(value):
    return value.isoformat() if isinstance(value, datetime) else value


def track_record(track):
    return {key: plain(value) for key, value in track.to_dict().items()}


def cue_record(cue):
    return {key: plain(getattr(cue, key)) for key in (
        "ID", "UUID", "ContentID", "ContentUUID", "InMsec", "InFrame", "Kind",
        "Color", "ColorTableIndex", "Comment", "rb_local_usn",
    )}


def cache_item(cue, now):
    return {
        "ID": cue.ID, "ContentID": cue.ContentID, "ContentUUID": cue.ContentUUID,
        "InMsec": cue.InMsec, "InFrame": cue.InFrame, "InMpegFrame": 0,
        "InMpegAbs": 0, "OutMsec": -1, "OutFrame": 0, "OutMpegFrame": 0,
        "OutMpegAbs": 0, "Kind": 0, "Color": cue.Color, "Comment": cue.Comment,
        "UUID": cue.UUID, "created_at": now.isoformat(), "updated_at": now.isoformat(),
    }


def expected_cues():
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    rezident = next(track for track in plan["tracks"] if track["id"] == "rezident")
    if rezident["match_status"] != "MATCH_OK" or str(rezident["content_id"]) != CONTENT_ID:
        raise RuntimeError("WRITE_PLAN_REZIDENT_MATCH_NOT_OK")
    cues = []
    for quadrature, in_msec, state, color, _old_comment in rezident["projected_cues"]:
        if color != plan["color_mapping"][state]:
            raise RuntimeError("WRITE_PLAN_COLOR_MISMATCH")
        cues.append({"quadrature": quadrature, "in_msec": in_msec, "state": state,
                     "color": color, "comment": f"PHA {state}"})
    if len(cues) != 9 or len({cue["in_msec"] for cue in cues}) != 9:
        raise RuntimeError("WRITE_PLAN_EXPECTED_NINE_UNIQUE_TIMESTAMPS")
    return cues


def main():
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    if not PLAN.is_file() or not LIVE_DB.is_file():
        raise RuntimeError("PLAN_OR_LIVE_DB_MISSING")
    OUT.mkdir(parents=True, exist_ok=True)
    expected = expected_cues()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = LIVE_DB.with_name(f"master.db.pha_mvp_rezident_{stamp}.bak")
    shutil.copy2(LIVE_DB, backup)
    if not backup.is_file() or backup.stat().st_size <= 0 or sha256(backup) != sha256(LIVE_DB):
        raise RuntimeError("BACKUP_VALIDATION_FAILED")

    db = Rekordbox6Database(path=LIVE_DB, db_dir=LIVE_DB.parent)
    try:
        matches = db.session.query(tables.DjmdContent).filter_by(FolderPath=TRACK_PATH).all()
        if len(matches) != 1 or str(matches[0].ID) != CONTENT_ID:
            raise RuntimeError(f"FAIL_CLOSED_REZIDENT_MATCHES={len(matches)}")
        track = matches[0]
        all_cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        memory = [cue for cue in all_cues if int(cue.Kind) == 0]
        hot = [cue for cue in all_cues if int(cue.Kind) != 0]
        pha_quads = [cue for cue in memory if cue.Comment and QUAD_RE.fullmatch(cue.Comment)]
        non_pha_memory = [cue for cue in memory if cue not in pha_quads]
        if len(memory) != 23 or len(pha_quads) != 23 or non_pha_memory or hot:
            raise RuntimeError("FAIL_CLOSED_UNIDENTIFIABLE_EXISTING_CUES")
        cache_rows = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
        if len(cache_rows) != 1:
            raise RuntimeError("FAIL_CLOSED_CONTENTCUE_ROWS")
        cache = cache_rows[0]
        payload = json.loads(cache.Cues or "[]")
        ids = {cue.ID for cue in pha_quads}
        uuids = {cue.UUID for cue in pha_quads}
        payload_pha = [item for item in payload if item.get("ID") in ids or item.get("UUID") in uuids]
        if len(payload) != 23 or len(payload_pha) != 23:
            raise RuntimeError("FAIL_CLOSED_CONTENTCUE_PHA_PAYLOAD")
        before_track = track_record(track)
        before = {
            "db_sha256": sha256(LIVE_DB), "backup": str(backup), "backup_sha256": sha256(backup),
            "content_rows": db.session.query(tables.DjmdContent).count(), "track": before_track,
            "memory_cues": [cue_record(cue) for cue in memory], "hot_cues": [cue_record(cue) for cue in hot],
            "contentcue": {"ID": cache.ID, "UUID": cache.UUID, "ContentID": cache.ContentID,
                           "rb_cue_count": cache.rb_cue_count, "Cues": payload},
        }
        (OUT / "before.json").write_text(json.dumps(before, indent=2, ensure_ascii=False), encoding="utf-8")
        for cue in pha_quads:
            db.delete(cue)
        now = datetime.now(timezone.utc)
        new_cues = []
        for item in expected:
            cue = tables.DjmdCue(
                ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=item["in_msec"],
                InFrame=round(item["in_msec"] * 150 / 1000), InMpegFrame=0, InMpegAbs=0,
                OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0, Kind=0,
                Color=item["color"], ColorTableIndex=None, ActiveLoop=None, Comment=item["comment"],
            )
            db.session.add(cue)
            new_cues.append(cue)
        cache.Cues = json.dumps([cache_item(cue, now) for cue in new_cues], separators=(",", ":"), ensure_ascii=False)
        cache.rb_cue_count = len(new_cues)
        track.Rating = 153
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
        memory = [cue for cue in all_cues if int(cue.Kind) == 0]
        hot = [cue for cue in all_cues if int(cue.Kind) != 0]
        cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one()
        payload = json.loads(cache.Cues or "[]")
        expected_by_ms = {item["in_msec"]: item for item in expected}
        actual_by_ms = {cue.InMsec: cue for cue in memory}
        timestamps_match = set(actual_by_ms) == set(expected_by_ms)
        states_match = timestamps_match and all(actual_by_ms[ms].Comment == expected_by_ms[ms]["comment"] for ms in expected_by_ms)
        colors_match = timestamps_match and all(actual_by_ms[ms].Color == expected_by_ms[ms]["color"] and actual_by_ms[ms].ColorTableIndex is None for ms in expected_by_ms)
        payload_by_id = {item.get("ID"): item for item in payload}
        contentcue_consistent = len(payload) == 9 and cache.rb_cue_count == 9 and all(
            cue.ID in payload_by_id and payload_by_id[cue.ID].get("UUID") == cue.UUID and
            payload_by_id[cue.ID].get("InMsec") == cue.InMsec and payload_by_id[cue.ID].get("Color") == cue.Color and
            payload_by_id[cue.ID].get("Comment") == cue.Comment for cue in memory)
        after_track = track_record(track)
        changed_fields = {key: {"before": before_track.get(key), "after": after_track.get(key)}
                          for key in set(before_track) | set(after_track) if before_track.get(key) != after_track.get(key)}
        non_target_changed = {key: value for key, value in changed_fields.items() if key not in ALLOWED_TRACK_FIELDS}
        integrity = db.session.execute(text("PRAGMA integrity_check")).scalar()
        after = {
            "db_sha256": sha256(LIVE_DB), "track": after_track,
            "memory_cues": [cue_record(cue) for cue in memory], "hot_cues": [cue_record(cue) for cue in hot],
            "contentcue": {"ID": cache.ID, "UUID": cache.UUID, "ContentID": cache.ContentID,
                           "rb_cue_count": cache.rb_cue_count, "Cues": payload},
            "validation": {"content_id": str(track.ID), "rating": track.Rating,
                           "product_memory_cues": len(memory), "timestamps_match_plan": timestamps_match,
                           "states_match_plan": states_match, "colors_match_plan": colors_match,
                           "all_kind_memory": all(int(cue.Kind) == 0 for cue in memory),
                           "contentcue_consistent": contentcue_consistent, "integrity_check": integrity,
                           "new_content_rows": db.session.query(tables.DjmdContent).count() - before["content_rows"],
                           "non_target_content_fields_changed": non_target_changed,
                           "hot_cues_changed": len(hot) != len(before["hot_cues"])},
        }
        (OUT / "after.json").write_text(json.dumps(after, indent=2, ensure_ascii=False), encoding="utf-8")
        diff = {"track_changed_fields": changed_fields,
                "removed_historical_pha_cues": [cue_record(cue) for cue in pha_quads],
                "created_product_cues": [cue_record(cue) for cue in memory],
                "validation": after["validation"]}
        (OUT / "pre_post_diff.json").write_text(json.dumps(diff, indent=2, ensure_ascii=False), encoding="utf-8")
        valid = all((str(track.ID) == CONTENT_ID, track.Rating == 153, len(memory) == 9, not hot,
                     timestamps_match, states_match, colors_match, contentcue_consistent,
                     after["validation"]["new_content_rows"] == 0, not non_target_changed,
                     not after["validation"]["hot_cues_changed"], integrity == "ok"))
        summary = {"status": "LIVE_WRITE_PASS" if valid else "POST_WRITE_VALIDATION_FAILED",
                   "backup": str(backup), "before": {"rating": before_track.get("Rating"), "memory_cues": 23,
                                                          "historical_pha_cues": 23, "non_pha_memory_cues": 0, "hot_cues": 0},
                   "write": {"historical_pha_removed": 23, "product_cues_created": 9,
                             "rating_written": 153, "transaction": "committed"}, "after": after["validation"],
                   "safety": {"database_mutated": True, "new_content_rows": after["validation"]["new_content_rows"],
                              "non_target_content_fields_changed": non_target_changed,
                              "non_pha_memory_cues_changed": False, "hot_cues_changed": after["validation"]["hot_cues_changed"],
                              "other_tracks_changed": "not observed; single-track transaction"}}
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
