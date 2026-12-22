"""Two-way contract between what the backend can PRODUCE as a review flag and what the screen has a LABEL for (2026-12-09).

"Ghost" labels (Melodía, Ritmo, Desfase grande...) were on screen for codes no part of the real pipeline emits any more. The
list of producible codes is measured here, not declared: ``compute_flags`` is run exactly the way the real caller
(harm_review_v1.track_entry) runs it, with the inputs the HARM plan can really carry. The result is written to
frontend/devserver/__tests__/fixtures/producible_flag_codes.json, and frontend reviewLogic.test.ts requires its REASON_LABEL
and REASON_ORDER to match it. Regenerate with:  PHA_UPDATE_FIXTURES=1 python -m unittest tests.test_review_flag_labels_contract
"""
from __future__ import annotations

import itertools
import json
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from review_flags import compute_flags  # noqa: E402

FIXTURE = ROOT / "frontend" / "devserver" / "__tests__" / "fixtures" / "producible_flag_codes.json"
GRID = [{"time_ms": 1000 + 500 * i, "beat_in_bar": i % 4 + 1} for i in range(64)]
WINDOWS = [{"start_seconds": 12.0, "end_seconds": 28.0, "quadratures": [1]}]


def _harm_flag_keys_the_plan_can_carry() -> set[str]:
    """The keys build_harm_plan() really puts into plan["harm_review_flags"] (read from its source, so a new key shows up here)."""
    src = (ROOT / "scripts" / "product" / "build_harm_plan_v1.py").read_text(encoding="utf-8")
    return set(re.findall(r'harm_review_flags\["(\w+)"\]\s*=', src))


def _harm_cue_plan(n_cues: int, harm_keys: set[str], unified_phase, grid_offset=None) -> dict:
    """Exactly the keys harm_review_v1.track_entry() hands to compute_flags (see that file)."""
    cues = [{"start_seconds": 2.0 + 16.0 * i, "state_bits": "100"} for i in range(n_cues)]
    return {"cues": cues, "unified_phase": unified_phase,
            "harm_review_flags": {k: WINDOWS for k in harm_keys}, "harm_compressed": False,
            "grid_offset_review": grid_offset}


def measure_producible_codes() -> list[str]:
    harm_keys = _harm_flag_keys_the_plan_can_carry()
    phases = [None,
              {"severity": "bloqueante", "message": "m", "bar_status": "conflicto", "phrase_status": "conflicto"},
              {"severity": "informativa", "message": "m", "bar_status": "autocorregido", "phrase_status": "confirmado"}]
    offsets = [None, {"unmeasurable": True, "why": "x"},
               {"unmeasurable": False, "flagged": True, "kind": "corregible", "calibrated_ms": -115.0, "mad_ms": 3.0, "n": 99,
                "proposed_first_beat_ms": 0.0, "first_beat_ms": 115.0, "segments": []}]
    codes: set[str] = set()
    for n, keys, up, grid, go in itertools.product((0, 4, 11), (set(), harm_keys), phases, (None, GRID), offsets):
        for f in compute_flags(_harm_cue_plan(n, keys, up, go), grid, in_rekordbox=True):
            codes.add(f["code"])
    return sorted(codes)


class ReviewFlagLabelsContractTests(unittest.TestCase):
    def test_the_producible_codes_are_what_the_screen_has_labels_for(self):
        measured = measure_producible_codes()
        self.assertTrue(measured, "nothing is producible: the measurement itself is broken")
        if os.environ.get("PHA_UPDATE_FIXTURES") == "1":
            FIXTURE.write_text(json.dumps({"codes": measured}, indent=2) + "\n", encoding="utf-8")
        stored = json.loads(FIXTURE.read_text(encoding="utf-8"))["codes"]
        self.assertEqual(stored, measured,
                         "the flags the backend can produce changed: run with PHA_UPDATE_FIXTURES=1, then update REASON_LABEL / "
                         "REASON_ORDER in frontend/src/prepare/reviewLogic.ts (frontend test reviewLogic.test.ts enforces them)")

    def test_the_old_ghost_codes_are_not_producible(self):
        measured = set(measure_producible_codes())
        for ghost in ("LARGE_OFFSET", "MELODY_PENDING", "RHYTHM_BANDS_PENDING", "MELODY_CONFUSION", "KICK_FILTER_POSSIBLE",
                      "VOCAL_QUESTIONS_PENDING", "CONTEXT_UNREADABLE", "NOT_IN_REKORDBOX"):
            self.assertNotIn(ghost, measured)


if __name__ == "__main__":
    unittest.main()
