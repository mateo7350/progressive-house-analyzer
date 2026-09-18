"""One-shot correction of only the eight known PHA live-validation cue colors."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
from pyrekordbox.db6.database import get_rekordbox_pid

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.rekordbox_memorycue_colors import PRODUCT_COLOR_ORDER, memory_cue_color

OUT = ROOT / "output" / "rekordbox_color_live_correction_v1"
LIVE_DB = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
FOLDER_PATH = "C:/MediaHuman/Segunda tanda/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
PREFIX = "PHA LIVE VALIDATION "


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def plain(value):
    return value.isoformat() if isinstance(value, datetime) else value


def cue_record(cue):
    return {key: plain(getattr(cue, key)) for key in (
        "ID", "UUID", "InMsec", "InFrame", "Kind", "Color", "ColorTableIndex", "Comment",
        "rb_local_usn", "created_at", "updated_at",
    )}


def main() -> None:
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    OUT.mkdir(parents=True, exist_ok=True)
    if not LIVE_DB.is_file():
        raise RuntimeError("LIVE_MASTER_DB_MISSING")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = LIVE_DB.with_name(f"master.db.pha_color_correction_{stamp}.bak")
    shutil.copy2(LIVE_DB, backup)
    if not backup.is_file() or backup.stat().st_size == 0 or sha256(backup) != sha256(LIVE_DB):
        raise RuntimeError("BACKUP_VALIDATION_FAILED")
    db = Rekordbox6Database(path=LIVE_DB, db_dir=LIVE_DB.parent)
    try:
        matches = db.session.query(tables.DjmdContent).filter_by(FolderPath=FOLDER_PATH).all()
        if len(matches) != 1:
            raise RuntimeError(f"FAIL_CLOSED_EXACT_TRACK_MATCHES={len(matches)}")
        track = matches[0]
        rating_before = track.Rating
        all_cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        selected = {cue.Comment.removeprefix(PREFIX): cue for cue in all_cues if cue.Comment and cue.Comment.startswith(PREFIX)}
        expected_labels = set(PRODUCT_COLOR_ORDER)
        if set(selected) != expected_labels or len(selected) != 8:
            raise RuntimeError(f"FAIL_CLOSED_PHA_CUES={sorted(selected)}")
        cache_rows = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
        if len(cache_rows) != 1:
            raise RuntimeError(f"FAIL_CLOSED_CONTENTCUE_ROWS={len(cache_rows)}")
        cache = cache_rows[0]
        payload = json.loads(cache.Cues or "[]")
        payload_by_label = {
            item.get("Comment", "").removeprefix(PREFIX): item
            for item in payload if str(item.get("Comment", "")).startswith(PREFIX)
        }
        if set(payload_by_label) != expected_labels or len(payload_by_label) != 8:
            raise RuntimeError(f"FAIL_CLOSED_CONTENTCUE_PAYLOAD={sorted(payload_by_label)}")
        before = {
            "db_path": str(LIVE_DB), "db_sha256": sha256(LIVE_DB), "backup": str(backup),
            "backup_sha256": sha256(backup), "track_id": track.ID, "rating": rating_before,
            "cues": {label: cue_record(selected[label]) for label in PRODUCT_COLOR_ORDER},
            "payload": {label: payload_by_label[label].copy() for label in PRODUCT_COLOR_ORDER},
            "content_rows": db.session.query(tables.DjmdContent).count(),
        }
        (OUT / "before.json").write_text(json.dumps(before, indent=2, ensure_ascii=False), encoding="utf-8")
        for label in PRODUCT_COLOR_ORDER:
            expected_color = memory_cue_color(label)
            selected[label].Color = expected_color
            selected[label].ColorTableIndex = None
            payload_by_label[label]["Color"] = expected_color
        cache.Cues = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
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
        selected = {cue.Comment.removeprefix(PREFIX): cue for cue in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all() if cue.Comment and cue.Comment.startswith(PREFIX)}
        cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one()
        payload = json.loads(cache.Cues or "[]")
        payload_by_label = {item.get("Comment", "").removeprefix(PREFIX): item for item in payload if str(item.get("Comment", "")).startswith(PREFIX)}
        expected = {label: memory_cue_color(label) for label in PRODUCT_COLOR_ORDER}
        timestamps_unchanged = all(selected[label].InMsec == before["cues"][label]["InMsec"] for label in PRODUCT_COLOR_ORDER)
        labels_unchanged = all(selected[label].Comment == before["cues"][label]["Comment"] for label in PRODUCT_COLOR_ORDER)
        cue_ok = all(selected[label].Color == expected[label] and selected[label].ColorTableIndex is None for label in PRODUCT_COLOR_ORDER)
        payload_ok = all(payload_by_label[label].get("Color") == expected[label] for label in PRODUCT_COLOR_ORDER)
        identity_ok = all(payload_by_label[label].get("ID") == selected[label].ID and payload_by_label[label].get("UUID") == selected[label].UUID for label in PRODUCT_COLOR_ORDER)
        integrity = db.session.execute(text("PRAGMA integrity_check")).scalar()
        after = {
            "db_sha256": sha256(LIVE_DB), "track_id": track.ID, "rating": track.Rating,
            "cues": {label: cue_record(selected[label]) for label in PRODUCT_COLOR_ORDER},
            "payload": {label: payload_by_label[label] for label in PRODUCT_COLOR_ORDER},
            "validation": {
                "exactly_eight_cues": len(selected) == 8, "mapping_correct": cue_ok,
                "contentcue_consistent": payload_ok and identity_ok, "timestamps_unchanged": timestamps_unchanged,
                "labels_unchanged": labels_unchanged, "rating_unchanged": track.Rating == before["rating"],
                "new_content_rows": db.session.query(tables.DjmdContent).count() - before["content_rows"],
                "integrity_check": integrity,
            },
        }
        (OUT / "after.json").write_text(json.dumps(after, indent=2, ensure_ascii=False), encoding="utf-8")
        if not all((len(selected) == 8, cue_ok, payload_ok, identity_ok, timestamps_unchanged, labels_unchanged,
                    track.Rating == before["rating"], after["validation"]["new_content_rows"] == 0, integrity == "ok")):
            raise RuntimeError("POST_WRITE_VALIDATION_FAILED")
        print(json.dumps({"backup": str(backup), "validation": after["validation"]}, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    main()
