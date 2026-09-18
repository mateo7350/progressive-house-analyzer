"""Read-only comparison of ContentCue state before/live/manual recolor."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
from pyrekordbox.db6.database import get_rekordbox_pid

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "rekordbox_contentcue_color_audit_v1"
LIVE = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
BACKUP = LIVE.with_name("master.db.pha_live_validation_20260911_102455.bak")
FOLDER_PATH = "C:/MediaHuman/Segunda tanda/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
PREFIX = "PHA LIVE VALIDATION "


def value(v):
    return v.isoformat() if isinstance(v, datetime) else v


def row(obj):
    return {key: value(val) for key, val in obj.to_dict().items()}


def snapshot(path: Path) -> dict:
    db = Rekordbox6Database(path=path, db_dir=path.parent)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(FolderPath=FOLDER_PATH).one()
        cues = [cue for cue in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
                if cue.Comment and cue.Comment.startswith(PREFIX)]
        cache_rows = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
        cache = row(cache_rows[0]) if len(cache_rows) == 1 else None
        payload = None
        selected_payload = []
        if cache is not None:
            payload = json.loads(cache["Cues"] or "[]")
            selected_payload = [item for item in payload if str(item.get("Comment", "")).startswith(PREFIX)]
        reg = db.session.query(tables.AgentRegistry).filter_by(registry_id="localUpdateCount").one_or_none()
        return {
            "path": str(path), "track": row(track),
            "pha_cues": [row(cue) for cue in sorted(cues, key=lambda x: x.InMsec)],
            "contentcue_row_count": len(cache_rows), "contentcue": cache,
            "contentcue_payload_count": None if payload is None else len(payload),
            "contentcue_pha_payload": selected_payload,
            "local_update_count": None if reg is None else row(reg),
        }
    finally:
        db.close()


def main():
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    if not (LIVE.is_file() and BACKUP.is_file()):
        raise RuntimeError("LIVE_OR_BACKUP_MISSING")
    OUT.mkdir(parents=True, exist_ok=True)
    result = {"mode": "read_only", "backup_pre_write": snapshot(BACKUP), "live_after_manual_recolor": snapshot(LIVE)}
    (OUT / "contentcue_comparison.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "backup_contentcue_rows": result["backup_pre_write"]["contentcue_row_count"],
        "live_contentcue_rows": result["live_after_manual_recolor"]["contentcue_row_count"],
        "live_pha_cues": len(result["live_after_manual_recolor"]["pha_cues"]),
        "live_payload_entries": len(result["live_after_manual_recolor"]["contentcue_pha_payload"]),
    }, indent=2))


if __name__ == "__main__":
    main()
