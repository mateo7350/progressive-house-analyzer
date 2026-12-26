"""The rows of the Preparar / Biblioteca list, kept once built: a change rebuilds only the rows it touches.

A row is always built by the same function, harm_review_v1.track_entry. Next to it goes a signature of everything that
function looks at for that track; the stored row is used only while the signature is the same. Nothing has to say
"this changed": the signature is worked out again on every list, from the files and from what Rekordbox holds now.

The signature is taken BEFORE the row is built, so a change that lands meanwhile only makes the next list rebuild it.
Rows of tracks without a stored plan are never kept (what they show depends on the whole analysis folder), and the
write path never reads a kept row. PHA_ROW_CACHE=off builds every row from scratch.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import harm_plan_store_v1 as hps  # noqa: E402
import harm_review_v1 as hrv  # noqa: E402
import harm_write_v1 as hw  # noqa: E402
import harmonic_comment_v1 as hcm  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import perf_counters_v1 as perf  # noqa: E402
import pha_data_paths_v1 as paths  # noqa: E402
import recalc_baseline_v1 as rcb  # noqa: E402
import rekordbox_adapter_v1 as ra  # noqa: E402
import review_decisions as rd  # noqa: E402

ENV_OFF = "PHA_ROW_CACHE"
NAME = "review_rows_v1.json"
CODE_DIRS = ("scripts/product", "scripts/rekordbox_writers", "scripts/rekordbox_readers", "src")


def store_path() -> Path:
    return paths._DATA_ROOT / NAME


def _stat(path) -> list | None:
    try:
        st = os.stat(path)
    except (OSError, ValueError, TypeError):
        return None
    return [st.st_size, st.st_mtime_ns]


def _digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def code_signature(root: Path = ROOT) -> str:
    """Size and date of every Python file a row can reach: any change of code rebuilds every row."""
    found = []
    for folder in CODE_DIRS:
        for dirpath, dirs, files in os.walk(root / folder):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            found += [[f, _stat(os.path.join(dirpath, f))] for f in files if f.endswith(".py")]
    return _digest(sorted(found))


def global_signature(adapter) -> str:
    """What every row depends on: the code, the switches, the key notation, which Rekordbox library this is."""
    return _digest({
        "code": code_signature(),
        "notation": hcm.current_notation(),
        "hotcues": [hw.section_hotcues_enabled(), hw.hot_colors_confirmed()],
        "library": adapter.get_db_identity(),
        "baseline": _stat(rcb.path_for()),
        "history": _stat(paths.OLD_LIBRARY_HISTORY_PATH),
    })


def track_signature(content_id: str, name: str, audio_path: str, grid, adapter) -> str:
    """What one row depends on besides the above: the arguments, the track's own files and its cues in Rekordbox."""
    cid = str(content_id)
    files = [hps.store_dir() / f"{cid}.json", hd._path(cid), ra._snapshot_path(cid),
             rd.decisions_dir(None) / f"{cid}.json", paths.HARM_GRID_CACHE_DIR / f"{cid}.json"]
    return _digest({"name": name, "path": audio_path, "audio": _stat(audio_path), "grid": grid,
                    "files": [_stat(f) for f in files],
                    "memory": adapter.get_memory_cues(cid), "hot": adapter.get_hot_cues(cid)})


class Rows:
    """One list being built: ``get`` returns each row, ``save`` keeps what was built for the next one."""

    def __init__(self, adapter):
        self.adapter = adapter
        self.on = os.environ.get(ENV_OFF) != "off"
        self.signature = global_signature(adapter) if self.on else None
        self.kept: dict = {}
        self.now: dict = {}
        self.changed = False
        if self.on:
            try:
                doc = json.loads(store_path().read_text(encoding="utf-8"))
                if doc.get("signature") == self.signature:
                    self.kept = doc["rows"]
            except (OSError, ValueError, KeyError, AttributeError):
                pass

    def get(self, content_id: str, name: str, audio_path: str, grid) -> dict:
        cid = str(content_id)
        if not self.on or not hps._path(cid).is_file():  # no need to open every plan to know whether there is one
            return hrv.track_entry(cid, name, audio_path, grid, self.adapter)
        signature = track_signature(cid, name, audio_path, grid, self.adapter)
        kept = self.kept.get(cid)
        if kept and kept.get("signature") == signature:
            perf.count("row_reused")
            entry = kept["entry"]
        else:
            entry = json.loads(json.dumps(hrv.track_entry(cid, name, audio_path, grid, self.adapter), default=str))
            self.changed = True
        self.now[cid] = {"signature": signature, "entry": entry}
        return dict(entry)  # the list adds its own fields to it; the stored row stays as track_entry made it

    def save(self) -> None:
        if not self.on or not (self.changed or set(self.now) != set(self.kept)):
            return
        target = store_path()
        tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(json.dumps({"signature": self.signature, "rows": self.now}, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, target)
        except OSError:
            pass  # not keeping the rows only means building them again
