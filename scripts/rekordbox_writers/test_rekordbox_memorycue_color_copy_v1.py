# PHA-LEGACY-NO-SNAP-DEPRECATED: inserts cues without snap_cues_to_pqtz; use rekordbox_sync.py instead.
"""Copy-only regression test for the zero-based Rekordbox Memory Cue palette.

It refuses the live DB path and writes eight disposable PHA COLOR WRITER TEST
cues only to a fresh copy of the known pre-POC database snapshot.
"""
from __future__ import annotations

import json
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
from src.rekordbox_memorycue_colors import MEMORY_CUE_COLOR_BY_LABEL, PRODUCT_COLOR_ORDER, memory_cue_color

OUT = ROOT / "output" / "rekordbox_color_writer_fix_v1"
SOURCE = ROOT / "output" / "rekordbox_db6_memorycue_poc_v1" / "master_before_20260911_101457.db"
LIVE_DB = Path.home() / "AppData" / "Roaming" / "Pioneer" / "rekordbox" / "master.db"
FOLDER_PATH = "C:/MediaHuman/Segunda tanda/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
TIMESTAMPS_MS = tuple(range(10_000, 90_000, 10_000))
PREFIX = "PHA COLOR WRITER TEST "


def cue_payload(cue, now: datetime) -> dict[str, object]:
    return {
        "ID": cue.ID, "ContentID": cue.ContentID, "ContentUUID": cue.ContentUUID,
        "InMsec": cue.InMsec, "InFrame": cue.InFrame, "InMpegFrame": 0,
        "InMpegAbs": 0, "OutMsec": -1, "OutFrame": 0,
        "OutMpegFrame": 0, "OutMpegAbs": 0, "Kind": 0,
        "Color": cue.Color, "Comment": cue.Comment, "UUID": cue.UUID,
        "created_at": now.isoformat(), "updated_at": now.isoformat(),
    }


def main() -> None:
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    if not SOURCE.is_file():
        raise RuntimeError(f"SOURCE_COPY_MISSING={SOURCE}")
    OUT.mkdir(parents=True, exist_ok=True)
    target = OUT / f"master_color_writer_test_{datetime.now():%Y%m%d_%H%M%S}.db"
    if target.resolve() == LIVE_DB.resolve():
        raise RuntimeError("LIVE_DATABASE_REFUSED")
    shutil.copy2(SOURCE, target)

    db = Rekordbox6Database(path=target, db_dir=target.parent)
    try:
        tracks = db.session.query(tables.DjmdContent).filter_by(FolderPath=FOLDER_PATH).all()
        if len(tracks) != 1:
            raise RuntimeError(f"EXACT_TRACK_MATCHES={len(tracks)}")
        track = tracks[0]
        if db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).count():
            raise RuntimeError("SOURCE_COPY_ALREADY_HAS_CUES")
        if db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).count():
            raise RuntimeError("SOURCE_COPY_ALREADY_HAS_CONTENTCUE")
        now = datetime.now(timezone.utc)
        cues = []
        for label, msec in zip(PRODUCT_COLOR_ORDER, TIMESTAMPS_MS):
            cue = tables.DjmdCue(
                ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid4()),
                ContentID=track.ID, ContentUUID=track.UUID, InMsec=msec,
                InFrame=round(msec * 150 / 1000), InMpegFrame=0, InMpegAbs=0,
                OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0,
                Kind=0, Color=memory_cue_color(label), ColorTableIndex=None,
                ActiveLoop=None, Comment=f"{PREFIX}{label}",
            )
            db.session.add(cue)
            cues.append(cue)
        cache = tables.ContentCue(ID=track.UUID, UUID=str(uuid4()), ContentID=track.ID,
                                  Cues=json.dumps([cue_payload(cue, now) for cue in cues], separators=(",", ":")),
                                  rb_cue_count=len(cues))
        db.session.add(cache)
        if get_rekordbox_pid():
            raise RuntimeError("BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT")
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise
    finally:
        db.close()

    db = Rekordbox6Database(path=target, db_dir=target.parent)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(FolderPath=FOLDER_PATH).one()
        stored = db.session.query(tables.DjmdCue).filter(
            tables.DjmdCue.ContentID == track.ID,
            tables.DjmdCue.Comment.like(f"{PREFIX}%"),
        ).order_by(tables.DjmdCue.InMsec).all()
        expected = [(label, MEMORY_CUE_COLOR_BY_LABEL[label]) for label in PRODUCT_COLOR_ORDER]
        observed = [(cue.Comment.removeprefix(PREFIX), cue.Color, cue.ColorTableIndex) for cue in stored]
        values_correct = len(stored) == 8 and [(label, color) for label, color, _ in observed] == expected
        null_indices = len(stored) == 8 and all(index is None for _, _, index in observed)
        cache = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one()
        payload = json.loads(cache.Cues or "[]")
        payload_by_label = {
            item.get("Comment", "").removeprefix(PREFIX): item
            for item in payload if str(item.get("Comment", "")).startswith(PREFIX)
        }
        serialized_consistent = len(payload_by_label) == 8 and all(
            payload_by_label[label].get("Color") == color
            and payload_by_label[label].get("InMsec") == cue.InMsec
            and payload_by_label[label].get("UUID") == cue.UUID
            and payload_by_label[label].get("ID") == cue.ID
            for label, color, _ in observed
            for cue in stored if cue.Comment.removeprefix(PREFIX) == label
        )
        integrity = db.session.execute(text("PRAGMA integrity_check")).scalar()
        result = {
            "mode": "copy_only", "source": str(SOURCE), "copy": str(target),
            "live_db_opened": False, "expected": dict(expected), "observed": [
                {"label": label, "Color": color, "ColorTableIndex": index}
                for label, color, index in observed
            ],
            "values_correct": values_correct, "color_table_index_null": null_indices,
            "contentcue_serialized_consistent": serialized_consistent,
            "integrity_check": integrity,
        }
        (OUT / "copy_test.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        if not (values_correct and null_indices and serialized_consistent and integrity == "ok"):
            raise RuntimeError("COPY_COLOR_CONTRACT_TEST_FAILED")
        print(json.dumps(result, indent=2))
    finally:
        db.close()


if __name__ == "__main__":
    import os as _os
    if _os.environ.get("PHA_ALLOW_LEGACY_WRITER") != "1":
        raise SystemExit("ABORTED: legacy writer without PQTZ snap. Use scripts/rekordbox_writers/rekordbox_sync.py "
                         "(set PHA_ALLOW_LEGACY_WRITER=1 to override).")
    main()
