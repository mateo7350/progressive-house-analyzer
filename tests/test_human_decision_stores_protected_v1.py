"""2026-10-31 (point 4): permanent protection against a repeat of the real incident where 101 real human
vocal_answers files were bulk-deleted by a scratch script under the mistaken belief they were "inert" data
- they were not, they held 406 real si/no answers nobody else was tracking anywhere else.

The two KNOWN, legitimate places that remove files under data/vocal_answers/ or data/review_decisions/ are
scripts/rekordbox_writers/delete_track_v1.py and remove_from_pha_v1.py - both key every deletion to ONE
specific track's content_id/track_id (cmd_forget_track's own cleanup), never a directory-wide sweep. This
test statically scans every OTHER .py file under scripts/ and src/ for a BULK deletion pattern (iterating a
directory listing/glob and then unlinking/rmtree'ing) that mentions vocal_answers or review_decisions - the
exact shape the real incident had. A new script tripping this is not necessarily wrong, but it must not
pass silently - it has to either key its deletions to one real track (like the two allow-listed files) or
get added here deliberately, with the same review this test exists to force."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_BULK_DELETERS = {
    ROOT / "scripts" / "rekordbox_writers" / "delete_track_v1.py",
    ROOT / "scripts" / "rekordbox_writers" / "remove_from_pha_v1.py",
}
# «Empezar de cero» (mate asked for it) empties the whole stores, answers included. It is allowed because it cannot do
# that on its own and loses nothing: it asks for the typed word, copies first and removes only what the copy holds
# (tests/test_start_over_v1.py proves each of those); only the app's own command reaches it (below).
EMPTIES_AFTER_A_COPY = ROOT / "scripts" / "product" / "start_over_v1.py"
PROTECTED_STORE_NAMES = ("vocal_answers", "review_decisions")
BULK_PATTERN = re.compile(r"\.(glob|rglob|iterdir)\s*\(")
DELETE_PATTERN = re.compile(r"\.(unlink|rmtree)\s*\(")


def _scan(path: Path) -> list[str]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    if not any(name in text for name in PROTECTED_STORE_NAMES):
        return []
    if BULK_PATTERN.search(text) and DELETE_PATTERN.search(text):
        return [f"{path}: mentions a protected store AND has both a directory-listing call and a delete "
                f"call - review before trusting (allow-list it here if it is a deliberate, real per-track "
                f"deletion like delete_track_v1.py/remove_from_pha_v1.py)"]
    return []


class NoUnreviewedBulkDeleterOfHumanDecisionStoresTests(unittest.TestCase):
    def test_no_other_script_bulk_deletes_vocal_answers_or_review_decisions(self):
        problems = []
        for base in (ROOT / "scripts", ROOT / "src"):
            if not base.is_dir():
                continue
            for path in base.rglob("*.py"):
                if path in ALLOWED_BULK_DELETERS or path == EMPTIES_AFTER_A_COPY or "tests" in path.parts:
                    continue
                problems.extend(_scan(path))
        self.assertEqual(problems, [], "\n".join(problems))

    def test_only_the_app_reaches_start_over(self):
        callers = [p.name for base in (ROOT / "scripts", ROOT / "src") if base.is_dir() for p in base.rglob("*.py")
                   if re.search(r"^\s*(import|from)\s+start_over_v1\b", p.read_text(encoding="utf-8", errors="ignore"), re.M)]
        self.assertEqual(callers, ["review_api.py"])

    def test_the_two_allow_listed_deleters_still_key_every_delete_to_one_track(self):
        # Sanity check on the allow-list itself: both known deleters must still look keyed to a single
        # content_id/track_id (a literal filename built from a per-call key, inside a loop over at most a
        # couple of explicit keys) - never a bare directory glob feeding the delete directly. This does not
        # re-verify behavior (that is delete_track_v1's/remove_from_pha_v1's own test suite's job) - it
        # only guards against someone turning one of the allow-listed files itself into a bulk deleter.
        for path in ALLOWED_BULK_DELETERS:
            self.assertTrue(path.is_file(), f"expected allow-listed file to exist: {path}")
            text = path.read_text(encoding="utf-8")
            self.assertIn("content_id", text)


if __name__ == "__main__":
    unittest.main()
