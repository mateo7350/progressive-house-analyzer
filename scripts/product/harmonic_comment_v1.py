"""The comment of a PHA memory cue (2026-12-11): the harmonic arc of what it marks, in the key notation mate has set in
Rekordbox. Neutral says nothing; voice says "Voz", plus the arc when every quadrature of the stretch agrees on one.

The arc is a pair of fifth-neighbour keys ("what notes sound together"), never a single key. While the notation is not
known (a setting not listed below), the comment stays "PHA <state>" (the old ownership mark)."""
from __future__ import annotations

import os
import re
from pathlib import Path

import decision_origin_v1 as dor

CAMELOT, NAMES = "camelot", "names"
NOTATION_ENV = "PHA_KEY_NOTATION"  # "camelot" | "names" | "off": overrides what Rekordbox says

# state digit -> (Camelot pair, major keys · their relative minors, in Rekordbox's own spelling)
ARC_TEXT = {
    "1": ("7–8", "F/C · Dm/Am"),
    "2": ("9–10", "G/D · Em/Bm"),
    "3": ("11–12", "A/E · F#m/Dbm"),
    "4": ("1–2", "B/F# · Abm/Ebm"),
    "5": ("3–4", "Db/Ab · Bbm/Fm"),
    "6": ("5–6", "Eb/Bb · Cm/Gm"),
}

# rekordbox3.settings "KeyStringSetting" value -> notation. Only what mate has confirmed on screen: with "1" their Key
# column reads "Am" (2026-12-11). A value not seen yet is not guessed.
NOTATION_BY_SETTING: dict[str, str] = {"1": NAMES}


def rekordbox_setting(settings_file: Path | None = None) -> str | None:
    """Rekordbox's own key display setting, read only."""
    path = settings_file or Path(os.environ.get("APPDATA", "")) / "Pioneer" / "rekordbox6" / "rekordbox3.settings"
    if not path.is_file():
        return None
    found = re.search(r'<VALUE name="KeyStringSetting" val="([^"]*)"', path.read_text(encoding="utf-8", errors="replace"))
    return found.group(1) if found else None


def current_notation() -> str | None:
    forced = os.environ.get(NOTATION_ENV)
    if forced:
        return forced if forced in (CAMELOT, NAMES) else None
    if dor._under_test_runner() or os.environ.get(dor.CHILD_OF_TEST_ENV) == "1" or os.environ.get("PHA_TEST_RUN") == "1":
        return None  # a test never depends on the settings of the machine it runs on
    return NOTATION_BY_SETTING.get(rekordbox_setting())


def _arc(digit: str, notation: str) -> str:
    return ARC_TEXT[digit][0 if notation == CAMELOT else 1]


def legend(notation: str | None) -> list[dict]:
    """[{"digit", "text"}] of the six arcs for a colour key. Without a known notation: the key names."""
    return [{"digit": d, "text": _arc(d, notation or NAMES)} for d in sorted(ARC_TEXT)]


def comment_for(cue: dict, next_start: float | None, rows: list[dict] | None, notation: str | None) -> str:
    """``cue``: {"start_seconds", "state_bits"}; ``next_start``: where the following cue begins (None = last)."""
    bits = cue["state_bits"]
    if notation is None:
        return f"PHA {bits}"
    if bits[1] != "1":
        return "" if bits[0] == "0" else _arc(bits[0], notation)
    span = [r for r in rows or [] if r["start_seconds"] >= cue["start_seconds"] - 0.05
            and (next_start is None or r["start_seconds"] < next_start - 0.05)]
    arcs = {r.get("voice_arc") if r["state_bits"][1] == "1" else None for r in span}
    arc = arcs.pop() if len(arcs) == 1 else None
    return "Voz" if arc is None else f"Voz · {_arc(arc, notation)}"
