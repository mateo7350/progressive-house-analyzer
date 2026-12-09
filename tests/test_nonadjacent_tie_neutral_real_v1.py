"""2026-12-09 (point 6): a quadrature where the harmonic analysis tied between two NON-adjacent arcs must come out Neutral in the
plan - a real color there would be a bug. Verified on the real library (84 tracks / 177 windows, all Neutral). Reads
data/harm_plans only, so it runs only with PHA_REAL_DATA_ACCESS=1 (it never writes)."""
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import harmonic_compat_color_v1 as h  # noqa: E402


@unittest.skipUnless(os.environ.get("PHA_REAL_DATA_ACCESS") == "1", "needs the real data/harm_plans (PHA_REAL_DATA_ACCESS=1)")
class NonAdjacentTieIsNeutralTests(unittest.TestCase):
    def test_every_tie_window_in_every_stored_plan_is_neutral(self):
        bad, windows = [], 0
        for path in (ROOT / "data" / "harm_plans").glob("*.json"):
            if ".bak." in path.name:
                continue
            plan = (json.loads(path.read_text(encoding="utf-8")).get("plan") or {})
            rows = {round(r["start_seconds"], 3): r for r in plan.get("rows") or []}
            for w in (plan.get("harm_review_flags") or {}).get("nonadjacent_tie") or []:
                windows += 1
                row = rows.get(round(w["start_seconds"], 3))
                if row is None or row["state_bits"][0] != h.NEUTRAL_DIGIT:
                    bad.append((path.name, w["start_seconds"]))
        self.assertEqual(bad, [])
        self.assertGreater(windows, 0)


if __name__ == "__main__":
    unittest.main()
