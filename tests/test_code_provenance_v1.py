"""Tests for code_provenance_v1.py (2026-10-26) - the general hash+real-timestamp stamping mechanism, built to
replace "is this cache non-empty?" as a staleness check (that check lets an old, short unified_phase format
through, since it's non-empty but missing fields a newer version always writes)."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import code_provenance_v1 as cp  # noqa: E402


class CodeHashTests(unittest.TestCase):
    def test_hash_is_stable_for_the_same_file_contents(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.py"
            p.write_text("x = 1\n", encoding="utf-8")
            self.assertEqual(cp.code_hash(p), cp.code_hash(p))

    def test_hash_changes_when_file_contents_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.py"
            p.write_text("x = 1\n", encoding="utf-8")
            h1 = cp.code_hash(p)
            p.write_text("x = 2\n", encoding="utf-8")
            h2 = cp.code_hash(p)
            self.assertNotEqual(h1, h2)

    def test_hash_is_order_independent_across_multiple_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a.py", Path(tmp) / "b.py"
            a.write_text("a\n", encoding="utf-8")
            b.write_text("b\n", encoding="utf-8")
            self.assertEqual(cp.code_hash(a, b), cp.code_hash(b, a))

    def test_hash_is_short_hex(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.py"
            p.write_text("x\n", encoding="utf-8")
            h = cp.code_hash(p)
            self.assertEqual(len(h), 16)
            int(h, 16)  # valid hex


class StampTests(unittest.TestCase):
    def test_stamp_adds_code_hash_and_generated_at_without_mutating_the_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.py"
            p.write_text("x\n", encoding="utf-8")
            original = {"severity": "ninguna"}
            stamped = cp.stamp(original, p)
            self.assertEqual(original, {"severity": "ninguna"})  # untouched
            self.assertIn("code_hash", stamped)
            self.assertIn("generated_at", stamped)
            self.assertEqual(stamped["severity"], "ninguna")

    def test_generated_at_is_a_real_timestamp_not_a_file_mtime(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.py"
            p.write_text("x\n", encoding="utf-8")
            t0 = time.time()
            stamped = cp.stamp({}, p)
            t1 = time.time()
            from datetime import datetime
            ts = datetime.fromisoformat(stamped["generated_at"]).timestamp()
            self.assertGreaterEqual(ts, t0 - 1)
            self.assertLessEqual(ts, t1 + 1)


class UnifiedPhaseConvenienceTests(unittest.TestCase):
    def test_unified_phase_sources_point_at_real_existing_files(self):
        for path in cp.UNIFIED_PHASE_SOURCES:
            self.assertTrue(path.is_file(), f"missing: {path}")

if __name__ == "__main__":
    unittest.main()
