"""The memory cue comment: the harmonic arc in the notation set in Rekordbox; "PHA <state>" while that is unknown."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import harmonic_comment_v1 as hcm  # noqa: E402


def row(start, bits, voice_arc=None):
    return {"start_seconds": start, "state_bits": bits, **({"voice_arc": voice_arc} if voice_arc else {})}


def comment(bits, notation, rows=None, next_start=None):
    return hcm.comment_for({"start_seconds": 0.0, "state_bits": bits}, next_start, rows, notation)


class CommentTests(unittest.TestCase):
    def test_an_arc_in_both_notations(self):
        self.assertEqual((comment("200", hcm.CAMELOT), comment("200", hcm.NAMES)), ("9–10", "G/D · Em/Bm"))
        self.assertEqual([comment(f"{d}00", hcm.CAMELOT) for d in "123456"], ["7–8", "9–10", "11–12", "1–2", "3–4", "5–6"])

    def test_neutral_says_nothing(self):
        self.assertEqual(comment("000", hcm.CAMELOT), "")

    def test_voice_adds_the_arc_only_when_its_whole_stretch_agrees(self):
        agree = [row(0, "010", "2"), row(16, "010", "2"), row(32, "100")]
        self.assertEqual(comment("010", hcm.CAMELOT, agree, 32.0), "Voz · 9–10")
        for stretch in ([row(0, "010", "2"), row(16, "010", "3")], [row(0, "010", "2"), row(16, "010")], [row(0, "010")], None):
            self.assertEqual(comment("010", hcm.CAMELOT, stretch), "Voz")

    def test_unknown_notation_keeps_the_old_mark(self):
        self.assertEqual(comment("200", None), "PHA 200")

    def test_a_test_run_never_reads_this_machines_setting(self):
        with mock.patch.dict(os.environ, {hcm.NOTATION_ENV: ""}):
            self.assertIsNone(hcm.current_notation())
        with mock.patch.dict(os.environ, {hcm.NOTATION_ENV: hcm.NAMES}):
            self.assertEqual(hcm.current_notation(), hcm.NAMES)

    def test_mates_confirmed_setting_gives_key_names(self):
        self.assertEqual(hcm.NOTATION_BY_SETTING, {"1": hcm.NAMES})

    def test_reads_the_rekordbox_setting(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Path(tmp) / "rekordbox3.settings"
            settings.write_text('<PROPERTIES><VALUE name="KeyStringSetting" val="1"/></PROPERTIES>', encoding="utf-8")
            self.assertEqual(hcm.rekordbox_setting(settings), "1")
            self.assertIsNone(hcm.rekordbox_setting(Path(tmp) / "missing"))


if __name__ == "__main__":
    unittest.main()
