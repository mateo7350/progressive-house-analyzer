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

# Harmonic Compatibility (2026-10-16 user decision): replaces Rhythm/Harmonic(or Melody)/Vocal entirely. Not a
# product of 3 independent bits like HVR/MVR - it is "Voice overrides everything to PINK" + a 7-way category
# (Neutral + 6 circle-of-fifths arcs) when Voice is off. Still exactly 3 ASCII digits (position 1 stays the
# Vocal flag, '0'/'1', so src/memory_cue_projection.py's vocal_transition() - which hard-codes checking
# state_bits[1] - keeps working completely unmodified) because PHA_RE in rekordbox_sync.py only recognizes 3-digit
# comments; position 0 is widened from a single bit to a digit '0'-'6' (Neutral=0, arcs=1-6) to fit the 7-way
# category - see scripts/product/harmonic_compat_color_v1.py for the real calculation and its own header comment
# for why bit[1] stays a clean, untouched Vocal flag. Position 2 is unused padding, always '0'.
HARMONIC_COMPAT_STATE_COLOR_BY_BITS = MappingProxyType({
    # Note pairs below are PHASE_B (2026-10-19, the active phase - see scripts/product/harmonic_compat_color_v1.py's
    # own header for why it was picked over the originally-proposed phase, which had these same colors on
    # different note pairs - e.g. Rojo was Do/Sol there, Fa/Do here). The digit-to-color assignment itself
    # (100=RED, 200=ORANGE, ...) is unchanged by which phase is active; only which notes land on which digit moved.
    "000": MEMORY_CUE_COLOR_BY_LABEL["GREEN"],       # Neutral, Voice=0
    "010": MEMORY_CUE_COLOR_BY_LABEL["PINK"],        # Voice=1 (color digit forced to 0 - Voice overrides the arc)
    "100": MEMORY_CUE_COLOR_BY_LABEL["RED"],         # Rojo (Fa/Do), Voice=0
    "200": MEMORY_CUE_COLOR_BY_LABEL["ORANGE"],      # Naranja (Sol/Re), Voice=0
    "300": MEMORY_CUE_COLOR_BY_LABEL["YELLOW"],      # Amarillo (La/Mi), Voice=0
    "400": MEMORY_CUE_COLOR_BY_LABEL["AQUAMARINE"],  # Celeste (Si/Fa#), Voice=0
    "500": MEMORY_CUE_COLOR_BY_LABEL["BLUE"],        # Azul (Reb/Lab), Voice=0
    "600": MEMORY_CUE_COLOR_BY_LABEL["PURPLE"],      # Morado (Mib/Sib), Voice=0
})

# state_scheme -> table. "HVR" is the default for every cue that does not say otherwise.
STATE_COLOR_TABLES = MappingProxyType({
    "HVR": PRODUCT_STATE_COLOR_BY_BITS,
    "MVR": MELODY_STATE_COLOR_BY_BITS,
    "HARM": HARMONIC_COMPAT_STATE_COLOR_BY_BITS,
})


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
