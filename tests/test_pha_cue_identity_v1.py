"""pha_cue_identity_v1: the ONE rule for "is this cue PHA's?" - identical to the two criteria it replaced, and no
production file may re-declare the pattern (the whole point of the unification)."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
import pha_cue_identity_v1 as pci  # noqa: E402

OLD_STRICT = re.compile(r"^PHA [0-6][01][01]$")  # rekordbox_sync.PHA_RE as it was

SAMPLES = [None, "", "PHA 100", "PHA 600", "PHA 000", "PHA 111", "PHA 700", "PHA 120", "PHA 10", "PHA 1000", "PHA a", "PHA ",
           "pha 100", " PHA 100", "PHA 100 ", "PHA 100\n", "Drop", "my own cue", "PHA\t100", "PHA  100", "XPHA 100"]


class SameAsBefore(unittest.TestCase):
    def test_strict_equals_the_old_writer_pattern(self):
        for c in SAMPLES:
            self.assertEqual(pci.es_cue_de_pha(c), bool(c and OLD_STRICT.fullmatch(c)), repr(c))

    def test_a_hand_edited_comment_is_not_pha(self):
        # Opus 2026-12-10: one STRICT rule for reader, writer and migration. "PHA algo" is a manual edit, never PHA's.
        for c in ("PHA algo", "PHA a", "PHA ", "PHA 1000", "PHA LIVE VALIDATION BLUE", "PHA 100 x"):
            self.assertFalse(pci.es_cue_de_pha(c), c)

    def test_every_real_and_historical_production_format_is_strict(self):
        # checked 2026-12-10 over 108 master.db copies/backups, write snapshots and the old-library history
        for c in ("PHA 000", "PHA 001", "PHA 010", "PHA 100", "PHA 101", "PHA 110", "PHA 111",
                  "PHA 200", "PHA 300", "PHA 400", "PHA 500", "PHA 600"):
            self.assertTrue(pci.es_cue_de_pha(c), c)

    def test_the_names_other_modules_import_still_exist(self):
        import rekordbox_sync as rs
        self.assertIs(rs.PHA_RE, pci.PHA_RE)


class NoParallelCopies(unittest.TestCase):
    def test_no_production_file_redeclares_the_pattern(self):
        offenders = []
        for sub in ("scripts/product", "scripts/rekordbox_writers", "src"):
            for p in (ROOT / sub).glob("*.py"):
                if p.name == "pha_cue_identity_v1.py":
                    continue
                text = p.read_text(encoding="utf-8", errors="replace")
                if re.search(r"re\.compile\(r?[\"']\^PHA", text) or ".fullmatch(" in text and "PHA_RE" in text and "pci." not in text and p.name != "rekordbox_sync.py":
                    offenders.append(p.name)
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
