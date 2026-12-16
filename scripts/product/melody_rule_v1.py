"""Stored melody evidence of a track (output/melody_bars_v1/<key>.json, written by melody_segnet_v1.py): per
quadrature, the fraction of melody frames in each of its 8 bars, the median pitch and the share of frames on one note.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MELODY_BARS_DIR = ROOT / "output" / "melody_bars_v1"
MELODY_BARS_SCHEMA = "pha_melody_bars_v1"
MELODY_RULE = "melody_v1"

BARS_PER_QUADRATURE = 8


def load_melody_bars(key: str, quadratures: list[dict]) -> dict | None:
    """Stored melody evidence for this exact quadrature grid, or None (missing, other grid, unreadable)."""
    p = MELODY_BARS_DIR / f"{key}.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    starts = [round(float(q["start_seconds"]), 3) for q in quadratures]
    rows = d.get("quadratures") or []
    if d.get("schema") != MELODY_BARS_SCHEMA or d.get("quadrature_starts") != starts or len(rows) != len(starts):
        return None
    if any(len(r.get("bars") or []) != BARS_PER_QUADRATURE for r in rows):
        return None
    return d
