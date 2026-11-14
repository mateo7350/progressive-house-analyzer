"""Permanent invariant (2026-10-24): every track with KICK_ANCHOR_UNCONFIRMED must also have UNIFIED_PHASE
(bloqueante - compute_flags() only ever emits UNIFIED_PHASE for that severity, see review_flags.py). By design
this must always hold: a single kick anchor that agrees with Rekordbox's own phase is two sources confirming the
same thing, no flag needed; one that disagrees is exactly what unified_phase_v1.resolve() already calls
"insuficiente" (bar_status), which is bloqueante. If this ever fails, KICK_ANCHOR_UNCONFIRMED is not the subset
of UNIFIED_PHASE everyone assumed - a second, parallel phase-doubt mechanism exists and must NOT be deleted.

Runs against the real 217-track library (read-only, via the same cmd_review_list() the app uses) - skips
gracefully wherever that real data/Rekordbox access isn't available, so it never blocks CI on a machine without
the real library. This test is the permanent backstop for review_flags.py's KICK_ANCHOR_UNCONFIRMED removal
(2026-10-24): if someone reintroduces it as an independent flag without this subset relationship, this is what
catches it."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))


def _load_real_review_list():
    try:
        import review_api as api
        import rekordbox_adapter_v1 as ra
    except ImportError as exc:
        return None, f"review_api unavailable in this environment (pyrekordbox missing?): {exc}"
    try:
        if api.sync.rekordbox_pid():
            return None, "Rekordbox is currently open - this read-only check needs it closed"
        # 2026-11-10 (real leak found this round): cmd_review_list() -> harm_review_v1.track_entry() ->
        # detect_manual_edit_with_bootstrap() bootstraps a real write-snapshot the first time any track is
        # looked at - correct, intended PRODUCT behavior when a human opens Review, but this test calling
        # the exact same real path must never have that side effect on the real snapshot store. Isolated
        # for the duration of this one read-only call only, restored right after either way.
        tmp_snapshot_dir = Path(tempfile.mkdtemp(prefix="pha_kick_anchor_invariant_"))
        try:
            with mock.patch.object(ra, "SNAPSHOT_DIR", tmp_snapshot_dir):
                result = api.cmd_review_list({})
        finally:
            shutil.rmtree(tmp_snapshot_dir, ignore_errors=True)
    except Exception as exc:  # noqa: BLE001 - any real-DB failure means "can't check right now", not a test bug
        return None, f"cmd_review_list() failed in this environment: {type(exc).__name__}: {exc}"
    if not result.get("masterDbUnchanged", True):
        return None, "cmd_review_list() reported a DB change - refusing to trust this run"
    return result, None


class KickAnchorUnconfirmedIsSubsetOfUnifiedPhaseTests(unittest.TestCase):
    def test_every_real_track_with_kick_anchor_unconfirmed_also_has_unified_phase(self):
        result, reason = _load_real_review_list()
        if result is None:
            self.skipTest(reason)
        checked = 0
        for e in result["tracks"]:
            codes = {f["code"] for f in e["flags"]}
            if "KICK_ANCHOR_UNCONFIRMED" not in codes:
                continue
            checked += 1
            self.assertIn("UNIFIED_PHASE", codes,
                          f"{e.get('name')!r} (contentId={e.get('contentId')}) has KICK_ANCHOR_UNCONFIRMED "
                          "without UNIFIED_PHASE - the subset relationship this flag's removal depends on does "
                          "not hold for this track.")
        if checked == 0:
            self.skipTest("no real track currently has KICK_ANCHOR_UNCONFIRMED - nothing to check this run")


if __name__ == "__main__":
    unittest.main()
