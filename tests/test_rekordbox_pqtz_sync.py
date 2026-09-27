"""Snap/colour guards of the single Rekordbox sync module (synthetic grid, no Rekordbox)."""
import re
import sys
import unittest
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

from src.rekordbox_pqtz import snap_cues_to_downbeat, snap_cues_to_pqtz  # noqa: E402
import rekordbox_sync as sync  # noqa: E402

# 120 BPM: a beat every 500 ms, bar position cycles 1..4, first beat at 1000 ms.
GRID = [{"beat_index": i, "beat_in_bar": i % 4 + 1, "tempo_x100": 12000, "time_ms": 1000 + 500 * i} for i in range(200)]
BAR = 2000  # ms per bar; beat_in_bar==1 at 1000 + k*2000


def plan(times_ms, bits="000", label="GREEN"):
    return {"content_id": "1", "path": "x.wav",
            "cues": [{"start_seconds": t / 1000, "state_bits": bits, "color_label": label,
                      "source_color_label": label} for t in times_ms]}


class SnapTests(unittest.TestCase):
    def test_happy_path_late_25ms(self):
        cues = [1000 + 25 + BAR * k for k in (1, 4, 9)]
        with warnings.catch_warnings():
            warnings.simplefilter("error")  # all on downbeats -> no warning
            res = snap_cues_to_pqtz(cues, GRID)
        self.assertEqual([r["pqtz_ms"] for r in res], [3000, 9000, 19000])
        self.assertTrue(all(r["offset_ms"] == 25 and r["beat_in_bar"] == 1 for r in res))

    def test_index_not_assumed_equal_time_is_used(self):
        # nearest by time even when grid rows are unsorted
        res = snap_cues_to_pqtz([5010], list(reversed(GRID)))
        self.assertEqual(res[0]["pqtz_ms"], 5000)

    def test_inconsistent_offsets_warn_not_raise(self):
        with self.assertWarnsRegex(UserWarning, "inconsistent"):
            res = snap_cues_to_pqtz([3000 + 2, 5000 + 20], GRID)
        self.assertEqual([r["pqtz_ms"] for r in res], [3000, 5000])

    def test_two_cues_same_beat_raise(self):
        with self.assertRaisesRegex(ValueError, "same PQTZ beat"):
            snap_cues_to_pqtz([3000, 3004], GRID)

    def test_distance_over_half_beat_raises(self):
        with self.assertRaisesRegex(ValueError, "half interval"):
            snap_cues_to_pqtz([3250], GRID)
        with self.assertRaisesRegex(ValueError, "half interval"):
            snap_cues_to_pqtz([500], GRID)  # before the first beat

    def test_empty_grid_raises(self):
        for grid in ([], None):
            with self.assertRaisesRegex(ValueError, "empty"):
                snap_cues_to_pqtz([3000], grid)

    def test_off_downbeat_warns_not_raises(self):
        with self.assertWarns(UserWarning):
            res = snap_cues_to_pqtz([1500 + 3], GRID)
        self.assertTrue(res[0]["off_downbeat"])


class DecisionTests(unittest.TestCase):
    def test_happy_track_ok(self):
        d = sync.decide_track(plan([3025, 5025]), GRID)
        self.assertEqual(d["status"], "OK")
        self.assertEqual([c["pqtz_ms"] for c in d["cues"]], [3000, 5000])

    def test_source_label_ignored_color_derived_from_bits(self):
        d = sync.decide_track(plan([3025], bits="101", label="PINK"), GRID)  # canonical is BLUE
        self.assertEqual(d["status"], "OK")
        self.assertEqual(d["cues"][0]["color"], 6)
        self.assertEqual(d["cues"][0]["color_label"], "BLUE")
        self.assertEqual(d["source_color_mismatches"], 1)  # info only
        self.assertEqual(sync.decide_track(plan([3025], bits="101", label="BLUE"), GRID)["source_color_mismatches"], 0)

    def test_invalid_state_bits_block(self):
        for bits in ("999", None):
            d = sync.decide_track(plan([3025], bits=bits, label="X"), GRID)
            self.assertEqual(d["status"], "BLOCKED")
            self.assertIn("STATE_BITS_INVALID", d["reasons"][0])

    def test_adapters_derive_color_from_bits(self):
        c = sync._cue({"start_seconds": 1.0, "state_bits": "101", "color": "PINK", "djmd_cue_color": 0}, "PINK")
        self.assertEqual((c["color_label"], c["source_color_label"]), ("BLUE", "PINK"))
        self.assertIsNone(sync._cue({"start_seconds": 1.0}, None)["color_label"])
        p = plan([3000]); p["cues"][0]["source_djmd_cue_color"] = 0; p["cues"][0]["state_bits"] = "101"
        self.assertTrue(sync.source_color_mismatch(p["cues"][0]))

    def test_needs_manual_review_rules_dont_block(self):
        self.assertFalse(sync.decide_track(plan([3025, 5025]), GRID)["needs_manual_review"])
        d = sync.decide_track(plan([3000 + 60 - 0.0 - 0]), GRID)  # +60 ms median, but still < half beat
        self.assertTrue(d["needs_manual_review"]); self.assertEqual(d["status"], "OK")

    def test_frame_from_ms(self):
        self.assertEqual(sync.frame_from_ms(3000), 450)


def tempo_change_grid():
    """Non-constant tempo: 500 ms beats for 40 beats, then 400 ms beats."""
    t, out = 1000, []
    for i in range(160):
        out.append({"beat_index": i, "beat_in_bar": i % 4 + 1, "tempo_x100": 12000 if i < 40 else 15000, "time_ms": t})
        t += 500 if i < 40 else 400
    return out


class DownbeatTests(unittest.TestCase):
    def at(self, grid, idx, late=25):
        return grid[idx]["time_ms"] + late

    def test_constant_phase_plus_one_beat(self):
        cues = [2500 + 25, 4500 + 25, 6500 + 25]  # all on beat 4 of the bar
        r = snap_cues_to_downbeat(cues, GRID)
        self.assertEqual(r["shifts"], [1, 1, 1])
        self.assertTrue(r["phase_consistent"])
        self.assertEqual([c["pqtz_ms"] for c in r["cues"]], [3000, 5000, 7000])
        self.assertTrue(all(c["beat_in_bar"] == 1 for c in r["cues"]))
        d = sync.decide_track(plan(cues), GRID)
        self.assertEqual(d["status"], "OK")
        self.assertEqual([c["pqtz_ms"] for c in d["cues"]], [3000, 5000, 7000])
        self.assertFalse(d["needs_manual_review"])  # downbeat fix applied, offset small

    def test_constant_phase_minus_one_beat(self):
        r = snap_cues_to_downbeat([1500 + 20, 3500 + 20], GRID)  # 2nd pulse
        self.assertEqual(r["shifts"], [-1, -1])
        self.assertEqual([c["pqtz_ms"] for c in r["cues"]], [1000, 3000])

    def test_mixed_phase_is_inconsistent_and_not_moved(self):
        cues = [1500 + 10, 2500 + 10]  # shifts -1 and +1
        r = snap_cues_to_downbeat(cues, GRID)
        self.assertFalse(r["phase_consistent"])
        self.assertEqual(sorted(r["shifts"]), [-1, 1])
        d = sync.decide_track(plan(cues), GRID)
        self.assertEqual(d["status"], "PHASE_INCONSISTENT")
        self.assertTrue(d["needs_manual_review"])
        self.assertEqual([c["pqtz_ms"] for c in d["cues"]], [1500, 2500])  # left where the simple snap put them
        self.assertFalse(any(c["moved_to_downbeat"] for c in d["cues"]))

    def test_shift_zero_and_nonzero_mixed_is_inconsistent(self):
        d = sync.decide_track(plan([3000 + 5, 4500 + 5]), GRID)  # downbeat + 2nd pulse
        self.assertEqual(d["status"], "PHASE_INCONSISTENT")

    def test_already_correct_track_unchanged(self):
        cues = [3000 + 12, 5000 + 12, 9000 + 12]
        r = snap_cues_to_downbeat(cues, GRID)
        self.assertEqual(r["shifts"], [0, 0, 0])
        self.assertTrue(r["phase_consistent"])
        self.assertEqual([c["pqtz_ms"] for c in r["cues"]], [c["simple_ms"] for c in r["cues"]])
        d = sync.decide_track(plan(cues), GRID)
        self.assertEqual((d["status"], d["constant_shift"]), ("OK", 0))

    def test_non_constant_tempo_grid_uses_time(self):
        g = tempo_change_grid()
        idx = [37, 45, 61]  # all bib == 2, before/after the tempo change
        self.assertTrue(all(g[i]["beat_in_bar"] == 2 for i in idx))
        r = snap_cues_to_downbeat([self.at(g, i) for i in idx], g)
        self.assertEqual(r["shifts"], [-1, -1, -1])
        self.assertEqual([c["pqtz_ms"] for c in r["cues"]], [g[i - 1]["time_ms"] for i in idx])

    def test_downbeat_guards_still_apply(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            snap_cues_to_downbeat([3000], [])
        with self.assertRaisesRegex(ValueError, "same PQTZ beat"):
            snap_cues_to_downbeat([3000, 3004], GRID)
        with self.assertRaisesRegex(ValueError, "half interval"):
            snap_cues_to_downbeat([3250], GRID)
        with self.assertRaisesRegex(ValueError, "no beat_in_bar==1"):
            snap_cues_to_downbeat([3000], [{**g, "beat_in_bar": 2} for g in GRID])

    def test_writer_and_readback_wiring(self):
        text = (WRITERS / "rekordbox_sync.py").read_text(encoding="utf-8")
        self.assertIn("bib_by_ms.get(int(c.InMsec)) == x[\"beat_in_bar\"]", text)  # readback demands beat_in_bar == 1
        self.assertIn("PHASE_INCONSISTENT", text)  # skipped, never written


class StaticWriterTests(unittest.TestCase):
    INSERT = re.compile(r"\b(?:tables\.)?(?:DjmdCue|ContentCue)\(")
    LEGACY = "PHA-LEGACY-NO-SNAP-DEPRECATED"

    def test_legacy_writers_abort_without_env_override(self):
        for path in sorted(WRITERS.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            if self.LEGACY in text:
                self.assertIn("PHA_ALLOW_LEGACY_WRITER", text, path.name)
                self.assertIn("rekordbox_sync.py", text, path.name)
                self.assertRegex(text, r'if __name__ == "__main__":\r?\n\s+import os as _os\r?\n\s+if _os.environ.get\("PHA_ALLOW_LEGACY_WRITER"\) != "1":\r?\n\s+raise SystemExit', path.name)

    def test_every_cue_inserting_writer_snaps_or_is_marked_legacy(self):
        offenders = []
        for path in sorted(WRITERS.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            if self.INSERT.search(text) and "snap_cues_to_pqtz" not in text and self.LEGACY not in text:
                offenders.append(path.name)
        self.assertEqual(offenders, [], "cue-inserting scripts without snap_cues_to_pqtz")

    def test_legacy_marker_never_on_the_sync_module(self):
        self.assertNotIn(self.LEGACY, (WRITERS / "rekordbox_sync.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
