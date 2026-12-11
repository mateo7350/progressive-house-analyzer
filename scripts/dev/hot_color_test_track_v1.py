"""Test track to check by eye that every memory cue colour has the right hot cue colour (section_hotcues_v1.
HOT_COLOR_BY_MEMORY_COLOR). Every 4 bars, alternating: a memory cue of one colour, then a hot cue (pads A-H) of the colour
paired with it.

    .venv-rekordbox-audit/Scripts/python.exe scripts/dev/hot_color_test_track_v1.py show   <content_id>
    ... apply  <content_id>   adds the 16 cues (only on a track with NO cue at all, Rekordbox closed, master.db backed up)
    ... remove <content_id>   takes away exactly what "apply" added

--db points at another master.db (a copy)."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts" / "product"), str(ROOT / "scripts" / "rekordbox_writers")]

import harm_write_v1 as hw  # noqa: E402
import rekordbox_sync as rs  # noqa: E402
import section_hotcues_v1 as shc  # noqa: E402

RECORD_DIR = ROOT / "output" / "hot_color_test"
# (name on screen, DjmdCue.Color of the memory cue), in the order they appear on the track
COLOURS = (("naranja", 2), ("verde", 4), ("rojo", 1), ("amarillo", 3), ("celeste", 5), ("azul", 6), ("violeta", 7), ("rosa", 0))
HOT_KINDS = (1, 2, 3, 5, 6, 7, 8, 9)  # pads A-H (Kind 4 is skipped)


def layout(grid: list[dict]) -> list[dict]:
    """The 16 cues: memory cue and hot cue of each colour, 4 bars apart."""
    downbeats = [int(b["time_ms"]) for b in grid if b["beat_in_bar"] == 1]
    positions = downbeats[::4][:2 * len(COLOURS)]
    if len(positions) < 2 * len(COLOURS):
        raise SystemExit("el tema es muy corto: hacen falta 61 compases")
    out = []
    for i, (name, memory_color) in enumerate(COLOURS):
        out.append({"kind": 0, "in_ms": positions[2 * i], "color": memory_color, "cti": None, "name": name})
        out.append({"kind": HOT_KINDS[i], "in_ms": positions[2 * i + 1], "color": -1,
                    "cti": shc.HOT_COLOR_BY_MEMORY_COLOR[memory_color], "name": name})
    return out


def run(action: str, content_id: str, db_path: Path, record_dir: Path = RECORD_DIR) -> dict:
    Database, tables, pid = rs._db_modules()
    if action != "show" and pid():
        raise SystemExit("cerrá Rekordbox primero")
    record = record_dir / f"{content_id}.json"
    db = Database(path=db_path, db_dir=db_path.parent)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(ID=str(content_id)).one()
        live = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
        if action == "remove":
            if not record.is_file():
                raise SystemExit("no hay registro de una prueba en este tema")
            added = {(a["id"], a["uuid"]) for a in json.loads(record.read_text(encoding="utf-8"))["cues"]}
            gone = [c for c in live if (str(c.ID), c.UUID) in added]
        else:
            if live:
                raise SystemExit(f"«{track.Title}» ya tiene {len(live)} cues: usá un tema sin ninguno")
            grid, error = rs.load_grid(track)
            if not grid:
                raise SystemExit(f"sin grilla: {error}")
            cues = layout(grid)
            if action == "show":
                return {"track": track.Title, "cues": cues}
        backup = db_path.with_name(f"master.db.PHA-prueba-colores-{datetime.now():%Y%m%d_%H%M%S_%f}.bak")
        shutil.copy2(db_path, backup)
        now = datetime.now(timezone.utc)
        if action == "remove":
            for c in gone:
                db.session.delete(c)
            db.session.flush()
            memory = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID, Kind=0).all()
            hw._update_content_cue_cache(db, tables, track, memory, now, hot_removed={str(c.ID) for c in gone})
        else:
            new = []
            for x in cues:
                row = tables.DjmdCue(ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid.uuid4()),
                                     ContentID=track.ID, ContentUUID=track.UUID, InMsec=x["in_ms"],
                                     InFrame=rs.frame_from_ms(x["in_ms"]), InMpegFrame=0, InMpegAbs=0, OutMsec=-1, OutFrame=0,
                                     OutMpegFrame=0, OutMpegAbs=0, Kind=x["kind"], Color=x["color"], ColorTableIndex=x["cti"],
                                     ActiveLoop=None, Comment=f"PRUEBA {x['name']}")
                db.session.add(row)
                db.session.flush()
                new.append(row)
            record.parent.mkdir(parents=True, exist_ok=True)  # before the commit: a cut run can still be removed
            record.write_text(json.dumps({"content_id": str(content_id), "backup": backup.name,
                                          "cues": [{"id": str(c.ID), "uuid": c.UUID} for c in new]}, indent=2), encoding="utf-8")
            hw._update_content_cue_cache(db, tables, track, [c for c in new if c.Kind == 0], now,
                                         hot_added=[c for c in new if c.Kind != 0])
        db.commit()
        db.session.execute(__import__("sqlalchemy").text("PRAGMA wal_checkpoint(TRUNCATE)"))
        left = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).count()
        title = track.Title
    finally:
        rs._release_db(db)
    if action == "remove":
        record.unlink()
    return {"track": title, "action": action, "cues_on_track": left, "backup": str(backup)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("show", "apply", "remove"))
    parser.add_argument("content_id")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--record-dir", type=Path, default=RECORD_DIR)
    args = parser.parse_args()
    print(json.dumps(run(args.action, args.content_id, rs.db_path_or_default(args.db), args.record_dir),
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
