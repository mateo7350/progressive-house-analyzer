"""Names as a person reads them: Rekordbox's artist and title when it has them, with garbled accents repaired.

Pure. Nothing is ever written back: Rekordbox and the stored files keep their own text."""
from __future__ import annotations

import re

# UTF-8 text that was read as Latin-1/Windows-1252 somewhere on the way ("AdriÃ FalcÃ³" for "Adrià Falcó")
# The second character is a UTF-8 continuation byte read as Latin-1 (U+0080-U+00BF) or as Windows-1252, which turns
# some of those bytes into "œ", "€", "–"... ("ÃœSHM" for "ÜSHM")
_GARBLED = re.compile("[ÂÃ][\u0080-¿€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ]|â€")


def fix_mojibake(text: str | None) -> str:
    """The repaired text, or the text as it was when it does not look garbled or cannot be repaired cleanly."""
    text = str(text or "")
    if not _GARBLED.search(text):
        return text
    for codec in ("latin-1", "cp1252"):
        try:
            return text.encode(codec).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return text


def display_name(pha_name: str | None, artist: str | None, title: str | None) -> str:
    """"Artist — Title" from Rekordbox; PHA's own name is the fallback (and keeps its artist when Rekordbox has none)."""
    pha = fix_mojibake(pha_name).strip()
    artist, title = fix_mojibake(artist).strip(), fix_mojibake(title).strip()
    if artist and title:
        return f"{artist} — {title}"
    if title and " — " not in pha:
        return title
    return pha
