"""Preguntas (2026-10-02): the vocal si/no/no_se mechanism extended to the Melody and Rhythm bits.

Synthetic contexts, temporary answer folders for the three kinds; no model run, no Rekordbox, no DB."""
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


class DoubtSelectionTests(TempAnswers):
    def test_rhythm_edges_follow_the_documented_margin(self):
        act = [4.0] * 8 + [3.4, 2.94]  # T = 3.3125; 2.94 flips only because its distance (0.3725) passes 0.35 by 0.0225
        edges = rhythm_edges(act)
        self.assertEqual([i for i, e in enumerate(edges) if e], [9])
        self.assertEqual(rhythm_edges([4.0] * 8 + [2.5]), [False] * 9)  # a big jump is not "al borde"

class ChangedFlagTests(unittest.TestCase):
    def test_voice_only_change_keeps_the_old_flag_and_text(self):
        flags = {f["code"]: f for f in rf.compute_flags({"cues": [{"start_seconds": 1.0, "state_bits": "101"}], "vocal_changed": True, "vocal_base_cues": []}, None)}
        self.assertEqual(flags["VOCAL_ANSWER_CHANGED"]["reason_es"], "Cambió por tu respuesta de voz: mirá la vista previa (antes y después) antes de escribir.")
        self.assertNotIn("QUESTION_ANSWER_CHANGED", flags)

    def test_melody_or_rhythm_change_gets_its_own_flag(self):
        plan = {"cues": [{"start_seconds": 1.0, "state_bits": "101"}], "vocal_changed": True, "vocal_base_cues": [], "answer_kinds": ["melody", "rhythm"]}
        flags = {f["code"]: f for f in rf.compute_flags(plan, None)}
        self.assertIn("melodía y ritmo", flags["QUESTION_ANSWER_CHANGED"]["reason_es"])
        self.assertNotIn("VOCAL_ANSWER_CHANGED", flags)


if __name__ == "__main__":
    unittest.main()
