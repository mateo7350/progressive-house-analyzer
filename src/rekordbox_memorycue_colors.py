"""Frozen DB6 Memory Cue color contract.

This is intentionally independent from ``DjmdColor``. The values are the
empirically validated zero-based indices of Rekordbox's visible Memory Cue
palette (controlled UI validation, 2026-09-11).
"""
from __future__ import annotations

from types import MappingProxyType


MEMORY_CUE_COLOR_BY_LABEL = MappingProxyType({
    "PINK": 0,
    "RED": 1,
    "ORANGE": 2,
    "YELLOW": 3,
    "GREEN": 4,
    "AQUAMARINE": 5,
    "BLUE": 6,
    "PURPLE": 7,
})

# Kept in the original validation display order, not numerical order.
PRODUCT_COLOR_ORDER = (
    "GREEN", "AQUAMARINE", "YELLOW", "BLUE",
    "PINK", "PURPLE", "ORANGE", "RED",
)

# Frozen product-facing state presentation.  The underlying H/V/R bits are
# untouched; this is only their Rekordbox Memory Cue palette projection.
PRODUCT_STATE_COLOR_BY_BITS = MappingProxyType({
    "000": MEMORY_CUE_COLOR_BY_LABEL["GREEN"],
    "001": MEMORY_CUE_COLOR_BY_LABEL["AQUAMARINE"],
    "100": MEMORY_CUE_COLOR_BY_LABEL["YELLOW"],
    "101": MEMORY_CUE_COLOR_BY_LABEL["BLUE"],
    "010": MEMORY_CUE_COLOR_BY_LABEL["PINK"],
    "110": MEMORY_CUE_COLOR_BY_LABEL["PURPLE"],
    "011": MEMORY_CUE_COLOR_BY_LABEL["ORANGE"],
    "111": MEMORY_CUE_COLOR_BY_LABEL["RED"],
})


# Melody V1 (user decision 2026-10-01): tracks WITH stored melody evidence use M/V/R bits (Melody, Vocal, Rhythm)
# instead of H/V/R. Same palette, except PURPLE and ORANGE swap meaning: 011 (Vocal+Rhythm) -> PURPLE and
# 110 (Melody+Vocal) -> ORANGE. Tracks without melody evidence keep H/V/R and the table above, unchanged.
MELODY_STATE_COLOR_BY_BITS = MappingProxyType({
    "000": MEMORY_CUE_COLOR_BY_LABEL["GREEN"],
    "001": MEMORY_CUE_COLOR_BY_LABEL["AQUAMARINE"],
    "100": MEMORY_CUE_COLOR_BY_LABEL["YELLOW"],
    "101": MEMORY_CUE_COLOR_BY_LABEL["BLUE"],
    "010": MEMORY_CUE_COLOR_BY_LABEL["PINK"],
    "011": MEMORY_CUE_COLOR_BY_LABEL["PURPLE"],
    "110": MEMORY_CUE_COLOR_BY_LABEL["ORANGE"],
    "111": MEMORY_CUE_COLOR_BY_LABEL["RED"],
})

# state_scheme -> table. "HVR" is the default for every cue that does not say otherwise.
STATE_COLOR_TABLES = MappingProxyType({"HVR": PRODUCT_STATE_COLOR_BY_BITS, "MVR": MELODY_STATE_COLOR_BY_BITS})


def state_color(bits, scheme: str | None = None) -> int | None:
    """``DjmdCue.Color`` for state ``bits`` under ``scheme`` ("HVR" when None); None for unknown bits/scheme."""
    table = STATE_COLOR_TABLES.get(scheme or "HVR")
    return None if table is None else table.get(bits)


def memory_cue_color(label: str) -> int:
    """Return the explicit, ground-truth ``DjmdCue.Color`` value."""
    return MEMORY_CUE_COLOR_BY_LABEL[label.strip().upper()]


def product_colors() -> tuple[tuple[str, int], ...]:
    """Return writer labels and values in the fixed product display order."""
    return tuple((label.lower(), memory_cue_color(label)) for label in PRODUCT_COLOR_ORDER)
