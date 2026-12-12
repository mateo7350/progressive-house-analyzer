import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "product"))
from text_names_v1 import display_name, fix_mojibake  # noqa: E402


class NameTests(unittest.TestCase):
    def test_garbled_accents_are_repaired_and_good_text_is_left_alone(self):
        self.assertEqual(fix_mojibake("Adri\u00c3\u00a0 Falc\u00c3\u00b3"), "Adri\u00e0 Falc\u00f3")
        self.assertEqual(fix_mojibake("\u00c3\u0153SHM\u00c3\u0153EL"), "\u00dcSHM\u00dcEL")  # the cp1252 flavour
        for good in ("Adrià Falcó", "Âme", "São Paulo", "Sébastien Léger", ""):
            self.assertEqual(fix_mojibake(good), good)

    def test_rekordbox_names_win_and_pha_is_the_fallback(self):
        self.assertEqual(display_name("2AA.-X — y", "Depeche Mode", "Enjoy"), "Depeche Mode — Enjoy")
        self.assertEqual(display_name("Old — Name", None, "Enjoy"), "Old — Name")
        self.assertEqual(display_name("file_stem", "", "Real Title"), "Real Title")
        self.assertEqual(display_name("file_stem", "", ""), "file_stem")


if __name__ == "__main__":
    unittest.main()
