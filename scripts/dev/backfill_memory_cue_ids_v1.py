"""Adds the memory cue row IDs to the write snapshots made before the writer recorded them (2026-12-11), and shows that
recognising by row gives the same answer as recognising by comment on every track.

    .venv-rekordbox-audit/Scripts/python.exe scripts/dev/backfill_memory_cue_ids_v1.py            # compare only
    .venv-rekordbox-audit/Scripts/python.exe scripts/dev/backfill_memory_cue_ids_v1.py --apply    # write the IDs

master.db is only ever read, from a throw-away copy. ``--apply`` changes the snapshot files only, after copying the whole
snapshot folder beside itself. A track whose live cues do not match its snapshot is left as it is."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import pha_cue_identity_v1 as pci  # noqa: E402
import rekordbox_adapter_v1 as ra  # noqa: E402


class _NoIdentity:
    """The copy lives elsewhere, so its path would not match the snapshot's. The library's own id is checked apart."""

    def __init__(self, adapter):
        self._adapter = adapter
        self.get_memory_cues = adapter.get_memory_cues
        self.get_hot_cues = adapter.get_hot_cues

    def get_db_identity(self):
        return None


def rows_for(snapshot_cues: list[dict], live: list[dict]) -> list[dict] | None:
    """Each snapshot cue with the row of the one live PHA cue that has its exact position, colour and comment; None
    unless they pair off completely."""
    free = pci.cues_de_pha(live)
    if len(free) != len(snapshot_cues):
        return None
    out = []
    for cue in snapshot_cues:
        row = next((c for c in free if pci.contenido(c) == pci.contenido(cue)), None)
        if row is None:
            return None
        free.remove(row)
        out.append(dict(row))
    return out


def _answer(content_id: str, adapter, directory: Path) -> tuple:
    classified = ra.classify_live_cues(content_id, adapter, directory=directory)
    buckets = tuple(sorted(c["id"] for c in classified[k]) for k in ("recognized", "manual_edits", "kept_unrecognized"))
    return (ra.detect_manual_edit(content_id, adapter, directory)["manual_edit"], *buckets)


def run(snapshot_dir: Path, db_path: Path, apply: bool = False, unlock: bool = True) -> dict:
    report = {"added": [], "already": [], "nothing_written": [], "left_as_is": [], "differences": []}
    with tempfile.TemporaryDirectory(prefix="pha_ids_") as tmp:
        tmp = Path(tmp)
        copy = tmp / "db" / "master.db"
        by_text, by_row = tmp / "by_text", tmp / "by_row"
        for folder in (copy.parent, by_text, by_row):
            folder.mkdir()
        shutil.copy2(db_path, copy)
        real = ra.RealRekordboxAdapter(copy, unlock=unlock)
        library = (real.get_db_identity() or {}).get("internal_id")
        files = sorted(p for p in snapshot_dir.glob("*.json") if p.stem.isdigit())
        real.prefetch_memory_cues(p.stem for p in files)
        adapter = _NoIdentity(real)
        updated = {}
        for path in files:
            content_id = path.stem
            doc = json.loads(path.read_text(encoding="utf-8"))
            if pci.tiene_filas(doc["cues"]):
                report["already"].append(content_id)
                continue
            if not doc["cues"]:
                report["nothing_written"].append(content_id)
                continue
            recorded = (doc.get("db_identity") or {}).get("internal_id")
            cues = None if recorded and recorded != library else rows_for(doc["cues"], real.get_memory_cues(content_id))
            if cues is None:
                report["left_as_is"].append(content_id)
                continue
            for folder, content in ((by_text, doc), (by_row, {**doc, "cues": cues})):
                (folder / path.name).write_text(json.dumps(content), encoding="utf-8")
            if _answer(content_id, adapter, by_text) != _answer(content_id, adapter, by_row):
                report["differences"].append(content_id)
                continue
            updated[path] = {**doc, "cues": cues}
            report["added"].append(content_id)
    if apply and updated and not report["differences"]:
        shutil.copytree(snapshot_dir, snapshot_dir.with_name(f"{snapshot_dir.name}_antes_de_ids_{datetime.now():%Y%m%d_%H%M%S}"))
        for path, doc in updated.items():
            staged = path.with_suffix(".json.tmp")
            staged.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(staged, path)
    report["applied"] = bool(apply and updated and not report["differences"])
    return report


def main(argv=None) -> int:
    import rekordbox_sync as rs
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--snapshots", type=Path, default=ROOT / "data" / "rekordbox_write_snapshots")
    parser.add_argument("--db", type=Path, default=None)
    args = parser.parse_args(argv)
    report = run(args.snapshots, rs.db_path_or_default(args.db), args.apply)
    print(f"IDs {'agregados' if report['applied'] else 'para agregar'}: {len(report['added'])}")
    print(f"ya los tenían: {len(report['already'])} · sin cues escritos: {len(report['nothing_written'])}")
    print(f"se dejan como están: {len(report['left_as_is'])} {report['left_as_is']}")
    print(f"diferencias entre reconocer por ID y por texto: {len(report['differences'])} {report['differences']}")
    return 1 if report["differences"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
