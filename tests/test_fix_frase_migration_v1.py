"""fix_frase_migration_v1 (2026-11-10): the correction must change kind compas->frase, add bars*BAR+beats
to grid_beat_index (never just change kind in place), read the real corrected seconds from a cached grid,
reset consumed_status to unconsumed, and refuse to touch anything that doesn't match exactly what was
expected (wrong decision_id, already-fixed kind) rather than guess."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import fix_frase_migration_v1 as fx  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402


class FixOneTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.directory = Path(self._tmp.name) / "decisions"
        self.grid_dir = Path(self._tmp.name) / "grid_cache"
        self.grid_dir.mkdir(parents=True)
        grid = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(200)]
        (self.grid_dir / "1.json").write_text(json.dumps({"grid": grid}), encoding="utf-8")
        self.entry = hd.record("1", "compas", grid_beat_index=39, seconds=19.5, plan_origin=39,
                               question="global_shift legado (bars=2, beats=0) - migrado sin verificación",
                               answer="si", tipo="confirmacion_legacy_unverified", directory=self.directory)
        hd.mark_consumption("1", self.entry["decision_id"], "respetada", self.directory)

    def test_corrects_kind_and_index_and_resets_consumption(self):
        result = fx.fix_one("1", self.entry["decision_id"], bars=2, beats=0,
                            directory=self.directory, grid_cache_dir=self.grid_dir)
        self.assertEqual(result["after"]["kind"], "frase")
        self.assertEqual(result["after"]["grid_beat_index"], 39 + 2 * 4)
        self.assertEqual(result["after"]["consumed_status"], "unconsumed")
        stored = hd.load("1", self.directory)
        self.assertEqual(stored[0]["kind"], "frase")
        self.assertEqual(stored[0]["grid_beat_index"], 47)

    def test_seconds_come_from_the_real_grid_at_the_corrected_index(self):
        result = fx.fix_one("1", self.entry["decision_id"], bars=2, beats=0,
                            directory=self.directory, grid_cache_dir=self.grid_dir)
        self.assertAlmostEqual(result["after"]["seconds"], 47 * 0.5)

    def test_decision_id_and_other_fields_are_preserved(self):
        result = fx.fix_one("1", self.entry["decision_id"], bars=2, beats=0,
                            directory=self.directory, grid_cache_dir=self.grid_dir)
        self.assertEqual(result["after"]["decision_id"], self.entry["decision_id"])
        self.assertEqual(result["after"]["answered_at"], self.entry["answered_at"])
        self.assertTrue(result["after"]["closes"])

    def test_unknown_decision_id_raises_without_changing_anything(self):
        with self.assertRaises(KeyError):
            fx.fix_one("1", "does-not-exist", bars=2, beats=0,
                      directory=self.directory, grid_cache_dir=self.grid_dir)
        self.assertEqual(hd.load("1", self.directory)[0]["kind"], "compas")

    def test_already_fixed_entry_is_refused_not_double_corrected(self):
        fx.fix_one("1", self.entry["decision_id"], bars=2, beats=0,
                  directory=self.directory, grid_cache_dir=self.grid_dir)
        with self.assertRaises(ValueError):
            fx.fix_one("1", self.entry["decision_id"], bars=2, beats=0,
                      directory=self.directory, grid_cache_dir=self.grid_dir)
        self.assertEqual(hd.load("1", self.directory)[0]["grid_beat_index"], 47)  # not corrected twice


if __name__ == "__main__":
    unittest.main()
