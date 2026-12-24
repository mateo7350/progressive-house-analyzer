"""Quality-gate sandbox (2026-11-13): an isolated copy of PHA that can run the REAL backend code against COPIES of
the data, so contract tests and browser walks never touch the production ``data/``, the real Rekordbox
``master.db`` or the user's running servers.

What a sandbox contains (``dest`` = e.g. ``C:\\phc\\gate`` - keep it SHORT, see memory safe-copy-scripts):

  dest/scripts, dest/src, dest/*.py       real copies of the code (the Python code resolves its data root from
                                          its OWN file location, so these copies read/write dest/data, never the repo's)
  dest/data                               ``empty`` (fresh, nothing in it) or ``copy`` (a real copy of data/, minus the
                                          backup folders, which stay empty). It includes the ~1 GB harm_feature_cache:
                                          without it no track can be judged for the loop playlists nor recalculated fast.
  dest/appdata/Pioneer/rekordbox          ``copy``: master.db + masterPlaylists6.xml + share/ (the ANLZ files)
                                          copied from %APPDATA%. Run the sandbox with APPDATA=dest/appdata and every
                                          ``DB = %APPDATA%/Pioneer/rekordbox/master.db`` lookup lands on the copy.
  dest/output                             real copies of the few output/ subfolders the backend reads (OUTPUT_COPY)
  dest/frontend                           (only with frontend=True) the frontend sources; node_modules and public are
                                          JUNCTIONS to the real ones (read-only inputs), dist/dist-server are built fresh
  dest/.venv*                             junctions to the real virtualenvs (read-only: just the interpreter)

Nothing here writes outside ``dest`` except creating those junctions, and removing a sandbox removes only links
(never follows them) - see :func:`remove_sandbox`.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

CODE_DIRS = ("scripts", "src")
JUNCTION_DIRS = (".venv", ".venv-rekordbox-audit",
                 ".venv-beatthis", ".venv-svad-keums", ".venv-vocal-separation")  # the last three: analysing a track
# data/ subfolders that are huge or pure backups: created EMPTY in a data='copy' sandbox
DATA_SKIP = {"_backups_manual", "backups_batch_run_2026-10-22", "harm_batch_logs"}
# output/ subfolders the review backend READS (rekordbox_sync.OLD_LIBRARY/DEV_*, vocal_questions.LIBRARY, audio_probe cache):
# real copies, so nothing it writes there can reach the real output/ (which is ~18 GB and stays untouched).
OUTPUT_COPY = ("memory_cue_library_preparation_v1/full_frozen_hvr_v1", "memory_cue_projection_v1", "mvp_end_to_end_dryrun_v1", "review_cache")
FRONTEND_COPY = ("src", "devserver", "server")
FRONTEND_FILES = ("package.json", "package-lock.json", "tsconfig.json", "tsconfig.app.json", "tsconfig.node.json",
                  "tsconfig.server.json", "vite.config.ts", "app.html", "index.html", ".env.local")
FRONTEND_JUNCTIONS = ("node_modules", "public")


def _ignore(_dir: str, names: list[str]) -> set[str]:
    return {n for n in names if n in {"__pycache__", ".pytest_cache", "node_modules"} or n.endswith(".pyc")}


def make_junction(link: Path, target: Path) -> None:
    """Directory junction (no admin rights needed). Refuses to replace anything that already exists."""
    if link.exists() or link.is_symlink():
        raise FileExistsError(link)
    if not target.exists():
        raise FileNotFoundError(target)
    import _winapi  # Windows only - this project's only platform
    _winapi.CreateJunction(str(target), str(link))


def _is_link(p: Path) -> bool:
    try:
        return bool(os.readlink(p)) if p.is_symlink() else bool(p.stat(follow_symlinks=False).st_file_attributes & 0x400)
    except (OSError, AttributeError):
        return False


def remove_sandbox(dest: Path) -> None:
    """Remove a sandbox WITHOUT ever following a junction: links are removed alone first, then the rest."""
    dest = Path(dest)
    if not dest.exists():
        return
    links: list[Path] = []
    for dirpath, dirnames, _files in os.walk(dest, followlinks=False):
        for name in list(dirnames):
            p = Path(dirpath) / name
            if _is_link(p):
                links.append(p)
                dirnames.remove(name)  # never descend into a link
    for link in links:
        os.rmdir(link)  # removes the junction only, never the target's content
    shutil.rmtree(dest, ignore_errors=False)


def add_output(dest: Path) -> None:
    """Copy the output/ subfolders the backend reads into an existing sandbox."""
    for rel in OUTPUT_COPY:
        src, dst = ROOT / "output" / rel, Path(dest) / "output" / rel
        if src.is_dir():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst, ignore=_ignore)


def rewrite_snapshot_identity(dest: Path) -> int:
    """The write snapshots (data/rekordbox_write_snapshots/*.json) record the RESOLVED PATH of the master.db they were
    written against (rekordbox_adapter_v1.get_db_identity) and treat a different path as 'snapshot_db_mismatch' =
    manual edit. A sandbox holds the same library at another path, so re-point that path - in the sandbox copies only -
    to the sandbox's master.db. Returns how many snapshot files were updated."""
    import json
    dest = Path(dest)
    db = (dest / "appdata" / "Pioneer" / "rekordbox" / "master.db")
    snaps = dest / "data" / "rekordbox_write_snapshots"
    if not db.is_file() or not snaps.is_dir():
        return 0
    new_path = str(db.resolve())
    n = 0
    for f in snaps.glob("*.json"):
        doc = json.loads(f.read_text(encoding="utf-8"))
        ident = doc.get("db_identity")
        if isinstance(ident, dict) and ident.get("path") != new_path:
            ident["path"] = new_path
            f.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
            n += 1
    return n


def sync_code(dest: Path) -> None:
    """Overlay the CURRENT code (scripts, src, top-level .py, frontend src/devserver/server) onto an existing
    sandbox, leaving its data/ and Rekordbox copy exactly as they are."""
    dest = Path(dest)
    for d in CODE_DIRS:
        shutil.copytree(ROOT / d, dest / d, ignore=_ignore, dirs_exist_ok=True)
    for f in ROOT.glob("*.py"):
        if "progressive-house-analyzerteststest" not in f.name:
            shutil.copy2(f, dest / f.name)
    if (dest / "frontend").is_dir():
        for d in FRONTEND_COPY:
            shutil.copytree(ROOT / "frontend" / d, dest / "frontend" / d, ignore=_ignore, dirs_exist_ok=True)
        for f in FRONTEND_FILES:
            src = ROOT / "frontend" / f
            if src.is_file() and f != ".env.local":
                shutil.copy2(src, dest / "frontend" / f)


def build_sandbox(dest: Path, *, data: str = "empty", rekordbox: str = "none", frontend: bool = False, output: bool | None = None) -> Path:
    """Create the sandbox at ``dest`` (must not exist). ``data``: 'empty' | 'copy'. ``rekordbox``: 'none' | 'copy'."""
    dest = Path(dest)
    if dest.exists():
        raise FileExistsError(f"{dest} already exists - remove it first with remove_sandbox()")
    if str(ROOT).lower() in str(dest.resolve()).lower():
        raise ValueError("the sandbox must live OUTSIDE the repo (use a short path such as C:\\phc\\gate)")
    dest.mkdir(parents=True)
    (dest / ".gate_sandbox").write_text("quality-gate sandbox - safe to delete (see scripts/dev/make_gate_sandbox_v1.py)\n", encoding="utf-8")
    for d in CODE_DIRS:
        shutil.copytree(ROOT / d, dest / d, ignore=_ignore)
    for f in ROOT.glob("*.py"):
        if "progressive-house-analyzerteststest" not in f.name:
            shutil.copy2(f, dest / f.name)
    (dest / "data").mkdir()
    if data == "copy":
        for child in (ROOT / "data").iterdir():
            if child.name in DATA_SKIP:
                (dest / "data" / child.name).mkdir()
            elif child.is_dir():
                shutil.copytree(child, dest / "data" / child.name)
            else:
                shutil.copy2(child, dest / "data" / child.name)
    elif data != "empty":
        raise ValueError(f"data must be 'empty' or 'copy', not {data!r}")
    if output is None:
        output = data == "copy"
    if output:
        add_output(dest)
    rb_dest = dest / "appdata" / "Pioneer" / "rekordbox"
    rb_dest.mkdir(parents=True)
    if rekordbox == "copy":
        rb_src = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox"
        shutil.copy2(rb_src / "master.db", rb_dest / "master.db")
        for extra in ("masterPlaylists6.xml",):
            if (rb_src / extra).is_file():
                shutil.copy2(rb_src / extra, rb_dest / extra)
        if (rb_src / "share").is_dir():
            shutil.copytree(rb_src / "share", rb_dest / "share")
    elif rekordbox != "none":
        raise ValueError(f"rekordbox must be 'none' or 'copy', not {rekordbox!r}")
    for name in JUNCTION_DIRS:
        if (ROOT / name).is_dir():
            make_junction(dest / name, ROOT / name)
    if data == "copy" and rekordbox == "copy":
        rewrite_snapshot_identity(dest)
    if frontend:
        fe = dest / "frontend"
        fe.mkdir()
        for d in FRONTEND_COPY:
            shutil.copytree(ROOT / "frontend" / d, fe / d, ignore=_ignore)
        for f in FRONTEND_FILES:
            src = ROOT / "frontend" / f
            if src.is_file() and f != ".env.local":  # never copy local secrets (Subsonic credentials) into a sandbox
                shutil.copy2(src, fe / f)
        for name in FRONTEND_JUNCTIONS:
            make_junction(fe / name, ROOT / "frontend" / name)
    return dest


def sandbox_env(dest: Path, base: dict[str, str] | None = None) -> dict[str, str]:
    """Environment for running sandbox code: APPDATA -> the copy, no real-data override, no inherited PHA_* toggles."""
    env = dict(os.environ if base is None else base)
    env["APPDATA"] = str(Path(dest) / "appdata")
    env.pop("PHA_REAL_DATA_ACCESS", None)
    for k in [k for k in env if k.startswith("PHA_")]:
        env.pop(k)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("dest")
    ap.add_argument("--data", choices=("empty", "copy"), default="copy")
    ap.add_argument("--rekordbox", choices=("none", "copy"), default="copy")
    ap.add_argument("--frontend", action="store_true")
    ap.add_argument("--fix-snapshots", action="store_true", help="re-point snapshot db_identity paths at the sandbox master.db")
    ap.add_argument("--sync-code", action="store_true", help="overlay the current code onto an existing sandbox (data untouched)")
    ap.add_argument("--add-output", action="store_true", help="only copy the output/ subfolders into an existing sandbox")
    ap.add_argument("--remove", action="store_true", help="remove an existing sandbox (links first) instead of building")
    a = ap.parse_args()
    if a.fix_snapshots:
        print("snapshot identities rewritten:", rewrite_snapshot_identity(Path(a.dest)))
    elif a.sync_code:
        sync_code(Path(a.dest))
        print("code synced into", a.dest)
    elif a.add_output:
        add_output(Path(a.dest))
        print("output copied into", a.dest)
    elif a.remove:
        remove_sandbox(Path(a.dest))
        print("removed", a.dest)
    else:
        print("built", build_sandbox(Path(a.dest), data=a.data, rekordbox=a.rekordbox, frontend=a.frontend))
    sys.exit(0)
