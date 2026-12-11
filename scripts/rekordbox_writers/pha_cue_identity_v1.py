"""pha_cue_identity_v1 (2026-12-10): THE one place that decides "is this memory cue one of PHA's?".

Since 2026-12-11 the answer is the row (ID + UUID) recorded in the track's write snapshot, like hot cues: the comment
is then free text, and a PHA cue whose comment, position or colour changed is a manual edit. The comment rule below is
only for tracks whose snapshot has no row IDs (never written by the current writer); delete it when none is left.

Before this module the same decision was repeated in several places with TWO different criteria (the writer's strict
``^PHA [0-6][01][01]$`` and a looser ``^PHA `` prefix used by the reader side and the old-library migration). Opus
(2026-12-10) unified them on the STRICT one: a comment like "PHA algo" (a hand edit) would otherwise be PHA's for the
reader but foreign for the writer - at best a verification failure, at worst a cue mate touched getting deleted. Fewer
cues recognized as PHA's = less risk of deleting something that is not ours; such a cue is a manual edit and is kept.
On the real library all 995 memory cues match the strict pattern (checked 2026-12-10), so nothing changes in the data.

No imports besides ``re``: it must stay importable from rekordbox_sync, the adapter and the writer without cycles."""
from __future__ import annotations

import re

# HARM scheme (2026-10-16) widens position 0 from a bit to a digit 0-6 (Neutral + 6 circle-of-fifths arcs); positions
# 1-2 stay plain bits for every scheme (HVR/MVR keep "000".."111") - a strict superset of the old r"^PHA [01]{3}$".
PHA_RE = re.compile(r"^PHA [0-6][01][01]$")


def es_cue_de_pha(comment: str | None) -> bool:
    """True only for the exact PHA format (fullmatch of PHA_RE). None / empty / any other text -> False."""
    return bool(comment) and bool(PHA_RE.fullmatch(comment))


def clave_de_fila(cue: dict) -> tuple[str, str]:
    return (str(cue.get("id")), str(cue.get("uuid")))


def contenido(cue: dict) -> tuple:
    """What a person can change on a memory cue: position, colour, comment."""
    return (int(cue["in_ms"]), int(cue["color"]), cue.get("comment") or "")


def tiene_filas(registrados: list[dict] | None) -> bool:
    """True when a write snapshot names the rows it wrote, so ownership is decided by row and never by text."""
    return bool(registrados) and all(c.get("id") and c.get("uuid") for c in registrados)


def cues_de_pha(vivos: list[dict], registrados: list[dict] | None = None) -> list[dict]:
    """The live memory cues that are PHA's. ``registrados`` = the write snapshot's "cues" (None: never written)."""
    if tiene_filas(registrados):
        filas = {clave_de_fila(c) for c in registrados}
        return [c for c in vivos if clave_de_fila(c) in filas]
    return [c for c in vivos if es_cue_de_pha(c.get("comment"))]
