"""The frozen bench of real tracks used to time PHA: it keeps working after the real library is replaced.

A bench is a sandbox built with make_gate_sandbox_v1 (copies of data/, the Rekordbox base and the output/ plans) plus a
HARD LINK to every audio file, so deleting the originals loses nothing. A hard link IS the original file: nothing here
ever writes through one, and a test that needs to change an audio file must copy it first.

    python scripts/dev/perf_bench_v1.py freeze C:\\phc\\banco          # link the audio and write audio_manifest.json
    python scripts/dev/perf_bench_v1.py load C:\\phc\\banco C:\\phc\\gate [--repoint-all]

``load`` puts the bench's data into an existing sandbox. Audio whose original is gone is re-pointed to the bench's link
(--repoint-all re-points every file, to prove that path works while the originals still exist).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = "audio_manifest.json"
PARTS = ("data", "appdata", "output")


def _is_sandbox(p: Path) -> None:
    if not (p / ".gate_sandbox").is_file():
        raise SystemExit(f"{p} is not a sandbox (no .gate_sandbox): nothing done")


def _norm(path: str) -> str:
    return str(path).replace("\\", "/").casefold()


def _db_paths(bench: Path) -> list[str]:
    """Every audio path the bench's Rekordbox copy knows. Read-only."""
    sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
    import rekordbox_sync as sync
    Db, tables, _ = sync._db_modules()
    base = bench / "appdata" / "Pioneer" / "rekordbox"
    db = Db(path=str(base / "master.db"), db_dir=str(base))
    try:
        return [str(c.FolderPath) for c in db.session.query(tables.DjmdContent).all()
                if c.FolderPath and not getattr(c, "rb_local_deleted", 0)]
    finally:
        sync._release_db(db)


def freeze(bench: Path) -> dict:
    _is_sandbox(bench)
    manifest, missing = {}, []
    for original in _db_paths(bench):
        src = Path(original)
        if not src.is_file():
            missing.append(original)
            continue
        rel = Path("audio") / hashlib.sha1(_norm(original).encode("utf-8")).hexdigest()[:12] / src.name
        dst = bench / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.link(src, dst)
        manifest[_norm(original)] = rel.as_posix()
    (bench / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"linked": len(manifest), "missing": missing}


def _replace(value, mapping: dict, seen: set):
    if isinstance(value, dict):
        return {_replace(k, mapping, seen): _replace(v, mapping, seen) for k, v in value.items()}
    if isinstance(value, list):
        return [_replace(v, mapping, seen) for v in value]
    if isinstance(value, str) and _norm(value) in mapping:
        seen.add(_norm(value))
        return mapping[_norm(value)]
    return value


def repoint(gate: Path, mapping: dict) -> dict:
    """Point the sandbox's Rekordbox base and JSON files at the bench's links. ``mapping``: {normalised original: new}."""
    _is_sandbox(gate)
    if not mapping:
        return {"rows": 0, "files": 0}
    sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
    import rekordbox_sync as sync
    Db, tables, _ = sync._db_modules()
    base = gate / "appdata" / "Pioneer" / "rekordbox"
    db = Db(path=str(base / "master.db"), db_dir=str(base))
    rows = 0
    try:
        for c in db.session.query(tables.DjmdContent).all():
            new = mapping.get(_norm(c.FolderPath or ""))
            if new:
                c.FolderPath = new
                rows += 1
        db.session.commit()
    finally:
        sync._release_db(db)
    files = 0
    for folder in (gate / "data", gate / "output"):
        for f in folder.rglob("*.json"):
            try:
                doc = json.loads(f.read_text(encoding="utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            seen: set = set()
            out = _replace(doc, mapping, seen)
            if seen:
                f.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
                files += 1
    return {"rows": rows, "files": files}


def load(bench: Path, gate: Path, repoint_all: bool) -> dict:
    _is_sandbox(bench)
    _is_sandbox(gate)
    manifest = json.loads((bench / MANIFEST).read_text(encoding="utf-8"))
    for part in PARTS:
        dst = gate / part
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(bench / part, dst)
    mapping = {original: (bench / rel).as_posix() for original, rel in manifest.items()
               if repoint_all or not Path(original).is_file()}
    out = repoint(gate, mapping)
    sys.path.insert(0, str(ROOT / "scripts" / "dev"))
    import make_gate_sandbox_v1 as mk
    out["snapshots"] = mk.rewrite_snapshot_identity(gate)
    out["repointed"] = len(mapping)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("action", choices=("freeze", "load"))
    ap.add_argument("bench", type=Path)
    ap.add_argument("gate", type=Path, nargs="?")
    ap.add_argument("--repoint-all", action="store_true")
    a = ap.parse_args()
    if a.action == "freeze":
        print(json.dumps(freeze(a.bench), ensure_ascii=False))
    else:
        if a.gate is None:
            ap.error("load needs the sandbox to load into")
        print(json.dumps(load(a.bench, a.gate, a.repoint_all), ensure_ascii=False))


if __name__ == "__main__":
    main()
