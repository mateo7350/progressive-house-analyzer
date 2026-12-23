"""Which stored plans are recalculated on their own (2026-12-23, mate).

A plan goes stale when PHA's code, the grid or an answer changes. The NEW music (first planned after this feature) is brought
up to date in the background; the library that already existed is recalculated only when the person opens the track. The line
between them is a list written ONCE: the tracks that had a stored plan record the first time the app looked.
"""
from __future__ import annotations

import json
from pathlib import Path

import harm_plan_store_v1 as hps

NAME = "harm_recalc_baseline_v1.json"


def path_for(store_dir: Path | None = None) -> Path:
    return hps.store_dir(store_dir).parent / NAME  # next to the plan store, so a sandbox has its own


def load(store_dir: Path | None = None) -> set[str] | None:
    """The tracks of the library that already existed, or None when the list was never written."""
    path = path_for(store_dir)
    if not path.is_file():
        return None
    return {str(c) for c in json.loads(path.read_text(encoding="utf-8"))["content_ids"]}


def ensure(store_dir: Path | None = None) -> set[str]:
    """``load()``, writing the list first if there is none yet."""
    known = load(store_dir)
    if known is not None:
        return known
    ids = sorted(p.stem for p in hps.store_dir(store_dir).glob("*.json") if ".bak." not in p.name)
    path = path_for(store_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"content_ids": ids}), encoding="utf-8")
    tmp.replace(path)
    return set(ids)


def recalculates_alone(content_id: str, baseline: set[str] | None) -> bool:
    """True for new music. False while there is no list: nothing is recalculated on its own before it is written."""
    return baseline is not None and str(content_id) not in baseline
