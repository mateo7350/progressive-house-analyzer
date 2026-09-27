# PHA-LEGACY-NO-SNAP-DEPRECATED: inserts cues without snap_cues_to_pqtz; use rekordbox_sync.py instead.
"""One-shot controlled live DB6 validation for the explicit Rezident track."""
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
from src.rekordbox_memorycue_colors import product_colors

OUT = ROOT / "output" / "rekordbox_db6_live_validation_v1"
LIVE_DB = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
EXPECTED_PATH = "C:/MediaHuman/Segunda tanda/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
EXPECTED_TITLE = "It's All On You (Ezequiel Arias Extended Mix) (feat. Malou)"
EXPECTED_ARTIST = "Rezident"
PRODUCT_COLORS = product_colors()
TIMESTAMPS_MS = [10_000, 20_000, 30_000, 40_000, 50_000, 60_000, 70_000, 80_000]
META_IGNORE = {"CueUpdated", "AnalysisUpdated", "TrackInfoUpdated"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def safe(value):
    return value.isoformat() if isinstance(value, datetime) else value


def row(row, fields):
    return {key: safe(getattr(row, key)) for key in fields}


def cue_json(cue, stamp):
    return {
        "ID": cue.ID, "ContentID": cue.ContentID, "ContentUUID": cue.ContentUUID,
        "InMsec": cue.InMsec, "InFrame": cue.InFrame, "InMpegFrame": cue.InMpegFrame,
        "InMpegAbs": cue.InMpegAbs, "OutMsec": cue.OutMsec, "OutFrame": cue.OutFrame,
        "OutMpegFrame": cue.OutMpegFrame, "OutMpegAbs": cue.OutMpegAbs,
        "Kind": cue.Kind, "Color": cue.Color, "Comment": cue.Comment, "UUID": cue.UUID,
        "created_at": stamp.isoformat(), "updated_at": stamp.isoformat(),
    }


def require_closed(label):
    if get_rekordbox_pid():
        raise RuntimeError(f"BLOCKED_REKORDBOX_OPEN_{label}")


def main():
    require_closed("PRE_BACKUP")
    if not LIVE_DB.is_file():
        raise RuntimeError("LIVE_MASTER_DB_MISSING")
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = LIVE_DB.with_name(f"master.db.pha_live_validation_{stamp}.bak")
    shutil.copy2(LIVE_DB, backup)
    if not backup.is_file() or backup.stat().st_size <= 0:
        raise RuntimeError("BACKUP_CREATION_FAILED")
    initial_hash = sha256(LIVE_DB)
    backup_hash = sha256(backup)
    if initial_hash != backup_hash:
        raise RuntimeError("BACKUP_HASH_MISMATCH")

    db = Rekordbox6Database(path=LIVE_DB, db_dir=LIVE_DB.parent)
    try:
        matches = db.session.query(tables.DjmdContent).filter_by(FolderPath=EXPECTED_PATH).all()
        if len(matches) != 1:
            raise RuntimeError(f"FAIL_CLOSED_EXACT_FOLDERPATH_MATCHES={len(matches)}")
        track = matches[0]
        if track.Title != EXPECTED_TITLE or track.ArtistName != EXPECTED_ARTIST:
            raise RuntimeError("FAIL_CLOSED_TRACK_METADATA_MISMATCH")
        existing_cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        if existing_cues:
            raise RuntimeError(f"EXISTING_CUES_PRESENT={len(existing_cues)}")
        content_cues = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
        if len(content_cues) > 1:
            raise RuntimeError(f"FAIL_CLOSED_CONTENTCUE_ROWS={len(content_cues)}")
        content_cue_created = not content_cues
        if content_cue_created:
            content_cue = tables.ContentCue(ID=track.UUID, UUID=str(uuid4()), ContentID=track.ID, Cues="[]", rb_cue_count=0)
            serialized = []
        else:
            content_cue = content_cues[0]
            serialized = json.loads(content_cue.Cues or "[]")
            if int(content_cue.rb_cue_count or 0) != len(serialized):
                raise RuntimeError("CONTENTCUE_COUNT_MISMATCH")

        before_track = {key: safe(value) for key, value in track.to_dict().items()}
        before = {
            "live_db_path": str(LIVE_DB), "live_db_sha256_before": initial_hash,
            "live_db_size_before": LIVE_DB.stat().st_size, "backup_path": str(backup),
            "backup_sha256": backup_hash, "backup_size": backup.stat().st_size,
            "track": row(track, ["ID", "UUID", "Title", "FolderPath", "Rating", "ColorID", "Commnt", "Length", "FileSize"]),
            "artist": track.ArtistName, "cue_count": 0, "contentcue_rows": len(content_cues),
            "content_rows": db.session.query(tables.DjmdContent).count(),
        }
        (OUT / "before.json").write_text(json.dumps(before, indent=2, ensure_ascii=False), encoding="utf-8")
        (OUT / "backup_info.json").write_text(json.dumps({"path": str(backup), "size": backup.stat().st_size, "sha256": backup_hash, "created_at": datetime.now(timezone.utc).isoformat()}, indent=2), encoding="utf-8")

        cue_stamp = datetime.now(timezone.utc)
        new_cues = []
        for (name, color), msec in zip(PRODUCT_COLORS, TIMESTAMPS_MS):
            cue = tables.DjmdCue(
                ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=msec,
                InFrame=round(msec * 150 / 1000), InMpegFrame=0, InMpegAbs=0,
                OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0,
                Kind=0, Color=color, ColorTableIndex=None, ActiveLoop=None,
                Comment=f"PHA LIVE VALIDATION {name.upper()}",
            )
            db.session.add(cue)
            new_cues.append(cue)
        if content_cue_created:
            db.session.add(content_cue)
        content_cue.Cues = json.dumps(serialized + [cue_json(cue, cue_stamp) for cue in new_cues], separators=(",", ":"), ensure_ascii=False)
        content_cue.rb_cue_count = len(serialized) + 8
        require_closed("PRE_COMMIT")
        try:
            db.commit()  # exactly one commit for auxiliary state plus all eight cues
        except Exception:
            db.rollback()
            raise
    finally:
        db.close()

    # Reopen read-only by convention: no mutation follows this point.
    db = Rekordbox6Database(path=LIVE_DB, db_dir=LIVE_DB.parent)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(FolderPath=EXPECTED_PATH).one()
        cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).order_by(tables.DjmdCue.InMsec).all()
        created = [cue for cue in cues if cue.Comment and cue.Comment.startswith("PHA LIVE VALIDATION ")]
        content_cue = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one()
        after_track = {key: safe(value) for key, value in track.to_dict().items()}
        changed = {key: {"before": before_track[key], "after": after_track[key]} for key in before_track if before_track[key] != after_track[key] and key not in META_IGNORE}
        integrity = db.session.execute(text("PRAGMA integrity_check")).scalar()
        after = {
            "live_db_sha256_after": sha256(LIVE_DB), "live_db_size_after": LIVE_DB.stat().st_size,
            "track": row(track, ["ID", "UUID", "Title", "FolderPath", "Rating", "ColorID", "Commnt", "Length", "FileSize"]),
            "cue_count": len(cues), "created_cues": [row(cue, ["ID", "ContentID", "ContentUUID", "InMsec", "InFrame", "OutMsec", "Kind", "Color", "ColorTableIndex", "ActiveLoop", "Comment", "UUID", "rb_local_usn"]) for cue in created],
            "contentcue_created": content_cue_created, "contentcue_count": content_cue.rb_cue_count,
            "validation": {
                "cue_count_delta": len(cues), "all_kind_memory": len(created) == 8 and all(cue.Kind == 0 for cue in created),
                "timestamps_correct": [cue.InMsec for cue in created] == TIMESTAMPS_MS,
                "colors_persisted": [cue.Color for cue in created] == [color for _, color in PRODUCT_COLORS],
                "new_content_rows": db.session.query(tables.DjmdContent).count() - before["content_rows"],
                "rating_changed": track.Rating != before["track"]["Rating"], "other_track_metadata_changed": changed,
                "integrity_check": integrity,
            },
        }
        (OUT / "after.json").write_text(json.dumps(after, indent=2, ensure_ascii=False), encoding="utf-8")
        valid = all([after["validation"]["cue_count_delta"] == 8, after["validation"]["all_kind_memory"], after["validation"]["timestamps_correct"], after["validation"]["colors_persisted"], after["validation"]["new_content_rows"] == 0, not after["validation"]["rating_changed"], not changed, integrity == "ok"])
        if not valid:
            raise RuntimeError("POST_WRITE_VALIDATION_FAILED")
    finally:
        db.close()

    report = f"""# Rekordbox DB6 controlled live validation V1

- Rekordbox was confirmed closed before backup and immediately before the single commit.
- Live database backup: `{backup}` ({backup.stat().st_size} bytes; SHA256 `{backup_hash}`).
- Exact FolderPath resolved one existing Rezident content (`{track.ID}`) with zero pre-existing cues.
- One transaction created eight `DjmdCue` rows (`Kind=0`) and one required `ContentCue` cache row.
- Post-write: cue delta +8; timestamps and colors persisted; no new `DjmdContent`; rating and other target metadata unchanged; `PRAGMA integrity_check={integrity}`.
- Stop point reached: no cue removal and no Rekordbox launch were performed. User must now inspect the cues visually in Rekordbox.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"status": "ok", "backup": str(backup), "track_id": track.ID, "validation": after["validation"]}, indent=2))


if __name__ == "__main__":
    import os as _os
    if _os.environ.get("PHA_ALLOW_LEGACY_WRITER") != "1":
        raise SystemExit("ABORTED: legacy writer without PQTZ snap. Use scripts/rekordbox_writers/rekordbox_sync.py "
                         "(set PHA_ALLOW_LEGACY_WRITER=1 to override).")
    try:
        main()
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2), file=sys.stderr)
        raise
