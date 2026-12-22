"""The sentences about a grid offset, built from the numbers grid_offset_review_v1 stores in the plan. Kept out of the plan on
purpose: the plan holds only numbers, so rewording a sentence never makes a stored plan stale."""
from texts_v1 import TXT
import grid_offset_review_v1 as gor


def mmssmmm(ms: float) -> str:
    total = int(round(ms))
    return f"{total // 60000}:{total // 1000 % 60:02d},{total % 1000:03d}"


def message(review: dict) -> str | None:
    """The sentence for a flagged review (None when there is nothing to say)."""
    if not review or review.get("unmeasurable") or not review.get("flagged"):
        return None
    t = TXT.grid_offset_review_v1
    kind = review["kind"]
    if kind == gor.FIXABLE:
        side = t.lado_despues if review["calibrated_ms"] > 0 else t.lado_antes
        return t.corregible(abs(review["calibrated_ms"]), side, mmssmmm(review["proposed_first_beat_ms"]))
    return t.otro_problema if kind == gor.OTHER_PROBLEM else t.ambiguo
