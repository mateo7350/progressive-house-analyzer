# PHA-LEGACY-NO-SNAP-DEPRECATED: inserts cues without snap_cues_to_pqtz; use rekordbox_sync.py instead.
"""Write only PHA quadrature cues from the frozen Rezident beat lattice."""
from __future__ import annotations

import hashlib
import json
import os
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
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT = ROOT / "output" / "rekordbox_quadrature_timing_validation_v1"
ARTIFACT = ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json"
LIVE_DB = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
FOLDER_PATH = "C:/MediaHuman/Segunda tanda/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
LAB_PREFIX = "PHA LIVE VALIDATION "
QUAD_PREFIX = "PHA QUAD "
GREEN = 4


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def plain(value):
    return value.isoformat() if isinstance(value, datetime) else value


def cue_json(cue, now: datetime) -> dict[str, object]:
    return {
        "ID": cue.ID, "ContentID": cue.ContentID, "ContentUUID": cue.ContentUUID,
        "InMsec": cue.InMsec, "InFrame": cue.InFrame, "InMpegFrame": 0,
        "InMpegAbs": 0, "OutMsec": -1, "OutFrame": 0, "OutMpegFrame": 0,
        "OutMpegAbs": 0, "Kind": 0, "Color": cue.Color, "Comment": cue.Comment,
        "UUID": cue.UUID, "created_at": now.isoformat(), "updated_at": now.isoformat(),
    }


def cue_view(cue) -> dict[str, object]:
    return {field: plain(getattr(cue, field)) for field in (
        "ID", "UUID", "ContentID", "InMsec", "InFrame", "Kind", "Color",
        "ColorTableIndex", "Comment", "rb_local_usn",
    )}


def quadratures() -> tuple[dict[str, object], ...]:
    data = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    timing = data["timing"]
    if timing.get("axis") != "Frozen LF Clock V1 + Anchor V2":
        raise RuntimeError("UNEXPECTED_TIMING_AXIS")
    beats = timing["beat_times_seconds"]
    if int(timing["beat_count"]) != len(beats) or len(beats) < 32:
        raise RuntimeError("INVALID_BEAT_TIMES")
    starts = []
    for index in range(0, len(beats) - 31, 32):
        seconds = float(beats[index])
        starts.append({
            "quadrature": len(starts) + 1,
            "beat_index": index,
            "seconds": seconds,
            "InMsec": round(seconds * 1000),
            "label": f"{QUAD_PREFIX}{len(starts) + 1:02d}",
        })
    return tuple(starts)


def main() -> None:
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    if not (ARTIFACT.is_file() and LIVE_DB.is_file()):
        raise RuntimeError("ARTIFACT_OR_LIVE_DB_MISSING")
    quads = quadratures()
    OUT.mkdir(parents=True, exist_ok=True)
    timing_report = {
        "artifact": str(ARTIFACT), "artifact_sha256": sha256(ARTIFACT),
        "beat_count": 749, "first_beat_seconds": quads[0]["seconds"],
        "quadrature_count": len(quads), "quadratures": quads,
        "all_starts_are_direct_beat_indices": all(item["seconds"] == json.loads(ARTIFACT.read_text(encoding="utf-8"))["timing"]["beat_times_seconds"][item["beat_index"]] for item in quads),
    }
    (OUT / "timing.json").write_text(json.dumps(timing_report, indent=2), encoding="utf-8")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = LIVE_DB.with_name(f"master.db.pha_quadrature_timing_{stamp}.bak")
    shutil.copy2(LIVE_DB, backup)
    if not backup.is_file() or backup.stat().st_size <= 0 or sha256(backup) != sha256(LIVE_DB):
        raise RuntimeError("BACKUP_VALIDATION_FAILED")
    db = Rekordbox6Database(path=LIVE_DB, db_dir=LIVE_DB.parent)
    try:
        matches = db.session.query(tables.DjmdContent).filter_by(FolderPath=FOLDER_PATH).all()
        if len(matches) != 1:
            raise RuntimeError(f"FAIL_CLOSED_EXACT_TRACK_MATCHES={len(matches)}")
        track = matches[0]
        rating_before = track.Rating
        all_cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        lab = [cue for cue in all_cues if cue.Comment and cue.Comment.startswith(LAB_PREFIX)]
        existing_quad = [cue for cue in all_cues if cue.Comment and cue.Comment.startswith(QUAD_PREFIX)]
        if len(lab) != 8:
            raise RuntimeError(f"FAIL_CLOSED_LAB_CUE_COUNT={len(lab)}")
        if existing_quad:
            raise RuntimeError(f"FAIL_CLOSED_EXISTING_QUAD_CUES={len(existing_quad)}")
        cache_rows = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
        if len(cache_rows) != 1:
            raise RuntimeError(f"FAIL_CLOSED_CONTENTCUE_ROWS={len(cache_rows)}")
        cache = cache_rows[0]
        payload = json.loads(cache.Cues or "[]")
        lab_ids = {cue.ID for cue in lab}
        lab_uuids = {cue.UUID for cue in lab}
        payload_lab = [item for item in payload if item.get("ID") in lab_ids or item.get("UUID") in lab_uuids]
        if len(payload_lab) != 8:
            raise RuntimeError(f"FAIL_CLOSED_LAB_PAYLOAD_COUNT={len(payload_lab)}")
        before = {
            "db_sha256": sha256(LIVE_DB), "backup": str(backup), "backup_sha256": sha256(backup),
            "track_id": track.ID, "rating": rating_before, "lab_cues": [cue_view(cue) for cue in lab],
            "contentcue_uuid": cache.UUID, "contentcue_count": cache.rb_cue_count,
            "content_rows": db.session.query(tables.DjmdContent).count(),
        }
        (OUT / "before.json").write_text(json.dumps(before, indent=2), encoding="utf-8")

        for cue in lab:
            db.delete(cue)
        payload = [item for item in payload if item.get("ID") not in lab_ids and item.get("UUID") not in lab_uuids]
        now = datetime.now(timezone.utc)
        new_cues = []
        for item in quads:
            cue = tables.DjmdCue(
                ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=item["InMsec"],
                InFrame=round(item["InMsec"] * 150 / 1000), InMpegFrame=0, InMpegAbs=0,
                OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0, Kind=0,
                Color=GREEN, ColorTableIndex=None, ActiveLoop=None, Comment=item["label"],
            )
            db.session.add(cue)
            new_cues.append(cue)
        cache.Cues = json.dumps(payload + [cue_json(cue, now) for cue in new_cues], separators=(",", ":"), ensure_ascii=False)
        cache.rb_cue_count = len(payload) + len(new_cues)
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
        track = db.session.query(tables.DjmdContent).filter_by(FolderPath=FOLDER_PATH).one()
        cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        lab_after = [cue for cue in cues if cue.Comment and cue.Comment.startswith(LAB_PREFIX)]
        quad_after = {cue.Comment: cue for cue in cues if cue.Comment and cue.Comment.startswith(QUAD_PREFIX)}
        cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one()
        payload = json.loads(cache.Cues or "[]")
        payload_quads = {item.get("Comment"): item for item in payload if str(item.get("Comment", "")).startswith(QUAD_PREFIX)}
        expected_labels = [item["label"] for item in quads]
        timestamps_match = all(quad_after[label].InMsec == item["InMsec"] for label, item in zip(expected_labels, quads))
        cue_contract = len(quad_after) == len(quads) and all(quad_after[label].Kind == 0 and quad_after[label].Color == GREEN and quad_after[label].ColorTableIndex is None for label in expected_labels)
        cache_contract = len(payload_quads) == len(quads) and all(payload_quads[label].get("Color") == GREEN and payload_quads[label].get("InMsec") == quad_after[label].InMsec and payload_quads[label].get("UUID") == quad_after[label].UUID for label in expected_labels)
        integrity = db.session.execute(text("PRAGMA integrity_check")).scalar()
        after = {
            "db_sha256": sha256(LIVE_DB), "track_id": track.ID, "rating": track.Rating,
            "quadrature_cues": [cue_view(quad_after[label]) for label in expected_labels],
            "validation": {
                "lab_cues_removed": len(lab_after) == 0, "quadrature_cues_written": len(quad_after),
                "timestamps_match_beat_times": timestamps_match, "all_kind_memory_green": cue_contract,
                "contentcue_consistent": cache_contract, "rating_unchanged": track.Rating == rating_before,
                "new_content_rows": db.session.query(tables.DjmdContent).count() - before["content_rows"],
                "integrity_check": integrity,
            },
        }
        (OUT / "after.json").write_text(json.dumps(after, indent=2), encoding="utf-8")
        valid = all((after["validation"]["lab_cues_removed"], len(quad_after) == len(quads), timestamps_match,
                     cue_contract, cache_contract, track.Rating == rating_before,
                     after["validation"]["new_content_rows"] == 0, integrity == "ok"))
        if not valid:
            raise RuntimeError("POST_WRITE_VALIDATION_FAILED")
        print(json.dumps({"backup": str(backup), "timing": timing_report, "validation": after["validation"]}, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    import os as _os
    if _os.environ.get("PHA_ALLOW_LEGACY_WRITER") != "1":
        raise SystemExit("ABORTED: legacy writer without PQTZ snap. Use scripts/rekordbox_writers/rekordbox_sync.py "
                         "(set PHA_ALLOW_LEGACY_WRITER=1 to override).")
    main()
