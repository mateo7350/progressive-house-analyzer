"""The re-stamp is verified, never blind: recompute -> compare byte for byte -> re-stamp only if identical."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
import plan_restamp_verify_v1 as v  # noqa: E402

OLD, NEW = "old" * 10, "new" * 10


def doc(cid, plan="p", code=OLD, at="2026-01-01T00:00:00", **extra):
    return {"content_id": cid, "plan": {"x": plan}, "fingerprints": {"audio_sha256": "a", "grid_fingerprint": "g",
            "code_fingerprint": code}, "failed_reason": None, "computed_at": at, **extra}


def put(d: Path, cid: str, document: dict) -> None:
    (d / f"{cid}.json").write_text(json.dumps(document), encoding="utf-8")


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.real, self.sbx = Path(self.t.name, "real"), Path(self.t.name, "sbx")
        self.real.mkdir()
        self.sbx.mkdir()

    def test_fingerprints_and_timestamp_do_not_count(self):
        put(self.real, "1", doc("1"))
        put(self.sbx, "1", doc("1", code=NEW, at="2027-02-02T00:00:00"))
        self.assertEqual([r["result"] for r in v.compare_stores(self.real, self.sbx)], ["identical"])

    def test_any_difference_in_the_plan_is_caught_and_named(self):
        put(self.real, "1", doc("1", plan="a"))
        put(self.sbx, "1", doc("1", plan="b", code=NEW))
        r = v.compare_stores(self.real, self.sbx)[0]
        self.assertEqual((r["result"], r["changed_keys"]), ("differs", ["plan"]))

    def test_another_fingerprint_moving_is_not_identical_even_with_the_same_plan(self):
        put(self.real, "1", doc("1"))
        other = doc("1", code=NEW)
        other["fingerprints"]["audio_sha256"] = "changed"
        put(self.sbx, "1", other)
        self.assertEqual(v.compare_stores(self.real, self.sbx)[0]["result"], "differs")

    def test_a_missing_recalculation_and_a_deduped_duplicate_are_told_apart(self):
        put(self.real, "1", doc("1"))
        put(self.real, "2", doc("2"))
        r = {x["content_id"]: x["result"] for x in v.compare_stores(self.real, self.sbx, in_batch={"1"})}
        self.assertEqual(r, {"1": "missing_in_sandbox", "2": "not_in_batch"})
        self.assertFalse(v.all_identical([{"result": "missing_in_sandbox"}]))
        self.assertTrue(v.all_identical([{"result": "identical"}, {"result": "not_in_batch"}]))
        self.assertFalse(v.all_identical([{"result": "not_in_batch"}]))

    def test_bak_and_tmp_files_are_never_plans(self):
        put(self.real, "1", doc("1"))
        (self.real / "1.20261111_000000.bak.json").write_text("{}", encoding="utf-8")
        (self.real / "1.json.tmp").write_text("{}", encoding="utf-8")
        self.assertEqual([p.name for p in v.plan_files(self.real)], ["1.json"])


class RefusalTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.real = Path(self.t.name)
        put(self.real, "1", doc("1"))
        self.report = {"identical": True, "new_code_fingerprint": NEW, "real_data_untouched": True,
                       "real_plans_state": v.store_state(self.real)}

    def test_a_good_report_with_mate_ok_may_write(self):
        self.assertIsNone(v.refusal(self.report, self.real, NEW, mate_ok=True))

    def test_each_guard_refuses(self):
        self.assertIn("not identical", v.refusal({**self.report, "identical": False}, self.real, NEW, True))
        self.assertIn("different code", v.refusal(self.report, self.real, "other", True))
        self.assertIn("not trusted", v.refusal({**self.report, "real_data_untouched": False}, self.real, NEW, True))
        self.assertIn("OK", v.refusal(self.report, self.real, NEW, mate_ok=False))
        put(self.real, "1", doc("1", plan="moved"))
        self.assertIn("changed since", v.refusal(self.report, self.real, NEW, True))


class RestampTests(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.real = Path(self.t.name)
        put(self.real, "1", doc("1"))
        put(self.real, "2", doc("2"))                       # was not verified: never moves
        put(self.real, "3", doc("3", code="stale-for-other-reasons"))

    def read(self, cid):
        return json.loads((self.real / f"{cid}.json").read_text(encoding="utf-8"))

    def test_dry_run_changes_nothing(self):
        before = v.store_state(self.real)
        res = v.restamp(self.real, {"1"}, NEW, apply=False)
        self.assertEqual((res["restamped"], res["applied"]), (["1"], False))
        self.assertEqual(v.store_state(self.real), before)

    def test_only_verified_plans_move_and_nothing_else_changes(self):
        original = self.read("1")
        backup = Path(self.t.name + "_before")
        self.addCleanup(shutil.rmtree, backup, True)
        res = v.restamp(self.real, {"1"}, NEW, apply=True, backup_dir=backup)
        self.assertEqual(res["restamped"], ["1"])
        self.assertTrue(res["readback_ok"])
        self.assertEqual(json.loads((backup / "1.json").read_text(encoding="utf-8")), original)     # the copy has the OLD plan
        self.assertTrue((backup / "2.json").exists() and (backup / "3.json").exists())            # the whole store, not only 1
        moved = self.read("1")
        self.assertEqual(moved["fingerprints"]["code_fingerprint"], NEW)
        self.assertEqual({k: x for k, x in moved.items() if k != "fingerprints"}, {k: x for k, x in original.items() if k != "fingerprints"})
        self.assertEqual({k: x for k, x in moved["fingerprints"].items() if k != "code_fingerprint"},
                         {k: x for k, x in original["fingerprints"].items() if k != "code_fingerprint"})
        self.assertEqual(self.read("2")["fingerprints"]["code_fingerprint"], OLD)       # not verified: untouched
        self.assertEqual(self.read("3")["fingerprints"]["code_fingerprint"], "stale-for-other-reasons")
        self.assertTrue(list(self.real.glob("1.*.bak.json")), "the rewrite keeps harm_plan_store's .bak copy")


class RestampNeedsTheFullCopyTests(unittest.TestCase):
    """Process guard (2026-12-22): a real restamp once ran without the whole-store copy. The function now refuses."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.real = Path(self.t.name)
        put(self.real, "1", doc("1"))

    def test_writing_without_a_backup_directory_is_refused_and_nothing_moves(self):
        before = v.store_state(self.real)
        with self.assertRaises(ValueError):
            v.restamp(self.real, {"1"}, NEW, apply=True)
        self.assertEqual(v.store_state(self.real), before)

    def test_an_existing_backup_directory_is_never_reused(self):
        backup = Path(self.t.name + "_before")
        backup.mkdir()
        self.addCleanup(shutil.rmtree, backup, True)
        before = v.store_state(self.real)
        with self.assertRaises(ValueError):
            v.restamp(self.real, {"1"}, NEW, apply=True, backup_dir=backup)
        self.assertEqual(v.store_state(self.real), before)

    def test_the_command_line_hands_a_backup_directory_to_every_real_write(self):
        src = (Path(v.__file__)).read_text(encoding="utf-8")
        for call in ("restamp(pdp.HARM_PLAN_STORE_DIR", "accept_plans(pdp.HARM_PLAN_STORE_DIR"):
            seg = src[src.index(call):src.index(call) + 600]
            self.assertIn("backup_dir=", seg, f"{call} must pass backup_dir")


class AcceptTests(unittest.TestCase):
    """accept: the recomputed plans (differences looked at and approved) replace the stored ones, with a backup first."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        base = Path(self.t.name)
        self.real, self.sbx, self.backup = base / "real", base / "sbx", base / "backup"
        self.real.mkdir()
        self.sbx.mkdir()
        for cid in ("1", "2", "3"):
            old = doc(cid, plan="old")
            old["fingerprints"]["decisions_fingerprint"] = "d" + cid
            put(self.real, cid, old)
            new = doc(cid, plan="new", code=NEW)
            new["fingerprints"]["decisions_fingerprint"] = "d" + cid
            put(self.sbx, cid, new)
        self.results = v.compare_stores(self.real, self.sbx)
        self.dec = {"1": "d1", "2": "d2", "3": "d3"}.get

    def read(self, cid):
        return json.loads((self.real / f"{cid}.json").read_text(encoding="utf-8"))

    def run_accept(self, apply, results=None, dec=None):
        return v.accept_plans(self.real, self.sbx, results or self.results, NEW, dec or self.dec, apply, self.backup if apply else None)

    def test_dry_run_changes_nothing(self):
        before = v.store_state(self.real)
        out = self.run_accept(False)
        self.assertEqual((out["accepted"], out["applied"]), (["1", "2", "3"], False))
        self.assertEqual(v.store_state(self.real), before)
        self.assertFalse(self.backup.exists())

    def test_apply_backs_up_first_replaces_and_reads_back(self):
        before = v.store_state(self.real)
        out = self.run_accept(True)
        self.assertEqual((out["accepted"], out["readback_ok"]), (["1", "2", "3"], True))
        self.assertEqual(v.store_state(self.backup), before)                    # the whole store as it was
        self.assertEqual([self.read(c)["plan"] for c in "123"], [{"x": "new"}] * 3)
        self.assertEqual(self.read("1")["fingerprints"]["code_fingerprint"], NEW)

    def test_a_plan_whose_decisions_changed_since_the_check_is_left_alone(self):
        out = self.run_accept(True, dec={"1": "d1", "2": "CHANGED", "3": "d3"}.get)
        self.assertEqual(out["accepted"], ["1", "3"])
        self.assertEqual(out["left_alone"], [{"content_id": "2", "why": "a decision changed since the check"}])
        self.assertEqual(self.read("2")["plan"], {"x": "old"})

    def test_another_fingerprint_moving_is_never_accepted(self):
        other = json.loads((self.sbx / "1.json").read_text(encoding="utf-8"))
        other["fingerprints"]["audio_sha256"] = "other audio"
        put(self.sbx, "1", other)
        out = self.run_accept(False, v.compare_stores(self.real, self.sbx))
        self.assertEqual(out["accepted"], ["2", "3"])
        self.assertEqual(out["left_alone"][0]["why"], "another fingerprint moved")

    def test_refusals(self):
        report = {"batch": {"n_errors": 0}, "new_code_fingerprint": NEW, "real_plans_state": v.store_state(self.real),
                  "real_data_untouched": True}
        self.assertIsNone(v.accept_refusal(report, self.real, NEW, True))
        self.assertIn("OK", v.accept_refusal(report, self.real, NEW, False))
        self.assertIn("errors", v.accept_refusal({**report, "batch": {"n_errors": 2}}, self.real, NEW, True))
        self.assertIn("different code", v.accept_refusal(report, self.real, "other", True))
        put(self.real, "1", doc("1", plan="moved"))
        self.assertIn("changed since", v.accept_refusal(report, self.real, NEW, True))


if __name__ == "__main__":
    unittest.main()
