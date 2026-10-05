"""Preguntas (2026-10-02): the vocal si/no/no_se mechanism extended to the Melody and Rhythm bits.

Synthetic contexts, temporary answer folders for the three kinds; no model run, no Rekordbox, no DB."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers"):
    sys.path.insert(0, str(p))

import review_flags as rf  # noqa: E402
import vocal_questions as vq  # noqa: E402
from rhythm_jump_rule import rhythm_edges  # noqa: E402

ON, OFF = [0.5] * 8, [0.0] * 8
LEN = 15.0


def make_ctx(n=5, melody_bars=None, rhythm=None, activity=None, harmonic=1):
    quads = [{"quadrature": i + 1, "start_seconds": i * LEN, "end_seconds": (i + 1) * LEN, "harmonic": harmonic,
              "rhythm_loaded": (rhythm or [1] * n)[i], "rhythm_activity": (activity or [4.0] * n)[i], "vocal": 0} for i in range(n)]
    native = [{"time_start": round(k * 0.05, 3), "time_end": round((k + 1) * 0.05, 3), "vocal_score": 0.0} for k in range(int(n * LEN / 0.05))]
    ctx = {"content_id": "999", "track_id": None, "track": "T", "path": "x.wav", "source": "old", "audio_sha256": "sha", "quadratures": quads, "native": native}
    if melody_bars is not None:
        ctx["melody"] = {"quadratures": [{"bars": b, "f0_median_hz": 300.0, "one_note_share": 0.3} for b in melody_bars]}
    return ctx


class TempAnswers(unittest.TestCase):
    """Every kind's answers folder points at a fresh temp dir (the real data/ folders are never touched)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.saved = (vq.ANSWERS_DIR, vq.MELODY_ANSWERS_DIR, vq.RHYTHM_ANSWERS_DIR)
        vq.ANSWERS_DIR, vq.MELODY_ANSWERS_DIR, vq.RHYTHM_ANSWERS_DIR = base / "vocal", base / "melody", base / "rhythm"

    def tearDown(self):
        vq.ANSWERS_DIR, vq.MELODY_ANSWERS_DIR, vq.RHYTHM_ANSWERS_DIR = self.saved
        self.tmp.cleanup()

    def bits(self, ctx):
        """(M or H, V, R) per quadrature, from the final cues' runs - read back through effective_state."""
        st = vq.effective_state(ctx)
        return st


class StoragePerKindTests(TempAnswers):
    def test_each_kind_has_its_own_folder_and_fingerprint(self):
        ctx = make_ctx(melody_bars=[OFF, ON, OFF, ON, OFF])
        vq.save_answer(ctx, 2, "no", kind="melody")
        vq.save_answer(ctx, 3, "si", kind="rhythm")
        self.assertTrue((vq.MELODY_ANSWERS_DIR / "999.json").is_file())
        self.assertTrue((vq.RHYTHM_ANSWERS_DIR / "999.json").is_file())
        self.assertFalse((vq.ANSWERS_DIR / "999.json").exists())  # the vocal folder is never written by them
        m = json.loads((vq.MELODY_ANSWERS_DIR / "999.json").read_text(encoding="utf-8"))
        self.assertEqual(m["answers"][0]["fingerprint"], vq.kind_fingerprint(ctx, "melody"))
        self.assertNotEqual(vq.kind_fingerprint(ctx, "melody"), vq.kind_fingerprint(ctx, "rhythm"))
        self.assertEqual(vq.kind_answers(ctx, "melody")[0], {2: "no"})
        self.assertEqual(vq.kind_answers(ctx, "rhythm")[0], {3: "si"})

    def test_melody_answer_goes_stale_when_the_evidence_changes(self):
        ctx = make_ctx(melody_bars=[OFF, ON, OFF, ON, OFF])
        vq.save_answer(ctx, 2, "no", kind="melody")
        changed = make_ctx(melody_bars=[OFF, ON, ON, ON, OFF])
        applied, stale, _ = vq.kind_answers(changed, "melody")
        self.assertEqual((applied, stale), ({}, [2]))

    def test_rhythm_answer_goes_stale_when_the_activity_changes(self):
        ctx = make_ctx()
        vq.save_answer(ctx, 2, "no", kind="rhythm")
        applied, stale, _ = vq.kind_answers(make_ctx(activity=[4.0, 3.9, 4.0, 4.0, 4.0]), "rhythm")
        self.assertEqual((applied, stale), ({}, [2]))

    def test_melody_answers_need_melody_evidence(self):
        with self.assertRaises(ValueError):
            vq.save_answer(make_ctx(), 1, "si", kind="melody")

    def test_undo_per_kind(self):
        ctx = make_ctx(melody_bars=[OFF] * 5)
        vq.save_answer(ctx, 1, "si", kind="melody")
        self.assertTrue(vq.undo_answer(ctx, 1, kind="melody"))
        self.assertEqual(vq.kind_answers(ctx, "melody")[0], {})


class VoiceUnchangedTests(TempAnswers):
    def test_vocal_fingerprint_and_folder_are_the_old_ones(self):
        ctx = make_ctx()
        self.assertEqual(vq.kind_fingerprint(ctx, "vocal"), vq.fingerprint(ctx))
        self.assertEqual(vq.answers_dir(), vq.ANSWERS_DIR)
        entry = vq.save_answer(ctx, 1, "si")  # no kind: exactly the vocal call of always
        self.assertEqual(sorted(entry), ["answered_at", "cuadrante", "fingerprint", "quadrature", "respuesta"])
        self.assertEqual(entry["fingerprint"], vq.fingerprint(ctx))
        self.assertTrue((vq.ANSWERS_DIR / "999.json").is_file())

    def test_no_melody_or_rhythm_answers_means_the_old_cues(self):
        for ctx in (make_ctx(rhythm=[1, 0, 1, 1, 0]), make_ctx(melody_bars=[ON, OFF, ON, OFF, OFF], rhythm=[1, 1, 0, 1, 1])):
            st = vq.effective_state(ctx)
            legacy = vq.cues_from_bits(ctx, st["bits"])  # the old call: bits only
            self.assertEqual(st["cues"], legacy)
            self.assertEqual(st["rhythm"], [q["rhythm_loaded"] for q in ctx["quadratures"]])
            self.assertEqual((st["melody_applied"], st["rhythm_applied"]), ({}, {}))
            self.assertEqual(vq.cues_from_bits(ctx, st["bits"], rhythm=None, melody_answers=None), legacy)

    def test_vocal_answer_still_drives_the_vocal_bit(self):
        ctx = make_ctx(rhythm=[1] * 5)
        vq.save_answer(ctx, 3, "si")
        st = vq.effective_state(ctx)
        self.assertEqual(st["bits"], [0, 0, 1, 0, 0])
        self.assertIn("111", [c["state_bits"] for c in st["cues"]])


class OrderOfApplicationTests(TempAnswers):
    def test_rhythm_answer_reaches_the_melody_hole_rule(self):
        ctx = make_ctx(melody_bars=[ON, OFF, ON, ON, ON])  # quadrature 2 is a hole inside melody
        st = vq.effective_state(ctx)
        # R steady -> hole filled -> one run; its own "cue del inicio" (2026-10-05) still emits, just the one
        self.assertEqual([c["state_bits"] for c in st["cues"]], ["101"])
        vq.save_answer(ctx, 2, "no", kind="rhythm")  # the user says rhythm drops there
        st = vq.effective_state(ctx)
        self.assertEqual(st["rhythm"], [1, 0, 1, 1, 1])
        # R changes at the hole -> kept as a real break: M=0 and R=0 there; quadrature 1's own cue is still there too
        self.assertEqual([(c["quadrature"], c["state_bits"]) for c in st["cues"]], [(1, "101"), (2, "000"), (3, "101")])

    def test_melody_answer_is_applied_after_the_rule(self):
        ctx = make_ctx(melody_bars=[ON, ON, ON, ON, ON])
        vq.save_answer(ctx, 4, "no", kind="melody")
        st = vq.effective_state(ctx)
        self.assertEqual([(c["quadrature"], c["state_bits"]) for c in st["cues"]], [(1, "101"), (4, "001"), (5, "101")])
        self.assertTrue(all(c["state_scheme"] == "MVR" for c in st["cues"]))

    def test_rhythm_answer_on_a_harmony_track(self):
        ctx = make_ctx(rhythm=[1, 1, 1, 1, 1])
        vq.save_answer(ctx, 5, "no", kind="rhythm")
        st = vq.effective_state(ctx)
        self.assertEqual([(c["quadrature"], c["state_bits"]) for c in st["cues"]], [(1, "101"), (5, "100")])
        self.assertTrue(all("state_scheme" not in c for c in st["cues"]))

    def test_plan_marks_the_kinds_that_changed_it(self):
        ctx = make_ctx(melody_bars=[ON] * 5)
        base = {"content_id": "999", "source": "old", "cues": vq.base_cues(ctx)}
        self.assertIs(vq.apply_to_plan(base, ctx), base)  # nothing answered: the same plan object
        vq.save_answer(ctx, 3, "no", kind="melody")
        plan = vq.apply_to_plan(base, ctx)
        self.assertTrue(plan["vocal_changed"])
        self.assertEqual(plan["answer_kinds"], ["melody"])


class DoubtSelectionTests(TempAnswers):
    def test_rhythm_edges_follow_the_documented_margin(self):
        act = [4.0] * 8 + [3.4, 2.94]  # T = 3.3125; 2.94 flips only because its distance (0.3725) passes 0.35 by 0.0225
        edges = rhythm_edges(act)
        self.assertEqual([i for i, e in enumerate(edges) if e], [9])
        self.assertEqual(rhythm_edges([4.0] * 8 + [2.5]), [False] * 9)  # a big jump is not "al borde"

    def test_melody_questions_only_where_there_is_doubt(self):
        ctx = make_ctx(n=7, melody_bars=[OFF, OFF, ON, OFF, OFF, ON, ON])  # island at q3; q6-q7 solid melody
        qs = vq.build_bit_questions(ctx, "melody")
        self.assertEqual([q["quadrature"] for q in qs], [3])
        self.assertEqual(qs[0]["kind"], "melody")
        self.assertEqual(qs[0]["profile"]["scores"], [0.5] * 8)
        self.assertEqual(qs[0]["profile"]["threshold"], 0.10)
        self.assertEqual(set(qs[0]["impact"]), {"si", "no"})
        self.assertEqual(vq.build_bit_questions(make_ctx(), "melody"), [])  # no melody evidence -> no questions

    def test_rhythm_questions_only_at_edges(self):
        act = [4.0] * 8 + [3.4, 2.94]
        ctx = make_ctx(n=10, activity=act, rhythm=[1] * 9 + [0])
        qs = vq.build_bit_questions(ctx, "rhythm")
        self.assertEqual([q["quadrature"] for q in qs], [10])
        self.assertEqual(qs[0]["autoBit"], 0)
        self.assertEqual(vq.build_bit_questions(make_ctx(), "rhythm"), [])

    def test_an_answered_quadrature_stays_listed(self):
        ctx = make_ctx()
        vq.save_answer(ctx, 2, "no", kind="rhythm")
        qs = vq.build_bit_questions(ctx, "rhythm")
        self.assertEqual([(q["quadrature"], q["answer"]) for q in qs], [(2, "no")])


class ChangedFlagTests(unittest.TestCase):
    def test_voice_only_change_keeps_the_old_flag_and_text(self):
        flags = {f["code"]: f for f in rf.compute_flags({"cues": [{"start_seconds": 1.0, "state_bits": "101"}], "vocal_changed": True, "vocal_base_cues": []}, None)}
        self.assertEqual(flags["VOCAL_ANSWER_CHANGED"]["reason_es"], "Cambió por tu respuesta de voz: mirá la vista previa (antes y después) y aprobalo de nuevo.")
        self.assertNotIn("QUESTION_ANSWER_CHANGED", flags)

    def test_melody_or_rhythm_change_gets_its_own_flag(self):
        plan = {"cues": [{"start_seconds": 1.0, "state_bits": "101"}], "vocal_changed": True, "vocal_base_cues": [], "answer_kinds": ["melody", "rhythm"]}
        flags = {f["code"]: f for f in rf.compute_flags(plan, None)}
        self.assertIn("melodía y ritmo", flags["QUESTION_ANSWER_CHANGED"]["reason_es"])
        self.assertNotIn("VOCAL_ANSWER_CHANGED", flags)


if __name__ == "__main__":
    unittest.main()
