"""A decision remembers where it came from, and the real store refuses one that came from a test."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import decision_origin_v1 as dor  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import review_decisions as rd  # noqa: E402

REAL = ROOT / "data" / "human_decisions"


def _record(directory):
    return hd.record("1", "voz", 0, 10.0, 0, "q", "si", end_seconds=26.0, directory=directory)


class OriginTests(unittest.TestCase):
    def test_what_a_test_saves_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(_record(Path(tmp))["origin"], dor.TEST)
            self.assertEqual(rd.save_decision("k", {"cues": []}, None, {"status": "pending"}, Path(tmp))["origin"], dor.TEST)

    def test_the_real_stores_refuse_it_before_touching_anything(self):
        before = sorted(p.name for p in REAL.glob("*")) if REAL.is_dir() else None
        for write in (lambda: _record(REAL), lambda: hd.revoke_last("1", REAL),
                      lambda: rd.save_decision("k", {"cues": []}, None, {"status": "pending"}, ROOT / "data" / "review_decisions")):
            self.assertRaises(dor.TestDecisionInRealStore, write)
        self.assertEqual(sorted(p.name for p in REAL.glob("*")) if REAL.is_dir() else None, before)

    def test_the_app_is_pantalla_and_an_automated_browser_is_a_test(self):
        outside_a_test = {k: v for k, v in os.environ.items() if k not in (dor.CHILD_OF_TEST_ENV, "PHA_TEST_RUN", "PHA_SANDBOX_DIR")}
        with mock.patch.dict(os.environ, {**outside_a_test, dor.SCREEN_ENV: dor.PANTALLA}, clear=True), \
                mock.patch.object(dor, "_under_test_runner", return_value=False):
            self.assertEqual((dor.current(), dor.check(REAL)), (dor.PANTALLA, dor.PANTALLA))
            with dor.screen_request(True):
                self.assertRaises(dor.TestDecisionInRealStore, dor.check, REAL)
            self.assertEqual(dor.current(), dor.PANTALLA)

    def test_an_entry_point_imported_by_a_test_does_not_switch_on_real_data(self):
        clean = {k: v for k, v in os.environ.items() if k != "PHA_REAL_DATA_ACCESS"}
        with mock.patch.dict(os.environ, clean, clear=True):
            dor.opt_in_real_data()
            self.assertNotIn("PHA_REAL_DATA_ACCESS", os.environ)
            with mock.patch.dict(os.environ, {dor.CHILD_OF_TEST_ENV: ""}), \
                    mock.patch.object(dor, "_under_test_runner", return_value=False):
                dor.opt_in_real_data()
                self.assertEqual(os.environ["PHA_REAL_DATA_ACCESS"], "1")  # the app itself still gets its data

    def test_a_sandbox_copy_keeps_accepting_its_test_answers(self):
        with mock.patch.dict(os.environ, {"PHA_SANDBOX_DIR": str(ROOT)}):
            self.assertEqual(dor.check(REAL), dor.TEST)  # this root IS the sandbox: its data/ is a copy
        with mock.patch.dict(os.environ, {"PHA_SANDBOX_DIR": str(ROOT / "elsewhere")}):
            self.assertRaises(dor.TestDecisionInRealStore, dor.check, REAL)


if __name__ == "__main__":
    unittest.main()
