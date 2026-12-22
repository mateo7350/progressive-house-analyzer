"""A Spanish sentence a person reads is never a literal in the Python code: it lives in scripts/product/texts_v1.py
(2026-12-21). Same rule as the screens' (frontend/devserver/__tests__/looseTexts.test.ts); the detector is
scripts/dev/pytexts_v1.py. The words of the plan-fingerprint files live in plan_texts_v1.py, itself part of the fingerprint."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import pytexts_v1 as pt  # noqa: E402


class LooseTextsPyTests(unittest.TestCase):
    def test_no_spanish_sentence_is_a_literal_outside_the_catalog(self):
        files = pt.files()
        self.assertGreater(len(files), 40, "the scan reads the Python sources")
        loose = [f"{p.relative_to(ROOT).as_posix()}:{h['line']}  {h['text'][:100]!r}" for p in files for h in pt.scan(p)]
        self.assertEqual(loose, [], "move them with: python scripts/dev/pytexts_v1.py --apply")

    def test_the_files_of_the_plan_fingerprint_are_scanned_and_keep_their_words_in_the_fingerprinted_catalog(self):
        import track_fingerprint_v1 as tf
        scanned = {p.relative_to(ROOT).as_posix() for p in pt.files()}
        for rel in pt.pending_files():
            if rel.endswith("plan_texts_v1.py") or pt.SKIP_FILES.search(rel) or not rel.startswith(pt.SCAN_DIRS):
                continue  # the catalog itself, or a file with no words for a person by construction (pytexts SKIP_FILES / outside its scan)
            self.assertIn(rel, scanned)
            self.assertEqual(pt.catalog_of(ROOT / rel)[0].name, "plan_texts_v1.py")
        self.assertIn("scripts/product/plan_texts_v1.py", tf.HARM_CODE_FILES)  # a word inside a stored plan is part of what computed it

    def test_the_catalog_has_no_empty_message(self):
        import texts_v1
        for group, entries in vars(texts_v1.TXT).items():
            for key, value in vars(entries).items():
                if isinstance(value, str):
                    self.assertTrue(value.strip(), f"{group}.{key}")


if __name__ == "__main__":
    unittest.main()
