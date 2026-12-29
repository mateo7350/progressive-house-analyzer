"""start_over_v1: «Empezar de cero». Empties what PHA remembers about the music, after keeping a verified copy of it, and can
put it back. It never opens Rekordbox's database, never touches a music file, and keeps the settings (Bandcamp account,
library folder, appearance, section hot cues).

What is emptied is EMPTIED below. The frozen lists of the old library live under output/ and are research artifacts, so they
are not deleted: the marker ``data/started_over.json`` makes rekordbox_sync leave them out.

What stays because it is about Rekordbox rather than about PHA's lists: the record of what PHA wrote there
(rekordbox_write_snapshots), so a mark PHA wrote is still known as PHA's if its track ever comes back. It goes into the copy too.

Loop playlists: their ids are kept (they are how PHA recognises its own playlists) and what was written into them is
forgotten, with a ``fresh`` mark: the next write fills them again without calling anything edited by hand, and makes the
folder or a playlist again if it is gone (loop_playlists_write_v1).

All or nothing: the copy is verified before anything is emptied, and a failure while emptying puts everything back.
Nothing is removed that a copy does not hold as it is: what gets written meanwhile (an answer given in another window) stays.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import harm_write_v1 as hw  # noqa: E402
import pha_data_paths_v1 as pdp  # noqa: E402
from texts_v1 import TXT  # noqa: E402

CONFIRM_WORD = "EMPEZAR"
MARKER = "started_over.json"
COPIES = "_empezar_de_cero"
LOOP_STATE = "data/loop_playlists/state.json"
ANALYSIS_QUEUE = "data/analysis_queue.json"
SEND_QUEUE = "data/send_to_rekordbox_queue.json"

# Paths from the app's folder. A folder is emptied, not removed.
EMPTIED = (
    # Biblioteca / Preparar: the tracks, their analysis and their plans
    "data/new_library_analysis", "data/harm_plans", "data/review_rows_v1.json", "data/grid_offset_review_v1.json",
    "data/harm_recalc_baseline_v1.json",
    # sections and answers
    "data/section_drafts", "data/human_decisions", "data/vocal_answers", "data/melody_answers", "data/rhythm_answers",
    "data/review_decisions",
    # downloads and what was waiting; the track registry is also what Entrenamiento plays with
    "data/track_registry.json", "data/track_registry.json.bak", ANALYSIS_QUEUE, SEND_QUEUE, "data/track_libraries.json",
    "data/library_backfill_job.json",
    # the loops' memory (state.json is rewritten, not removed) and the offer to undo a write of the old music
    "data/loop_playlists/decisions.json", "output/loop_inputs_v1/inputs.json",
    "data/rekordbox_write_snapshots/_last_write.json",
)
# Rewritten by a start over, and put back as they were by going back.
REWRITTEN = (LOOP_STATE, f"data/{MARKER}")
# In the copy as well, but never emptied nor put back: records of what is in Rekordbox.
COPIED_TOO = ("data/rekordbox_write_snapshots", "data/old_library_history_v1.json")


class StartOverError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def app_root() -> Path:
    """The folder whose data/ is emptied: the app's own, or the throwaway one tests get (pha_data_paths_v1)."""
    data = pdp.HARM_PLAN_STORE_DIR.parent
    return data.parent if data.name == "data" else data


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _files(root: Path, items: tuple[str, ...]) -> list[str]:
    found: set[str] = set()
    for item in items:
        path = root / item
        if path.is_file():
            found.add(item)
        elif path.is_dir():
            found.update(p.relative_to(root).as_posix() for p in path.rglob("*") if p.is_file())
    return sorted(found)


def _copy_everything(root: Path, label: str, now: datetime.datetime, originals: dict[str, bytes]) -> Path:
    """data/_empezar_de_cero/<when>/ with every file that may change, each one read back and compared. ``originals``: the
    files PHA holds changed while it works (the paused queues), which go into the copy as they were."""
    folder = root / "data" / COPIES / f"{now:%Y-%m-%d_%H%M%S}{label}"
    n = 1
    while folder.exists():
        n += 1
        folder = folder.with_name(f"{now:%Y-%m-%d_%H%M%S}{label}_{n}")
    files = []
    try:
        folder.mkdir(parents=True)
        for rel in _files(root, EMPTIED + REWRITTEN + COPIED_TOO):
            target = folder / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if rel in originals:
                target.write_bytes(originals[rel])
                digest = hashlib.sha256(originals[rel]).hexdigest()
            else:
                shutil.copy2(root / rel, target)
                digest = _sha(root / rel)
            if _sha(target) != digest:
                raise StartOverError("COPY_FAILED", rel)
            files.append({"path": rel, "sha256": digest})
        _write_json(folder / "manifest.json", {"at": now.isoformat(timespec="seconds"), "files": files})
        (folder / "LEEME.txt").write_text(TXT.start_over_v1.leeme(root, folder),
            encoding="utf-8")
    except OSError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise StartOverError("COPY_FAILED", str(exc)) from exc
    except StartOverError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return folder


def _empty(root: Path, item: str, copies: tuple[Path, ...], ours: frozenset[str]) -> None:
    """Removes from ``item`` what one of the ``copies`` holds as it is now, and nothing else. ``ours``: files PHA itself
    changed after copying them (the paused queues, what a start over rewrites)."""
    for rel in _files(root, (item,)):
        path = root / rel
        if rel in ours or any((copy / rel).is_file() and _sha(copy / rel) == _sha(path) for copy in copies):
            path.unlink()
    folder = root / item
    if folder.is_dir():
        for sub in sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True):
            if not any(sub.iterdir()):
                sub.rmdir()


def _put_back(root: Path, source: Path, copies: tuple[Path, ...], ours: frozenset[str]) -> None:
    """What was emptied or rewritten, as ``source`` has it. A file no copy holds is not removed and not written over."""
    for item in EMPTIED + REWRITTEN:
        _empty(root, item, copies, ours)
    for rel in _files(source, EMPTIED + REWRITTEN):
        target = root / rel
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / rel, target)


class _Still:
    """Holds PHA still: nothing may be running, and the two queues are paused so that nothing starts meanwhile. A queue file
    that is still there on the way out, after a refusal or a failure, is left exactly as it was."""

    def __init__(self, root: Path):
        self.root = root
        self.locks: list[Path] = []
        self.queues: dict[str, bytes] = {}  # by path from the app's folder, as they were
        self.done = False

    def __enter__(self):
        try:
            for name in (".harm_write_lock.json", ".harm_batch_lock.json"):
                path = self.root / "data" / name
                hw.acquire_lock(path)
                self.locks.append(path)
            for rel in (ANALYSIS_QUEUE, SEND_QUEUE):
                path = self.root / rel
                if path.is_file():
                    self.queues[rel] = path.read_bytes()
                    doc = _read_json(path)
                    _write_json(path, {**doc, "paused": True})
                    if any(i.get("status") == "running" for i in doc.get("items", [])):
                        raise StartOverError("BUSY")
        except hw.AnotherRunInProgress as exc:
            self.__exit__(None, None, None)
            raise StartOverError("BUSY", str(exc)) from exc
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_exc) -> None:
        if not self.done:
            for rel, content in self.queues.items():
                (self.root / rel).write_bytes(content)
        for path in self.locks:
            hw.release_lock(path)
        self.locks = []


def waiting(root: Path | None = None) -> int:
    """Tracks waiting to be analysed or to get into Rekordbox: a start over takes them off the list."""
    root = root or app_root()
    return sum(1 for rel in (ANALYSIS_QUEUE, SEND_QUEUE) for i in _read_json(root / rel).get("items", [])
               if i.get("status") not in ("done", "failed"))


def status(root: Path | None = None) -> dict:
    """{startedAt, copy} of the start over that can be undone (both None when there is none) and what is waiting."""
    root = root or app_root()
    marker = _read_json(root / "data" / MARKER)
    copy = marker.get("copy")
    return {"startedAt": marker.get("at"), "copy": copy if copy and Path(copy, "manifest.json").is_file() else None,
            "waiting": waiting(root)}


def start_over(confirm: str, root: Path | None = None, now: datetime.datetime | None = None) -> dict:
    if confirm != CONFIRM_WORD:
        raise StartOverError("CONFIRM_REQUIRED")
    root = root or app_root()
    now = now or datetime.datetime.now()
    with _Still(root) as still:
        copy = _copy_everything(root, "", now, still.queues)
        ours = frozenset(still.queues) | frozenset(REWRITTEN)
        try:
            loops = _read_json(root / LOOP_STATE)
            _write_json(root / "data" / MARKER, {"at": now.isoformat(timespec="seconds"), "copy": str(copy)})
            for item in EMPTIED:
                _empty(root, item, (copy,), ours)
            if loops.get("folder_id") or loops.get("playlists"):
                _write_json(root / LOOP_STATE, {"folder_id": loops.get("folder_id"), "playlists": loops.get("playlists", {}),
                                                "names": loops.get("names", {}), "written": {}, "written_at": None, "fresh": True})
        except OSError as exc:
            _put_back(root, copy, (copy,), ours)
            still.done = True  # put back from the copy, queues included
            raise StartOverError("COULD_NOT_EMPTY", str(exc)) from exc
        still.done = True
    return {"copy": str(copy), "startedAt": now.isoformat(timespec="seconds")}


def go_back(confirm: bool, root: Path | None = None, copy: str | None = None, now: datetime.datetime | None = None) -> dict:
    """Puts back what a start over emptied. What there is now is copied first, so going back loses nothing either."""
    if confirm is not True:
        raise StartOverError("CONFIRM_REQUIRED")
    root = root or app_root()
    chosen = copy or status(root)["copy"]
    if not chosen:
        raise StartOverError("NO_COPY")
    source = Path(chosen)
    manifest = _read_json(source / "manifest.json")
    if not manifest.get("files"):
        raise StartOverError("NO_COPY", str(source))
    for f in manifest["files"]:
        if not (source / f["path"]).is_file() or _sha(source / f["path"]) != f["sha256"]:
            raise StartOverError("COPY_DAMAGED", f["path"])
    with _Still(root) as still:
        kept = _copy_everything(root, "_antes_de_volver", now or datetime.datetime.now(), still.queues)
        ours = frozenset(still.queues) | frozenset(REWRITTEN)
        try:
            _put_back(root, source, (kept,), ours)
        except OSError as exc:
            _put_back(root, kept, (source, kept), ours)
            still.done = True
            raise StartOverError("COULD_NOT_EMPTY", str(exc)) from exc
        still.done = True
    return {"copy": str(source), "keptNow": str(kept)}


def main(argv: list[str] | None = None) -> int:
    """Going back without the app: ``restore <copy folder>``. Starting over is only done from the app."""
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2 or argv[0] != "restore":
        print(TXT.start_over_v1.uso)
        return 2
    try:
        done = go_back(True, root=ROOT, copy=argv[1])
    except StartOverError as exc:
        print(TXT.start_over_v1.no_se_pudo_volver(exc))
        return 1
    print(TXT.start_over_v1.listo(done["keptNow"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
