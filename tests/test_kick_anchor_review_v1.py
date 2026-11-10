"""PASO B (2026-10-21): unit tests for kick_anchor_review_v1.phrase_uncertain_severity() - the real kick anchor
tests requested after the real-data validation (71.9% of real anchors exactly on a 4-compas subdivision; a
further +-1 pulse group was found but is NOT trusted here pending a separate investigation). Zero tolerance,
>=2 agreeing anchors required. (The review_flags.py wiring this file originally also tested - PHRASE_UNCERTAIN
downgraded by plan["phrase_kick_support"] - was removed the same day by FRENTE 2: see the comment near the
bottom of this file.)"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

try:
    from phase_anchors_v1 import Anchor  # noqa: E402
    from kick_anchor_review_v1 import phrase_uncertain_severity, PHRASE_SUBDIVISION_PULSES  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)


def test_two_exact_anchors_is_informative():
    origin = 10
    anchors = [Anchor(origin + 16, "kick"), Anchor(origin + 48, "kick")]  # +1 and +3 subdivisions, both exact
    assert phrase_uncertain_severity(anchors, origin) == "informative"


def test_one_exact_anchor_is_blocking():
    origin = 10
    anchors = [Anchor(origin + 16, "kick")]  # a single exact anchor is not enough evidence
    assert phrase_uncertain_severity(anchors, origin) == "blocking"


def test_two_anchors_off_by_one_pulse_is_blocking():
    origin = 10
    # zero tolerance: +-1 pulse from the subdivision does NOT count as aligned, even with 2 anchors
    anchors = [Anchor(origin + 17, "kick"), Anchor(origin + 47, "kick")]
    assert phrase_uncertain_severity(anchors, origin) == "blocking"


def test_mutation_shifted_origin_flips_the_flag():
    """The same 2 anchors that are informative against the real origin must become blocking (or at least not stay
    informative) once the origin is shifted - the severity has to track the real subdivision, not a fixed beat."""
    origin = 10
    anchors = [Anchor(origin + 16, "kick"), Anchor(origin + 48, "kick")]
    assert phrase_uncertain_severity(anchors, origin) == "informative"
    shifted_origin = origin + 8  # half a subdivision away - neither anchor lands on a multiple of 16 from here
    assert phrase_uncertain_severity(anchors, shifted_origin) == "blocking"


def test_no_anchors_is_blocking():
    assert phrase_uncertain_severity([], 10) == "blocking"


def test_subdivision_is_16_pulses_four_compases():
    assert PHRASE_SUBDIVISION_PULSES == 16


# ---- review_flags.py wiring: the PHRASE_UNCERTAIN/phrase_kick_support severity-only wiring tested here was
# removed on 2026-10-21 (FRENTE 2) - PHASE_DISAGREEMENT, PHRASE_NO_ANCHOR, EMPTY_INTRO and PHRASE_UNCERTAIN are
# all replaced by the single UNIFIED_PHASE flag (scripts/product/unified_phase_v1.py), which never reads
# plan["phrase_kick_support"] - that field (and phrase_uncertain_severity() above) stay as working, independently
# tested building blocks, just no longer wired into a live flag. See tests/test_unified_phase_v1.py for the new
# wiring's own guarantees (U1-U8), already verified unmodified from the Opus specification.
