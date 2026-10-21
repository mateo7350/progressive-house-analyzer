"""Review flags, persistent decisions, decision-aware snap and write policy (synthetic PQTZ grids, no Rekordbox)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

from unittest.mock import patch

import audio_probe  # noqa: E402
import bar_positions as bp  # noqa: E402
import delete_track_v1 as dt  # noqa: E402
import forgotten_tracks as ft  # noqa: E402
import review_api as api  # noqa: E402
import review_decisions as rd  # noqa: E402
import rekordbox_sync as sync  # noqa: E402
from review_flags import compute_flags, summarize  # noqa: E402

# 120 BPM, a beat every 500 ms, bar position cycles 1..4, first beat at 1000 ms.
GRID = [{"beat_index": i, "beat_in_bar": i % 4 + 1, "tempo_x100": 12000, "time_ms": 1000 + 500 * i} for i in range(200)]


def plan(times_ms, bits="000", content_id="1", track_id=None):
    return {"content_id": content_id, "track_id": track_id, "path": "x.wav", "track": "T",
            "cues": [{"start_seconds": t / 1000, "state_bits": bits, "color_label": "X"} for t in times_ms]}


def codes(flags):
    return sorted(f["code"] for f in flags)


BAR_STARTS = [3000 + 12, 5000 + 12, 9000 + 12, 11000 + 12]  # beat_in_bar == 1, +12 ms late


class FlagTests(unittest.TestCase):
    def test_clean_track_has_no_flags_and_is_auto_eligible(self):
        f = compute_flags(plan(BAR_STARTS), GRID)
        self.assertEqual(f, [])
        self.assertTrue(summarize(f)["auto_eligible"])

    def test_constant_phase_no_longer_flags_without_a_precomputed_unified_phase_decision(self):
        # FRENTE 2 (2026-10-21): PHASE_DISAGREEMENT/PHRASE_NO_ANCHOR are gone from compute_flags() - that doubt is
        # now UNIFIED_PHASE, which only fires from a precomputed plan["unified_phase"] (real kick/inicio anchors,
        # computed offline - see scripts/product/unified_phase_v1.py). A synthetic plan with none reports nothing.
        f = compute_flags(plan([2500 + 15, 4500 + 15, 6500 + 15]), GRID)  # 4th pulse -> next bar (+1)
        self.assertEqual(codes(f), [])

    def test_plus_minus_two_is_ambiguous(self):
        f = compute_flags(plan([2000 + 20, 4000 + 20, 6000 + 20]), GRID)  # 3rd pulse
        self.assertEqual(codes(f), ["SHIFT_AMBIGUOUS"])  # SHIFT_AMBIGUOUS is untouched by FRENTE 2

    def test_mixed_phase_is_ambiguous(self):
        self.assertIn("SHIFT_AMBIGUOUS", codes(compute_flags(plan([1500 + 10, 2500 + 10, 5000]), GRID)))

    def test_empty_intro_no_longer_flags_without_a_precomputed_unified_phase_decision(self):
        # EMPTY_INTRO is gone from compute_flags() (FRENTE 2, 2026-10-21) - folded into UNIFIED_PHASE, which needs
        # a precomputed plan["unified_phase"] to ever fire (see test_constant_phase_... above).
        self.assertEqual(compute_flags(plan(BAR_STARTS), GRID, first_audible_ms=1000 + 2 * 500), [])
        self.assertEqual(compute_flags(plan(BAR_STARTS), GRID, first_audible_ms=1000 + 100), [])
        self.assertEqual(compute_flags(plan(BAR_STARTS), GRID, first_audible_ms=None), [])

    def test_large_offset(self):
        self.assertEqual(codes(compute_flags(plan([3000 + 70, 5000 + 70, 9000 + 70]), GRID)), ["LARGE_OFFSET"])

    def test_cue_count_flags(self):
        # FEW_CUES removed entirely (2026-10-21): a track with 1-2 cues shows no flag at all any more - only
        # OVER_LIMIT (too many) still reports on cue count.
        self.assertEqual(codes(compute_flags(plan([3010]), GRID)), [])
        self.assertEqual(codes(compute_flags(plan([3010, 5010]), GRID)), [])
        f = compute_flags(plan([]), GRID)
        self.assertEqual(codes(f), ["NO_CUES"])
        self.assertEqual(f[0]["severity"], "blocker")
        over = compute_flags(plan([3000 + 2000 * k + 10 for k in range(11)]), GRID)
        self.assertEqual(codes(over), ["OVER_LIMIT"])

    def test_blockers_are_not_doubts(self):
        f = compute_flags(plan(BAR_STARTS), None, in_rekordbox=True)
        self.assertEqual(codes(f), ["NO_GRID"])
        self.assertEqual(f[0]["severity"], "blocker")
        f = compute_flags(plan(BAR_STARTS), None, in_rekordbox=False)
        self.assertEqual(codes(f), ["NOT_IN_REKORDBOX"])
        self.assertEqual(summarize(f)["blockers"], ["NOT_IN_REKORDBOX"])
        self.assertIn("Importá el track en Rekordbox", f[0]["reason_es"])

    def test_snap_failure_is_blocker(self):
        f = compute_flags(plan([3000, 3004]), GRID)  # two cues on one beat
        self.assertIn("SNAP_FAILED", codes(f))

    def test_vocal_questions_pending_is_a_review_doubt_not_a_blocker(self):
        f = compute_flags({**plan(BAR_STARTS), "vocal_pending": True}, GRID)
        self.assertIn("VOCAL_QUESTIONS_PENDING", codes(f))
        self.assertFalse(summarize(f)["auto_eligible"])
        vp = next(x for x in f if x["code"] == "VOCAL_QUESTIONS_PENDING")
        self.assertEqual(vp["severity"], "review")
        self.assertEqual(compute_flags(plan(BAR_STARTS), GRID), [])  # no vocal_pending key at all -> unaffected

    def test_audio_probe_detects_empty_intro(self):
        sr = 1000
        x = np.zeros(sr * 10, dtype=np.float32)
        x[1000:] = 0.5 * np.sin(np.arange(len(x) - 1000) * 0.3)  # music starts at 1.0 s
        self.assertAlmostEqual(audio_probe.first_audible_ms_from_samples(x, sr), 1000, delta=20)


class VocalPendingLazyTests(unittest.TestCase):
    """vocal_pending (VOCAL_QUESTIONS_PENDING's input) used to be computed eagerly for EVERY plan inside
    all_plans() on every call - measured at ~3.5s of a ~4s all_plans() call for a ~120-track library, paid by
    every single-track command (delete-preview, forget-track, decision save/restore, vocal-mark-beat, a single
    preview) even though only review-list and approve_clean actually need it for more than one plan at a time.
    These test that the lazy replacement (plan_vocal_pending/with_vocal_pending) is wired correctly, using a fake
    _has_pending_vocal_questions so no real vocal-analysis data is needed."""

    def test_all_plans_no_longer_attaches_vocal_pending_itself(self):
        p = {**plan([3012], content_id="1"), "source": "old"}
        with patch.object(api, "_base_plans", return_value=[p]), \
             patch.object(api, "_vocal_contexts", return_value=({"1": {"source": "old", "content_id": "1"}}, {})), \
             patch.object(api.vq, "load_policy", return_value={"old_library_auto_rule": "v1"}), \
             patch.object(api, "_has_pending_vocal_questions") as mocked:
            api._reset_plans_cache()
            try:
                out = api.all_plans()
            finally:
                api._reset_plans_cache()
        mocked.assert_not_called()  # the actual regression: all_plans() itself must never call this
        self.assertNotIn("vocal_pending", out[0])

    def test_plan_vocal_pending_attaches_the_flag_input_only_when_pending(self):
        p = {**plan([3012], content_id="1"), "source": "old"}
        old = {"1": {"source": "old", "content_id": "1"}}
        with patch.object(api, "_has_pending_vocal_questions", return_value=True):
            self.assertTrue(api.plan_vocal_pending(p, old, {}, {})["vocal_pending"])
        with patch.object(api, "_has_pending_vocal_questions", return_value=False):
            self.assertNotIn("vocal_pending", api.plan_vocal_pending(p, old, {}, {}))

    def test_plan_vocal_pending_is_a_no_op_when_the_plan_has_no_vocal_context(self):
        p = plan([3012], content_id="99")  # not present in either dict - no ctx to check
        with patch.object(api, "_has_pending_vocal_questions") as mocked:
            out = api.plan_vocal_pending(p, {}, {}, {})
        mocked.assert_not_called()
        self.assertIs(out, p)

    def test_with_vocal_pending_is_the_single_plan_convenience_form(self):
        p = {**plan([3012], content_id="1"), "source": "old"}
        with patch.object(api, "_vocal_contexts", return_value=({"1": {"source": "old", "content_id": "1"}}, {})), \
             patch.object(api.vq, "load_policy", return_value={}), \
             patch.object(api, "_has_pending_vocal_questions", return_value=True):
            self.assertTrue(api.with_vocal_pending(p)["vocal_pending"])


class ForgottenTracksTests(unittest.TestCase):
    """"Olvidar" a ghost track (deleted by hand in Rekordbox, still shown in "Para revisar") - see
    forgotten_tracks.py. Never touches summary.json/rekordbox_write_plan.json/new_library_analysis; archives the
    PHA-local snapshot and all_plans() filters the key out from there on."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "_forgotten.json"
        self.addCleanup(self.tmp.cleanup)

    def test_forget_then_load_roundtrip_archives_plan_decision_and_vocal_answers(self):
        p = plan([3012], content_id="42")
        dec = {"status": "approved"}
        vdoc = {"content_id": "42", "answers": [{"quadrature": 1, "respuesta": "si"}]}
        entry = ft.forget_track("42", p, dec, vdoc, self.path)
        self.assertEqual(entry["key"], "42")
        self.assertIn("forgotten_at", entry)
        loaded = ft.load_forgotten(self.path)
        self.assertEqual(set(loaded.keys()), {"42"})
        self.assertEqual(loaded["42"]["plan"]["track"], "T")
        self.assertEqual(loaded["42"]["decision"], dec)
        self.assertEqual(loaded["42"]["vocal_answers"], vdoc)

    def test_forgotten_keys_accumulates_across_calls_without_losing_earlier_entries(self):
        ft.forget_track("1", plan([3012], content_id="1"), None, None, self.path)
        ft.forget_track("2", plan([3012], content_id="2"), None, None, self.path)
        self.assertEqual(ft.forgotten_keys(self.path), {"1", "2"})

    def test_forget_track_rejects_an_unsafe_key(self):
        with self.assertRaises(ValueError):
            ft.forget_track("../evil", plan([3012]), None, None, self.path)

    def test_load_forgotten_and_forgotten_keys_are_empty_before_anything_is_forgotten(self):
        self.assertEqual(ft.load_forgotten(self.path), {})
        self.assertEqual(ft.forgotten_keys(self.path), set())

    def test_all_plans_filters_out_a_forgotten_key(self):
        # forgotten_keys()'s default path is bound at function-definition time (like rd.DECISIONS_DIR elsewhere in
        # this codebase), so patch the FUNCTION itself, not the path attribute.
        p1, p2 = plan([3012], content_id="1"), plan([3012], content_id="2")
        ft.forget_track("1", p1, None, None, self.path)
        with patch.object(api, "_base_plans", return_value=[p1, p2]), \
             patch.object(api.ft, "forgotten_keys", return_value=ft.forgotten_keys(self.path)), \
             patch.object(api.vq, "load_policy", return_value={"old_library_auto_rule": "v1"}), \
             patch.object(api, "_vocal_contexts", return_value=({}, {})):
            api._reset_plans_cache()
            try:
                out = api.all_plans()
            finally:
                api._reset_plans_cache()
        self.assertEqual([p.get("content_id") for p in out], ["2"])


class BatchDeleteForgetTests(unittest.TestCase):
    """cmd_delete_preview_batch/cmd_delete_batch/cmd_forget_batch (point 2: multi-select) - orchestration only
    (looping, confirm/Rekordbox gating, per-row ok:true/false reporting that never hides a sibling row's real
    result). The underlying per-track safety (backup, verified transaction, rollback) is delete_track_v1's own
    job and is already covered end-to-end, with a real DB, by test_delete_track_v1.py."""

    def setUp(self):
        self.rekordbox_open = False
        self._orig_open_db, self._orig_close = api._open_db, api._close
        api._open_db = lambda: (None, None, (lambda: 12345 if self.rekordbox_open else 0))
        api._close = lambda db: None
        self.addCleanup(setattr, api, "_open_db", self._orig_open_db)
        self.addCleanup(setattr, api, "_close", self._orig_close)

    def test_batch_keys_rejects_an_empty_or_missing_list(self):
        for fn in (api.cmd_delete_preview_batch, api.cmd_delete_batch, api.cmd_forget_batch):
            with self.assertRaises(api.ApiError) as cm:
                fn({"keys": []})
            self.assertEqual(cm.exception.code, "NOTHING_SELECTED")

    def test_delete_preview_batch_reports_one_row_per_key_never_raises_for_a_bad_one(self):
        def fake_resolve(db, tables, key):
            if key == "bad":
                raise api.ApiError("UNKNOWN_TRACK", "no existe")
            return {"track": f"T{key}"}, f"cid-{key}"
        with patch.object(api, "_resolve_content_id", side_effect=fake_resolve), \
             patch.object(api.dt, "preview_delete", side_effect=lambda cid: {"ok": True, "contentId": cid, "title": f"Title {cid}"}):
            result = api.cmd_delete_preview_batch({"keys": ["1", "bad", "2"]})
        rows = {r["key"]: r for r in result["tracks"]}
        self.assertTrue(rows["1"]["ok"])
        self.assertEqual(rows["1"]["title"], "Title cid-1")
        self.assertFalse(rows["bad"]["ok"])
        self.assertEqual(rows["bad"]["error"], "UNKNOWN_TRACK")
        self.assertTrue(rows["2"]["ok"])

    def test_delete_batch_requires_confirm_true(self):
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_delete_batch({"keys": ["1"]})
        self.assertEqual(cm.exception.code, "CONFIRM_REQUIRED")

    def test_delete_batch_requires_rekordbox_closed(self):
        self.rekordbox_open = True
        with self.assertRaises(api.ApiError) as cm:
            api.cmd_delete_batch({"keys": ["1"], "confirm": True})
        self.assertEqual(cm.exception.code, "REKORDBOX_OPEN")

    def test_delete_batch_one_blocked_track_never_hides_the_others_successes(self):
        def fake_resolve(db, tables, key):
            return {"track_id": key}, f"cid-{key}"

        def fake_delete_track(content_id, confirm, track_id):
            if content_id == "cid-2":
                raise dt.DeleteBlocked("bloqueado", "BLOCKED")
            return {"ok": True, "db": {}, "audio": {}, "sidecars": {}}

        # _load_forget_state/_forget_after_delete (real delete now also archives the plan, see
        # _forget_after_delete's own docstring) touch forgotten_tracks.py's REAL default path when not patched -
        # every test here must stub them, the same way _resolve_content_id/dt.delete_track are stubbed, so running
        # this suite never writes fake keys into the real data/review_decisions/_forgotten.json.
        with patch.object(api, "_resolve_content_id", side_effect=fake_resolve), \
             patch.object(api.dt, "delete_track", side_effect=fake_delete_track), \
             patch.object(api, "_load_forget_state", return_value=(None, None)), \
             patch.object(api, "_forget_after_delete"):
            result = api.cmd_delete_batch({"keys": ["1", "2", "3"], "confirm": True})
        rows = {r["key"]: r for r in result["tracks"]}
        self.assertTrue(rows["1"]["ok"])
        self.assertFalse(rows["2"]["ok"])
        self.assertEqual(rows["2"]["error"], "BLOCKED")
        self.assertTrue(rows["3"]["ok"])  # never stopped by #2's failure

    def test_delete_batch_archives_each_success_but_not_the_blocked_one(self):
        """A real delete must also forget the plan (else it lingers as a NOT_IN_REKORDBOX ghost needing a second
        manual "Olvidar" - the bug this whole mechanism fixes), but only for tracks that actually got deleted."""
        def fake_resolve(db, tables, key):
            return {"track_id": key}, f"cid-{key}"

        def fake_delete_track(content_id, confirm, track_id):
            if content_id == "cid-2":
                raise dt.DeleteBlocked("bloqueado", "BLOCKED")
            return {"ok": True, "db": {}, "audio": {}, "sidecars": {}}

        with patch.object(api, "_resolve_content_id", side_effect=fake_resolve), \
             patch.object(api.dt, "delete_track", side_effect=fake_delete_track), \
             patch.object(api, "_load_forget_state", return_value=("dec", "vdoc")) as mock_load, \
             patch.object(api, "_forget_after_delete") as mock_forget:
            api.cmd_delete_batch({"keys": ["1", "2", "3"], "confirm": True})
        forgotten_keys = [c.args[0] for c in mock_forget.call_args_list]
        self.assertEqual(sorted(forgotten_keys), ["1", "3"])  # #2 was blocked - never archived
        self.assertEqual(mock_load.call_count, 3)  # state is loaded for every key, before delete_track runs

    def test_delete_batch_survives_an_unexpected_per_track_exception(self):
        def fake_resolve(db, tables, key):
            return {"track_id": key}, f"cid-{key}"

        def fake_delete_track(content_id, confirm, track_id):
            if content_id == "cid-2":
                raise RuntimeError("ABORT_UNEXPECTED_CONTENT_COUNT_DELTA")
            return {"ok": True, "db": {}, "audio": {}, "sidecars": {}}

        with patch.object(api, "_resolve_content_id", side_effect=fake_resolve), \
             patch.object(api.dt, "delete_track", side_effect=fake_delete_track), \
             patch.object(api, "_load_forget_state", return_value=(None, None)), \
             patch.object(api, "_forget_after_delete"):
            result = api.cmd_delete_batch({"keys": ["1", "2", "3"], "confirm": True})
        rows = {r["key"]: r for r in result["tracks"]}
        self.assertTrue(rows["1"]["ok"])
        self.assertFalse(rows["2"]["ok"])
        self.assertEqual(rows["2"]["error"], "DELETE_FAILED")
        self.assertTrue(rows["3"]["ok"])

    def test_forget_batch_reports_one_row_per_key_including_still_in_rekordbox(self):
        def fake_cmd_forget_track(req):
            key = req["key"]
            if key == "still-there":
                raise api.ApiError("STILL_IN_REKORDBOX", "todavía está")
            return {"ok": True, "key": key, "forgottenAt": "t"}

        with patch.object(api, "cmd_forget_track", side_effect=fake_cmd_forget_track):
            result = api.cmd_forget_batch({"keys": ["1", "still-there", "2"]})
        rows = {r["key"]: r for r in result["tracks"]}
        self.assertTrue(rows["1"]["ok"])
        self.assertFalse(rows["still-there"]["ok"])
        self.assertEqual(rows["still-there"]["error"], "STILL_IN_REKORDBOX")
        self.assertTrue(rows["2"]["ok"])


class ForgetSiblingsByPathTests(unittest.TestCase):
    """_forget_siblings_by_path (review_api.py): the bug where deleting/forgetting the ONE plan a duplicate-path
    track happens to be shown as (_dedupe_by_path only keeps one) left its "losing" sibling - e.g. an old-library
    entry and a separately re-analyzed new-library entry for the exact same audio file - lingering as its own
    NOT_IN_REKORDBOX ghost, which looked exactly like "the track I just deleted came back"."""

    def test_forgets_every_other_raw_plan_sharing_the_same_path_never_the_one_already_forgotten(self):
        old_sibling = plan([1000], content_id="169843401")
        old_sibling["path"] = "C:/DJ_Ingestion/glass.mp3"
        unrelated = plan([1000], content_id="999999")
        unrelated["path"] = "C:/DJ_Ingestion/unrelated.mp3"
        with patch.object(api.sync, "plans_from_old_library_all", return_value=[old_sibling, unrelated]), \
             patch.object(api.sync, "plans_from_dev_projection", return_value=[]), \
             patch.object(api.sync, "NEW_LIBRARY") as mock_new_lib, \
             patch.object(api.ft, "forget_track") as mock_forget:
            mock_new_lib.is_dir.return_value = False
            api._forget_siblings_by_path("C:\\DJ_Ingestion\\glass.mp3", already_forgotten_key="pha_9056f388f5e6a467")
        mock_forget.assert_called_once()
        called_key, called_plan = mock_forget.call_args.args[0], mock_forget.call_args.args[1]
        self.assertEqual(called_key, "169843401")  # the sibling, not the unrelated track
        self.assertEqual(called_plan["path"], "C:/DJ_Ingestion/glass.mp3")

    def test_no_path_or_no_sibling_forgets_nothing(self):
        with patch.object(api.sync, "plans_from_old_library_all", return_value=[]), \
             patch.object(api.sync, "plans_from_dev_projection", return_value=[]), \
             patch.object(api.sync, "NEW_LIBRARY") as mock_new_lib, \
             patch.object(api.ft, "forget_track") as mock_forget:
            mock_new_lib.is_dir.return_value = False
            api._forget_siblings_by_path(None, already_forgotten_key="1")
            api._forget_siblings_by_path("C:\\nothing\\matches.mp3", already_forgotten_key="1")
        mock_forget.assert_not_called()


class DecisionStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.plan = plan([2500 + 15, 4500 + 15, 6500 + 15])
        self.fp = rd.fingerprint(self.plan, GRID)

    def test_save_load_and_history(self):
        d1 = rd.save_decision("1", self.plan, self.fp, {"status": "approved"}, self.dir)
        self.assertEqual(rd.load_decision("1", self.dir)["status"], "approved")
        d2 = rd.save_decision("1", self.plan, self.fp, {"status": "corrected", "phase_offset_beats": 3}, self.dir)
        self.assertEqual(len(d2["history"]), 1)
        self.assertEqual(d2["history"][0]["status"], "approved")
        self.assertTrue(rd.usable(d2, self.fp))
        self.assertIsNotNone(d1["decided_at"])

    def test_stale_when_grid_or_analysis_change_but_decision_survives(self):
        rd.save_decision("1", self.plan, self.fp, {"status": "corrected", "phase_offset_beats": 2}, self.dir)
        new_grid = [{**g, "time_ms": g["time_ms"] + 7} for g in GRID]
        fp_grid = rd.fingerprint(self.plan, new_grid)
        fp_plan = rd.fingerprint(plan([2500 + 15, 4500 + 15]), GRID)
        self.assertNotEqual(fp_grid, self.fp)
        self.assertNotEqual(fp_plan, self.fp)
        dec = rd.load_decision("1", self.dir)  # a re-analysis never rewrites it
        for fp in (fp_grid, fp_plan):
            self.assertTrue(rd.is_stale(dec, fp))
            self.assertFalse(rd.usable(dec, fp))
        self.assertEqual(dec["phase_offset_beats"], 2)  # kept, not deleted
        self.assertFalse(rd.is_stale(dec, self.fp))

    def test_reanalysis_with_same_result_keeps_decision_valid(self):
        rd.save_decision("1", self.plan, self.fp, {"status": "approved"}, self.dir)
        again = plan([2500 + 15, 4500 + 15, 6500 + 15])
        self.assertTrue(rd.usable(rd.load_decision("1", self.dir), rd.fingerprint(again, GRID)))

    def test_restore_proposal_goes_back_to_pending_keeping_history(self):
        rd.save_decision("1", self.plan, self.fp, {"status": "corrected", "cue_overrides": {"0": {"action": "delete"}}}, self.dir)
        doc = rd.restore_proposal("1", self.plan, self.fp, self.dir)
        self.assertEqual((doc["status"], doc["cue_overrides"]), ("pending", {}))
        self.assertEqual(doc["history"][-1]["status"], "corrected")
        self.assertFalse(rd.usable(doc, self.fp))

    def test_validation_rejects_bad_input(self):
        for bad in ({"status": "nope"}, {"phase_offset_beats": 4}, {"phase_offset_beats": -1},
                    {"cue_overrides": {"9": {"action": "delete"}}}, {"cue_overrides": {"0": {"action": "fly"}}},
                    {"global_shift": {"bars": 1000}}, {"cue_overrides": {"0": {"action": "pin"}}},
                    {"cue_overrides": {"0": {"action": "pin", "ms": -1}}}, {"cue_overrides": {"0": {"action": "pin", "ms": "3000"}}}):
            with self.assertRaises(ValueError, msg=str(bad)):
                rd.validate_decision(bad, 3)

    def test_validation_accepts_a_pin_override(self):
        clean = rd.validate_decision({"cue_overrides": {"0": {"action": "pin", "ms": 4020.5}}}, 3)
        self.assertEqual(clean["cue_overrides"], {"0": {"action": "pin", "ms": 4020.5}})

    def test_unsafe_key_rejected(self):
        with self.assertRaises(ValueError):
            rd.load_decision("../evil", self.dir)

    def test_new_track_decision_migrates_to_content_id(self):
        p = plan([3000 + 12], content_id=None, track_id="abc123")
        self.assertEqual(rd.decision_key(p), "pha_abc123")
        rd.save_decision("pha_abc123", p, "fp", {"status": "approved"}, self.dir)
        self.assertTrue(rd.migrate_to_content_id(p, "555", self.dir))
        moved = rd.load_decision("555", self.dir)
        self.assertEqual((moved["status"], moved["migrated_from"]), ("approved", "pha_abc123.json"))
        self.assertIsNotNone(rd.load_decision("pha_abc123", self.dir))  # original kept
        self.assertFalse(rd.migrate_to_content_id(p, "555", self.dir))  # never overwrites

    def test_path_normalization(self):
        self.assertEqual(rd.normalize_path("C:\\DJ Library\\Band\\A.WAV"), rd.normalize_path("c:/dj library/band/a.wav"))


class DecisionSnapTests(unittest.TestCase):
    def cues(self, d):
        return [(c["pqtz_ms"], c["beat_in_bar"]) for c in d["cues"]]

    def test_no_decision_uses_automatic_rule(self):
        d = sync.decide_track(plan([2500 + 15, 4500 + 15]), GRID)
        self.assertEqual(self.cues(d), [(3000, 1), (5000, 1)])

    def test_phase_decision_redefines_bar_start(self):
        # the user says the bar starts on the 4th pulse (phase 3): cues on pulse 4 stay where they are
        d = sync.decide_track(plan([2500 + 15, 4500 + 15]), GRID, decision={"phase_offset_beats": 3})
        self.assertEqual(d["status"], "OK")
        self.assertEqual(self.cues(d), [(2500, 4), (4500, 4)])
        self.assertTrue(all(c["shift_beats"] == 0 for c in d["cues"]))

    def test_delete_and_move_overrides(self):
        p = plan([3012, 5012, 9012])
        dec = {"cue_overrides": {"0": {"action": "delete"}, "1": {"action": "move", "bars": 1}}}
        d = sync.decide_track(p, GRID, decision=dec)
        self.assertEqual(sorted(self.cues(d)), [(7000, 1), (9000, 1)])
        self.assertEqual(sorted(c["source_index"] for c in d["cues"]), [1, 2])

    def test_global_shift_in_bars(self):
        d = sync.decide_track(plan([3012, 9012]), GRID, decision={"global_shift": {"bars": -1}})
        self.assertEqual(sorted(self.cues(d)), [(1000, 1), (7000, 1)])

    def test_override_collision_blocks(self):
        d = sync.decide_track(plan([3012, 5012]), GRID, decision={"cue_overrides": {"0": {"action": "move", "bars": 1}}})
        self.assertEqual(d["status"], "BLOCKED")
        self.assertIn("mismo compás", d["reasons"][0])

    def test_shift_outside_grid_blocks(self):
        d = sync.decide_track(plan([3012]), GRID, decision={"global_shift": {"bars": 500}})
        self.assertEqual(d["status"], "BLOCKED")

    def test_all_cues_deleted_writes_nothing(self):
        d = sync.decide_track(plan([3012]), GRID, decision={"cue_overrides": {"0": {"action": "delete"}}})
        self.assertEqual(d["status"], "SKIP_NO_CUES")

    def test_limit_counts_manual_cues_after_deletions(self):
        p = plan([3000 + 2000 * k + 12 for k in range(11)])
        self.assertEqual(sync.decide_track(p, GRID, 0, decision={"cue_overrides": {}})["status"], "BLOCKED")
        self.assertEqual(sync.decide_track(p, GRID, 0, decision={"cue_overrides": {"0": {"action": "delete"}}})["status"], "OK")

    def test_decision_still_uses_half_beat_guard(self):
        d = sync.decide_track(plan([3250]), GRID, decision={"phase_offset_beats": 0})
        self.assertEqual(d["status"], "BLOCKED")

    def test_pin_places_a_cue_exactly_at_the_marked_beat_even_off_downbeat(self):
        # 4000 ms is beat_index 6, beat_in_bar 3 - not a downbeat, and phase_offset_beats never touches a pin.
        d = sync.decide_track(plan([3012]), GRID, decision={"cue_overrides": {"0": {"action": "pin", "ms": 4020}}, "phase_offset_beats": 2})
        self.assertEqual(self.cues(d), [(4000, 3)])
        self.assertTrue(d["cues"][0]["pinned"])
        self.assertFalse(d["cues"][0]["moved_to_downbeat"])

    def test_pin_is_immune_to_phase_offset_beats_and_global_shift(self):
        p = plan([3012, 9012])
        d0 = sync.decide_track(p, GRID, decision={"cue_overrides": {"0": {"action": "pin", "ms": 4020}}, "phase_offset_beats": 0})
        d2 = sync.decide_track(p, GRID, decision={"cue_overrides": {"0": {"action": "pin", "ms": 4020}}, "phase_offset_beats": 2, "global_shift": {"bars": 1}})
        pinned0 = next(c for c in d0["cues"] if c["source_index"] == 0)
        pinned2 = next(c for c in d2["cues"] if c["source_index"] == 0)
        self.assertEqual(pinned0["pqtz_ms"], 4000)
        self.assertEqual(pinned2["pqtz_ms"], 4000)  # same exact grid beat regardless of phase/global_shift
        phased2 = next(c for c in d2["cues"] if c["source_index"] == 1)
        self.assertNotEqual(phased2["pqtz_ms"], next(c for c in d0["cues"] if c["source_index"] == 1)["pqtz_ms"])  # the non-pinned cue DID move

    def test_pin_colliding_with_a_phased_cue_blocks_like_any_other_collision(self):
        d = sync.decide_track(plan([3012, 9012]), GRID, decision={"cue_overrides": {"0": {"action": "pin", "ms": 9010}}, "phase_offset_beats": 0})
        self.assertEqual(d["status"], "BLOCKED")
        self.assertIn("mismo compás", d["reasons"][0])

    def test_pin_rejects_a_position_too_far_from_any_real_grid_beat(self):
        d = sync.decide_track(plan([3012]), GRID, decision={"cue_overrides": {"0": {"action": "pin", "ms": 4250}}})  # exactly half interval from both 4000 and 4500
        self.assertEqual(d["status"], "BLOCKED")


class WritePolicyTests(unittest.TestCase):
    def info(self, times, dec=None, flags=None, fp="fp", decision_usable=True):
        p = plan(times)
        flags = compute_flags(p, GRID) if flags is None else flags
        d = sync.decide_track(p, GRID, decision=dec if (dec and decision_usable) else None)
        return flags, d

    def test_blocker_never_writes(self):
        flags = compute_flags(plan([]), GRID)
        d = sync.decide_track(plan([]), GRID)
        ok, why = sync.eligibility(flags, {"status": "approved", "fingerprint": "fp"}, "fp", d)
        self.assertFalse(ok)
        self.assertIn("cue", why)

    # FRENTE 2 (2026-10-21): compute_flags() no longer derives a review-level doubt from cue/grid timing alone
    # (that mechanism is gone - see test_phrase_rule.py/test_review_system.py's FlagTests) - these two tests care
    # about eligibility()'s own behavior given SOME review flag, not about how that flag was produced, so they
    # supply one explicitly instead of relying on grid timing to trigger it.
    SOME_REVIEW_FLAG = [{"code": "SHIFT_AMBIGUOUS", "severity": "review", "reason_es": "x", "data": {}}]

    def test_review_flag_needs_current_approval(self):
        flags, d = self.info([2515, 4515, 6515], flags=self.SOME_REVIEW_FLAG)
        self.assertTrue(flags)
        self.assertFalse(sync.eligibility(flags, None, "fp", d)[0])
        self.assertFalse(sync.eligibility(flags, {"status": "pending", "fingerprint": "fp"}, "fp", d)[0])
        ok, _ = sync.eligibility(flags, {"status": "corrected", "fingerprint": "fp"}, "fp", d)
        self.assertTrue(ok)

    def test_stale_approval_does_not_write(self):
        flags, d = self.info([2515, 4515, 6515], flags=self.SOME_REVIEW_FLAG)
        ok, why = sync.eligibility(flags, {"status": "approved", "fingerprint": "OLD"}, "fp", d)
        self.assertFalse(ok)
        self.assertIn("vieja", why)

    def test_clean_track_still_needs_user_approval(self):
        flags, d = self.info(BAR_STARTS)
        self.assertEqual(flags, [])
        self.assertFalse(sync.eligibility(flags, None, "fp", d)[0])
        self.assertTrue(sync.eligibility(flags, {"status": "approved", "fingerprint": "fp"}, "fp", d)[0])

    def test_guard_failure_blocks_even_when_approved(self):
        p = plan([3000 + 2000 * k + 12 for k in range(11)])
        flags = compute_flags(p, GRID)
        d = sync.decide_track(p, GRID, decision={"cue_overrides": {}})
        self.assertFalse(sync.eligibility(flags, {"status": "approved", "fingerprint": "fp"}, "fp", d)[0])

    def test_state_hash_changes_with_decision(self):
        p = plan([2515, 4515])
        d0 = sync.decide_track(p, GRID, decision={"phase_offset_beats": 0})
        d3 = sync.decide_track(p, GRID, decision={"phase_offset_beats": 3})
        h0 = sync.state_hash("fp", {"status": "approved", "phase_offset_beats": 0}, d0)
        h3 = sync.state_hash("fp", {"status": "approved", "phase_offset_beats": 3}, d3)
        self.assertNotEqual(h0, h3)
        self.assertEqual(h0, sync.state_hash("fp", {"status": "approved", "phase_offset_beats": 0}, d0))


class VocalChangedFlagDropTests(unittest.TestCase):
    """rekordbox_sync.drop_vocal_changed_if_approved: once a vocal answer's cue change already has a current,
    non-stale approval covering it, VOCAL_ANSWER_CHANGED stops nagging - the track has nothing left to review for
    it. Every other flag, and the flag itself when there's no usable approval, is untouched."""

    def flags_with_vocal_changed(self):
        return [{"code": "FEW_CUES", "severity": "review", "reason_es": "x", "data": {}},
                {"code": "VOCAL_ANSWER_CHANGED", "severity": "review", "reason_es": "x", "data": {}}]

    def test_dropped_when_a_current_plain_approval_covers_the_current_fingerprint(self):
        flags = sync.drop_vocal_changed_if_approved(self.flags_with_vocal_changed(), {"status": "approved", "fingerprint": "fp"}, "fp")
        self.assertEqual(codes(flags), ["FEW_CUES"])

    def test_kept_when_the_decision_is_stale(self):
        flags = sync.drop_vocal_changed_if_approved(self.flags_with_vocal_changed(), {"status": "approved", "fingerprint": "OLD"}, "fp")
        self.assertEqual(codes(flags), ["FEW_CUES", "VOCAL_ANSWER_CHANGED"])

    def test_kept_when_there_is_no_decision_at_all(self):
        flags = sync.drop_vocal_changed_if_approved(self.flags_with_vocal_changed(), None, "fp")
        self.assertEqual(codes(flags), ["FEW_CUES", "VOCAL_ANSWER_CHANGED"])

    def test_kept_when_the_decision_is_still_pending(self):
        flags = sync.drop_vocal_changed_if_approved(self.flags_with_vocal_changed(), {"status": "pending", "fingerprint": "fp"}, "fp")
        self.assertEqual(codes(flags), ["FEW_CUES", "VOCAL_ANSWER_CHANGED"])

    def test_never_touches_other_flags(self):
        flags = sync.drop_vocal_changed_if_approved(self.flags_with_vocal_changed(), {"status": "approved", "fingerprint": "fp"}, "fp")
        self.assertIn("FEW_CUES", codes(flags))


class VocalAnswerCarryForwardTests(unittest.TestCase):
    """review_api._carry_forward_vocal_approval: when a vocal answer changes a track's cues, an existing PLAIN
    approval (no manual phase/shift/cue overrides) that was still current right before the change is refreshed
    onto the new cues automatically - so the user never has to revisit "Corregir cues" just to re-confirm the same
    decision they already made by answering the vocal question. Anything else (no approval yet, a stale approval,
    or one with manual edits) is left exactly as before this feature: for the user to review by hand."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        orig_load, orig_save = rd.load_decision, rd.save_decision
        rd.load_decision = lambda key, directory=None: orig_load(key, self.tmp)
        rd.save_decision = lambda key, p, fp, payload, directory=None, now=None: orig_save(key, p, fp, payload, self.tmp, now)
        self.addCleanup(setattr, rd, "load_decision", orig_load)
        self.addCleanup(setattr, rd, "save_decision", orig_save)
        orig_grid_for = api._grid_for
        api._grid_for = lambda ctx: GRID
        self.addCleanup(setattr, api, "_grid_for", orig_grid_for)

    def old_new(self, old_times, new_times):
        return plan(old_times, content_id="1"), plan(new_times, content_id="1")

    def test_plain_approval_is_carried_forward_onto_the_new_cues(self):
        old_plan, new_plan = self.old_new([2515, 4515], [2515, 4515, 6515])
        old_fp = rd.fingerprint(old_plan, GRID)
        rd.save_decision("1", old_plan, old_fp, {"status": "approved"}, self.tmp)
        self.assertTrue(api._carry_forward_vocal_approval({}, old_plan, new_plan))
        new_fp = rd.fingerprint(new_plan, GRID)
        saved = rd.load_decision("1", self.tmp)
        self.assertEqual(saved["fingerprint"], new_fp)
        self.assertEqual(saved["status"], "approved")
        self.assertFalse(rd.is_stale(saved, new_fp))

    def test_a_manually_corrected_decision_is_never_carried_forward(self):
        old_plan, new_plan = self.old_new([2515, 4515], [2515, 4515, 6515])
        old_fp = rd.fingerprint(old_plan, GRID)
        rd.save_decision("1", old_plan, old_fp, {"status": "corrected", "phase_offset_beats": 1}, self.tmp)
        self.assertFalse(api._carry_forward_vocal_approval({}, old_plan, new_plan))
        self.assertEqual(rd.load_decision("1", self.tmp)["fingerprint"], old_fp)  # untouched - stays stale

    def test_a_decision_already_stale_before_this_change_is_never_carried_forward(self):
        old_plan, new_plan = self.old_new([2515, 4515], [2515, 4515, 6515])
        rd.save_decision("1", old_plan, "SOME_OTHER_FINGERPRINT", {"status": "approved"}, self.tmp)
        self.assertFalse(api._carry_forward_vocal_approval({}, old_plan, new_plan))

    def test_a_track_with_no_decision_yet_is_never_carried_forward(self):
        old_plan, new_plan = self.old_new([2515, 4515], [2515, 4515, 6515])
        self.assertFalse(api._carry_forward_vocal_approval({}, old_plan, new_plan))

    def test_a_still_pending_decision_is_never_carried_forward(self):
        old_plan, new_plan = self.old_new([2515, 4515], [2515, 4515, 6515])
        rd.save_decision("1", old_plan, rd.fingerprint(old_plan, GRID), {"status": "pending"}, self.tmp)
        self.assertFalse(api._carry_forward_vocal_approval({}, old_plan, new_plan))

    def test_no_op_when_the_cues_did_not_actually_change(self):
        old_plan, new_plan = self.old_new([2515, 4515], [2515, 4515])
        old_fp = rd.fingerprint(old_plan, GRID)
        rd.save_decision("1", old_plan, old_fp, {"status": "approved"}, self.tmp)
        self.assertFalse(api._carry_forward_vocal_approval({}, old_plan, new_plan))  # already exactly current


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar(self):
        return self.value

    def fetchone(self):
        return self.value


class FakeSession:
    checkpoint = (0, 0, 0)

    def close(self):
        pass

    def flush(self):
        pass

    def execute(self, stmt):
        return FakeResult(FakeSession.checkpoint if "wal_checkpoint" in str(stmt) else "ok")


class FakeDb:
    instances = []

    def __init__(self, **kw):
        self.session = FakeSession()
        self.committed = self.rolled_back = self.closed = False
        self.wrote = []
        FakeDb.instances.append(self)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True

    def close(self):
        self.closed = True


class CachedVocalPendingTests(unittest.TestCase):
    """_has_pending_vocal_questions() now reuses cached facts/fingerprint: it must answer exactly like the original
    effective_state()-based logic, including right after an answer, a stale answer and a changed native file."""

    @staticmethod
    def original(ctx, policy):  # the implementation before the cache, verbatim
        st = api.vq.effective_state(ctx, policy=policy)
        answered_qs = {int(a["quadrature"]) for a in st["doc"]["answers"]}
        stale = set(st["stale"])
        return any(f["doubtful"] and (f["quadrature"] not in answered_qs or f["quadrature"] in stale) for f in st["facts"])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        p = patch.object(api.vq, "ANSWERS_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        self.native = self.dir / "native.json"
        # quadrature 1 ~20% coverage (doubtful), 2 silent, 3 full voice with v1=0 (rules disagree -> doubtful)
        frames = [{"time_start": round(i * 0.05, 3), "time_end": round(i * 0.05 + 0.05, 3), "vocal_score": 1.0 if (i < 63 or i >= 628) else 0.0}
                  for i in range(942)]
        self.native.write_text(json.dumps({"native": frames}), encoding="utf-8")
        self.ctx = {"content_id": "42", "track_id": None, "track": "T", "path": "x.wav", "source": "old", "audio_sha256": "sha",
                    "quadratures": [{"quadrature": i + 1, "start_seconds": i * 15.7, "end_seconds": (i + 1) * 15.7, "vocal": 0,
                                     "harmonic": 1, "rhythm_loaded": 1} for i in range(3)],
                    "native_path": self.native}

    def same(self):
        for policy in ({"old_library_auto_rule": "v1"}, {"old_library_auto_rule": "v2"}):
            self.assertEqual(api._has_pending_vocal_questions(self.ctx, policy), self.original(self.ctx, policy))
        return api._has_pending_vocal_questions(self.ctx, None)

    def test_matches_the_original_logic_through_answers_staleness_and_file_changes(self):
        facts = api.vq.quadrature_facts(self.ctx)
        doubtful = [f["quadrature"] for f in facts if f["doubtful"]]
        self.assertGreaterEqual(len(doubtful), 2)
        self.assertTrue(self.same())  # nothing answered
        api.vq.save_answer(self.ctx, doubtful[0], "si")
        self.assertTrue(self.same())  # one left - a fresh answer counts at once (cache hit)
        for q in doubtful[1:]:
            api.vq.save_answer(self.ctx, q, "no_se")
        self.assertFalse(self.same())  # all answered
        doc_path = self.dir / "42.json"
        doc = json.loads(doc_path.read_text(encoding="utf-8"))
        doc["answers"][0]["fingerprint"] = "old"
        doc_path.write_text(json.dumps(doc), encoding="utf-8")
        self.assertTrue(self.same())  # a stale answer is pending again
        frames = json.loads(self.native.read_text(encoding="utf-8"))["native"]
        for f in frames:
            f["vocal_score"] = 0.0
        self.native.write_text(json.dumps({"native": frames}), encoding="utf-8")
        import os
        os.utime(self.native, ns=(1, 1))  # a different mtime: the cache must recompute
        self.same()


class BatchAllOrNothingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "master.db"
        self.db_path.write_bytes(b"fake-db")
        FakeDb.instances = []
        self._orig = (sync._db_modules, sync.inspect_track, sync._write_track)
        sync._db_modules = lambda: (FakeDb, object(), lambda: 0)
        self.written = []
        sync._write_track = lambda db, tables, d: self.written.append(d["key"]) or {"content_id": d["key"], "expected": [], "unchanged": False}
        self.addCleanup(lambda: setattr(sync, "_db_modules", self._orig[0]))
        self.addCleanup(lambda: setattr(sync, "inspect_track", self._orig[1]))
        self.addCleanup(lambda: setattr(sync, "_write_track", self._orig[2]))

    def infos(self, table):
        sync.inspect_track = lambda session, tables, plan, **kw: table[plan["track"]]

    @staticmethod
    def info(key, eligible, reason="", h="h"):
        return {"key": key, "eligible": eligible, "eligibility_reason": reason, "status": "OK" if eligible else "BLOCKED",
                "state_hash": h, "cues": [], "reasons": []}

    def test_one_blocked_track_writes_nothing(self):
        self.infos({"a": self.info("a", True), "b": self.info("b", False, "Falta tu aprobación.")})
        plans = [{"track": "a"}, {"track": "b"}]
        with self.assertRaises(sync.BatchBlocked) as cm:
            sync.run_write(plans, Path(self.tmp.name) / "out", self.db_path)
        self.assertEqual([b["key"] for b in cm.exception.blocked], ["b"])
        self.assertEqual(self.written, [])  # no track was touched, not even the good one
        db = FakeDb.instances[-1]
        self.assertFalse(db.committed)
        self.assertTrue(db.rolled_back)

    def test_stale_preview_hash_blocks_everything(self):
        self.infos({"a": self.info("a", True, h="new")})
        with self.assertRaises(sync.BatchBlocked) as cm:
            sync.run_write([{"track": "a"}], Path(self.tmp.name) / "out", self.db_path, expected_hashes={"a": "old"})
        self.assertEqual(cm.exception.blocked[0]["status"], "PREVIEW_STALE")
        self.assertEqual(self.written, [])

    def test_blocked_batch_makes_no_backup_and_no_output_dir(self):
        self.infos({"a": self.info("a", False, "x")})
        out = Path(self.tmp.name) / "out"
        with self.assertRaises(sync.BatchBlocked):
            sync.run_write([{"track": "a"}], out, self.db_path)
        self.assertEqual(list(Path(self.tmp.name).glob("master.db.pha_sync*.bak")), [])
        self.assertFalse(out.exists())

    def test_backup_is_made_and_hash_verified_before_the_first_write(self):
        self.infos({"a": self.info("a", True)})
        seen = {}

        def fake_write(db, tables, d):
            seen["backups"] = [p.read_bytes() for p in Path(self.tmp.name).glob("master.db.pha_sync*.bak")]
            raise RuntimeError("stop here")

        sync._write_track = fake_write
        with self.assertRaisesRegex(RuntimeError, "stop here"):
            sync.run_write([{"track": "a"}], Path(self.tmp.name) / "out", self.db_path)
        self.assertEqual(seen["backups"], [b"fake-db"])  # backup existed, identical, before the first write
        db = FakeDb.instances[-1]
        self.assertTrue(db.rolled_back)  # and the failure rolled everything back
        self.assertFalse(db.committed)

    def test_replaced_cues_report_is_written_after_the_backup_and_before_the_first_write(self):
        info = {**self.info("a", True), "track_name": "Artist - Song", "content_id": "77",
                "manual_db_cues": [{"ms": 65432, "color": 1, "comment": "intro"}, {"ms": 1000, "color": 0, "comment": None}]}
        self.infos({"a": info})
        out = Path(self.tmp.name) / "out"
        seen = {}

        def fake_write(db, tables, d):
            seen["backups"] = len(list(Path(self.tmp.name).glob("master.db.pha_sync*.bak")))
            seen["report"] = json.loads((out / "replaced_memory_cues.json").read_text(encoding="utf-8"))
            raise RuntimeError("stop here")

        sync._write_track = fake_write
        with self.assertRaisesRegex(RuntimeError, "stop here"):
            sync.run_write([{"track": "a"}], out, self.db_path)
        self.assertEqual(seen["backups"], 1)  # the automatic backup is still made first
        t = seen["report"]["tracks"][0]
        self.assertEqual((t["track"], t["content_id"], t["count"]), ("Artist - Song", "77", 2))
        self.assertEqual([(c["ms"], c["time"], c["color"]) for c in t["cues"]], [(1000, "0:01.000", 0), (65432, "1:05.432", 1)])

    def test_no_report_when_no_track_has_foreign_cues(self):
        self.infos({"a": {**self.info("a", True), "manual_db_cues": []}})
        out = Path(self.tmp.name) / "out"
        sync._write_track = lambda db, tables, d: (_ for _ in ()).throw(RuntimeError("stop here"))
        with self.assertRaisesRegex(RuntimeError, "stop here"):
            sync.run_write([{"track": "a"}], out, self.db_path)
        self.assertFalse((out / "replaced_memory_cues.json").exists())

    def test_writer_replaces_every_memory_cue_and_limit_ignores_foreign_ones(self):
        src = (WRITERS / "rekordbox_sync.py").read_text(encoding="utf-8")
        body = src.split("def _write_track")[1].split("\ndef ")[0]
        self.assertIn("for c in memory:\n        db.delete(c)", body)  # every memory cue, not only 'PHA xxx'
        self.assertIn("for c in new]", body)  # the cue cache holds only the new PHA cues
        self.assertIn("d = decide_track(plan, grid, 0, decision=eff", src)  # CUE_LIMIT counts PHA cues only

    def test_rekordbox_open_aborts_before_backup(self):
        sync._db_modules = lambda: (FakeDb, object(), lambda: 4242)
        with self.assertRaisesRegex(RuntimeError, "BLOCKED_REKORDBOX_OPEN"):
            sync.run_write([{"track": "a"}], Path(self.tmp.name) / "out", self.db_path)
        self.assertEqual(list(Path(self.tmp.name).glob("*.bak")), [])


class PersistenceConfirmationTests(unittest.TestCase):
    """The reported 'written and verified' must mean master.db on disk really holds the change."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = Path(self.tmp.name) / "master.db"
        self.db_path.write_bytes(b"before")
        self.sha_before = sync.sha256(self.db_path)
        FakeDb.instances = []
        FakeSession.checkpoint = (0, 0, 0)
        self._orig = (sync._db_modules, sync.inspect_track, sync._write_track, sync._readback, sync._verify_in_new_process)
        sync._db_modules = lambda: (FakeDb, object(), lambda: 0)
        sync.inspect_track = lambda session, tables, plan, **kw: {
            "key": "1", "eligible": True, "eligibility_reason": "", "status": "OK", "state_hash": "h", "cues": [], "reasons": []}
        self.unchanged = False
        sync._write_track = lambda db, tables, d: {"content_id": "1", "expected": [], "unchanged": self.unchanged}
        sync._readback = lambda db, tables, audit: [{"content_id": "1", "ok": True}]
        self.child = {"ok": True, "tracks_checked": 1, "mismatches": []}
        sync._verify_in_new_process = lambda db_path, audit: self.child
        for i, name in enumerate(("_db_modules", "inspect_track", "_write_track", "_readback", "_verify_in_new_process")):
            self.addCleanup(lambda n=name, o=self._orig[i]: setattr(sync, n, o))

    def run_write(self):
        return sync.run_write([{"track": "a"}], Path(self.tmp.name) / "out", self.db_path)

    def test_file_unchanged_after_a_rewrite_is_not_confirmed(self):
        # after == before with rewritten > 0: the exact symptom seen from the UI
        with self.assertRaises(sync.PersistenceUnconfirmed) as cm:
            self.run_write()
        pr = cm.exception.payload["persisted"]
        self.assertFalse(pr["ok"])
        self.assertFalse(pr["file_changed"])
        self.assertEqual(pr["rewritten"], 1)
        result = json.loads((Path(self.tmp.name) / "out" / "write_result.json").read_text(encoding="utf-8"))
        self.assertFalse(result["passed"])  # never reported as passed
        self.assertEqual(result["db_sha256_after"], result["db_sha256_before"])

    def test_file_changed_and_new_process_readback_ok_confirms(self):
        def verifier(db_path, audit):
            self.db_path.write_bytes(b"after: checkpointed into the main file")
            return self.child

        sync._verify_in_new_process = verifier
        result = self.run_write()
        self.assertTrue(result["passed"])
        self.assertTrue(result["persisted"]["ok"])
        self.assertTrue(result["persisted"]["file_changed"])
        self.assertNotEqual(result["db_sha256_after"], result["db_sha256_before"])

    def test_wal_left_unconsolidated_is_not_confirmed(self):
        self.db_path.write_bytes(b"changed")
        Path(str(self.db_path) + "-wal").write_bytes(b"x" * 4096)
        with self.assertRaises(sync.PersistenceUnconfirmed) as cm:
            self.run_write()
        self.assertEqual(cm.exception.payload["persisted"]["wal_bytes"], 4096)

    def test_busy_checkpoint_is_not_confirmed(self):
        self.db_path.write_bytes(b"changed")
        FakeSession.checkpoint = (1, 10, 3)  # busy=1: the WAL could not be consolidated
        with self.assertRaises(sync.PersistenceUnconfirmed):
            self.run_write()

    def test_new_process_readback_mismatch_is_not_confirmed(self):
        self.db_path.write_bytes(b"changed")
        self.child = {"ok": False, "tracks_checked": 1, "mismatches": [{"content_id": "1", "cues_match": False}]}
        with self.assertRaises(sync.PersistenceUnconfirmed) as cm:
            self.run_write()
        self.assertFalse(cm.exception.payload["persisted"]["new_process_readback_ok"])

    def test_verifier_that_cannot_run_is_not_confirmed(self):
        self.db_path.write_bytes(b"changed")
        self.child = {"ok": False, "tracks_checked": 0, "mismatches": [], "error": "verifier could not run"}
        with self.assertRaises(sync.PersistenceUnconfirmed):
            self.run_write()

    def test_only_unchanged_tracks_do_not_need_the_file_to_change(self):
        self.unchanged = True
        result = self.run_write()  # idempotent re-write: nothing to persist, file legitimately identical
        self.assertTrue(result["persisted"]["ok"])
        self.assertFalse(result["persisted"]["file_changed"])
        self.assertEqual(result["tracks_rewritten"], 0)

    def test_confirm_persisted_direct(self):
        audit = [{"content_id": "1", "expected": [], "unchanged": False}]
        self.assertFalse(sync.confirm_persisted(self.db_path, audit, self.sha_before, [0, 0, 0])["ok"])
        self.db_path.write_bytes(b"changed")
        self.assertTrue(sync.confirm_persisted(self.db_path, audit, self.sha_before, [0, 0, 0])["ok"])
        self.assertFalse(sync.confirm_persisted(self.db_path, audit, self.sha_before, None)["ok"])


class ConnectionReleaseTests(unittest.TestCase):
    def test_no_leaked_engines_in_the_ui_api_or_the_writer(self):
        api = (WRITERS / "review_api.py").read_text(encoding="utf-8")
        self.assertNotIn("db.session.close()", api)  # closing only the session leaves the pooled connection (and the WAL) open
        self.assertIn("sync._release_db(db)", api)
        sync_src = (WRITERS / "rekordbox_sync.py").read_text(encoding="utf-8")
        self.assertNotIn("db.session.close()", sync_src)
        self.assertIn("engine.dispose()", sync_src)
        self.assertIn("wal_checkpoint(TRUNCATE)", sync_src)
        self.assertIn("--verify-persisted", sync_src)  # independent fresh-process read-back

    def test_release_disposes_the_engine(self):
        events = []

        class Eng:
            def dispose(self):
                events.append("dispose")

        class Db:
            engine = Eng()

            def close(self):
                events.append("close")

        sync._release_db(Db())
        self.assertEqual(events, ["close", "dispose"])

    def test_api_reports_unconfirmed_persistence_in_spanish(self):
        api = (WRITERS / "review_api.py").read_text(encoding="utf-8")
        self.assertIn("No se pudo confirmar que quedó guardado en Rekordbox", api)
        self.assertIn("PERSISTENCE_UNCONFIRMED", api)


def dreams_like_grid():
    """Like dreams: the Rekordbox grid starts MID-BAR (idx 0 = pulse 3, idx 1 = pulse 4), so bar 1 starts at idx 2."""
    return [{"beat_index": i, "beat_in_bar": (i + 2) % 4 + 1, "tempo_x100": 13200, "time_ms": round(48 + 454.545 * i)} for i in range(300)]


class BarPulseTests(unittest.TestCase):
    def setUp(self):
        self.grid = dreams_like_grid()
        self.loc = bp.Locator(self.grid)

    def test_first_beats_are_before_bar_one(self):
        self.assertEqual([self.grid[i]["beat_in_bar"] for i in range(6)], [3, 4, 1, 2, 3, 4])
        p0, p1, p2 = self.loc.locate(48), self.loc.locate(503), self.loc.locate(957)
        self.assertEqual((p0["bar"], p0["pulse"]), (0, 3))
        self.assertEqual((p1["bar"], p1["pulse"]), (0, 4))
        self.assertEqual((p2["bar"], p2["pulse"]), (1, 1))  # bar 1 = first beat_in_bar == 1

    def test_bar_numbers_count_from_the_first_bar_start(self):
        for idx, (bar, pulse) in {2: (1, 1), 5: (1, 4), 6: (2, 1), 98: (25, 1), 96: (24, 3), 94: (24, 1)}.items():
            p = self.loc.locate(self.grid[idx]["time_ms"] + 12)  # 12 ms late still reads the same beat
            self.assertEqual((p["bar"], p["pulse"], p["beat_index"]), (bar, pulse, idx), idx)

    def test_labels_in_spanish(self):
        self.assertEqual(bp.bar_pulse_label(24, 3), "Compás 24 · pulso 3")
        self.assertEqual(bp.bar_pulse_label(0, 3), "Antes del compás 1 · pulso 3")
        self.assertEqual(bp.bar_pulse_label(None, 1), "—")

    def test_empty_grid_and_none(self):
        self.assertIsNone(bp.Locator([]).locate(1000))
        self.assertIsNone(self.loc.locate(None))


class PhaseSemanticsTests(unittest.TestCase):
    """phase k = the real bar starts on the Rekordbox pulses whose beat_in_bar == k + 1; cues go to the nearest such pulse."""

    def setUp(self):
        self.grid = dreams_like_grid()
        self.by_ms = {g["time_ms"]: g["beat_in_bar"] for g in self.grid}
        # the analyzer's cues sit on Rekordbox pulse 3 (beat_in_bar == 3), like dreams
        self.plan = plan([self.grid[i]["time_ms"] + 9 for i in (96, 128, 160, 224)], bits="101")

    def test_phase_maps_to_pulse(self):
        self.assertEqual([bp.phase_bar_pulse(k) for k in range(4)], [1, 2, 3, 4])
        self.assertEqual([((1 + k - 1) % 4) + 1 for k in range(4)], [bp.phase_bar_pulse(k) for k in range(4)])
        self.assertIn("pulso 3", bp.phase_sentence(2))

    def test_every_phase_lands_every_cue_on_that_pulse(self):
        for k in range(4):
            d = sync.decide_track(self.plan, self.grid, 0, decision={"phase_offset_beats": k})
            self.assertEqual(d["status"], "OK", k)
            self.assertEqual({c["beat_in_bar"] for c in d["cues"]}, {k + 1}, k)
            self.assertEqual({self.by_ms[c["pqtz_ms"]] for c in d["cues"]}, {k + 1}, k)  # really on that Rekordbox pulse

    def test_phase_equal_to_the_cue_pulse_does_not_move_them(self):
        d = sync.decide_track(self.plan, self.grid, 0, decision={"phase_offset_beats": 2})  # pulse 3
        self.assertTrue(all(c["shift_beats"] == 0 for c in d["cues"]))

    def test_phase_is_stored_and_applied_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            for k in range(4):
                fp = rd.fingerprint(self.plan, self.grid)
                rd.save_decision("55", self.plan, fp, {"status": "corrected", "phase_offset_beats": k}, Path(tmp))
                loaded = rd.load_decision("55", Path(tmp))
                self.assertEqual(loaded["phase_offset_beats"], k)
                self.assertTrue(rd.usable(loaded, fp))
                d = sync.decide_track(self.plan, self.grid, 0, decision=loaded)
                self.assertEqual({c["beat_in_bar"] for c in d["cues"]}, {k + 1})

    def test_phase_table_for_the_ui_matches_the_engine(self):
        loc = bp.Locator(self.grid)
        table = api._phase_table(self.plan, self.grid, 0, {}, loc)
        self.assertEqual(sorted(table), ["0", "1", "2", "3"])
        for k in range(4):
            cues = table[str(k)]["cues"]
            self.assertEqual({c["pulse"] for c in cues}, {k + 1})
            self.assertEqual(table[str(k)]["pulse"], k + 1)
            self.assertEqual([c["index"] for c in cues], [0, 1, 2, 3])
            self.assertTrue(all(c["bar"] >= 1 for c in cues))
            self.assertEqual(table[str(k)]["sentence"], bp.phase_sentence(k))

    def test_phase_table_keeps_the_users_other_corrections(self):
        loc = bp.Locator(self.grid)
        base = {"cue_overrides": {"0": {"action": "delete"}, "1": {"action": "move", "bars": 1}}, "global_shift": {"bars": 0, "beats": 0}}
        table = api._phase_table(self.plan, self.grid, 0, base, loc)
        for k in range(4):
            self.assertEqual([c["index"] for c in table[str(k)]["cues"]], [1, 2, 3])  # cue 0 removed in every phase
        plain = api._phase_table(self.plan, self.grid, 0, {}, loc)["2"]["cues"]
        moved = api._phase_table(self.plan, self.grid, 0, base, loc)["2"]["cues"]
        self.assertEqual(moved[0]["bar"], plain[1]["bar"] + 1)  # +1 bar on cue 1


class RekordboxProcessGuardTests(unittest.TestCase):
    def test_agent_and_app_are_recognised_and_unrelated_processes_are_not(self):
        f = sync.find_rekordbox_process
        self.assertEqual(f([(1, "python.exe"), (2, "rekordboxAgent.exe")]), (2, "rekordboxAgent.exe"))
        self.assertEqual(f([(7, "rekordbox.exe")]), (7, "rekordbox.exe"))
        self.assertEqual(f([(9, "REKORDBOXAGENT.EXE")])[0], 9)
        self.assertEqual(f([(9, "rekordbox")])[0], 9)
        self.assertIsNone(f([(1, "python.exe"), (2, "node.exe"), (3, "AWCC.SCSubAgent.exe"), (4, "notrekordbox.exe")]))
        self.assertIsNone(f([]))

    def test_rekordbox_pid_sees_a_lone_agent(self):
        orig = sync._running_processes
        self.addCleanup(lambda: setattr(sync, "_running_processes", orig))
        sync._running_processes = lambda: iter([(10, "python.exe"), (4321, "rekordboxAgent.exe")])
        self.assertEqual(sync.rekordbox_pid(), 4321)
        sync._running_processes = lambda: iter([(10, "python.exe")])
        self.assertEqual(sync.rekordbox_pid(), 0)

    def test_the_guard_is_the_one_the_db_helpers_hand_out(self):
        text = (WRITERS / "rekordbox_sync.py").read_text(encoding="utf-8")
        self.assertIn("return Rekordbox6Database, tables, rekordbox_pid", text)  # write path + status checks share it

    def test_write_is_refused_when_only_the_agent_runs(self):
        orig = sync._running_processes
        self.addCleanup(lambda: setattr(sync, "_running_processes", orig))
        sync._running_processes = lambda: iter([(4321, "rekordboxAgent.exe")])
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "master.db"
            db.write_bytes(b"x")
            with self.assertRaisesRegex(RuntimeError, "BLOCKED_REKORDBOX_OPEN"):
                sync.run_write([{"track": "a"}], Path(tmp) / "out", db)
            self.assertEqual(list(Path(tmp).glob("*.bak")), [])  # refused before any backup

    def test_api_message_mentions_the_agent(self):
        with self.assertRaises(api.ApiError) as cm:
            api._need_closed_for_write(lambda: 4321)
        self.assertEqual(cm.exception.code, "REKORDBOX_OPEN")
        self.assertIn("Agent", cm.exception.message)
        api._need_closed_for_write(lambda: 0)  # closed -> no error


class AudioProbeFormatTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not on PATH")
    def test_mp3_is_decoded_with_ffmpeg_and_the_intro_is_found(self):
        import numpy as np

        with tempfile.TemporaryDirectory() as tmp:
            wav, mp3 = Path(tmp) / "a.wav", Path(tmp) / "a.mp3"
            sr = 22050
            x = np.zeros(sr * 4, dtype=np.float32)
            x[sr:] = 0.5 * np.sin(np.arange(len(x) - sr) * 0.2)  # silence for 1 s, then music
            with wave.open(str(wav), "wb") as w:
                w.setnchannels(1), w.setsampwidth(2), w.setframerate(sr)
                w.writeframes((x * 32767).astype("<i2").tobytes())
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(wav), str(mp3)], check=True)
            ms = audio_probe.first_audible_ms(mp3, use_cache=False)
            self.assertIsNotNone(ms)
            self.assertAlmostEqual(ms, 1000, delta=120)

    def test_without_ffmpeg_a_non_wav_is_unknown_not_an_error(self):
        orig = shutil.which
        self.addCleanup(lambda: setattr(shutil, "which", orig))
        shutil.which = lambda name, *a, **k: None
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "x.mp3"
            f.write_bytes(b"not really an mp3")
            self.assertIsNone(audio_probe.first_audible_ms(f, use_cache=False))


class StaticSafetyTests(unittest.TestCase):
    def test_new_modules_never_touch_the_db_writer_apis(self):
        for name in ("review_flags.py", "review_decisions.py", "audio_probe.py", "review_api.py"):
            text = (WRITERS / name).read_text(encoding="utf-8")
            self.assertNotIn("tables.DjmdCue(", text, name)
            self.assertNotIn("db.commit(", text, name)

    def test_review_flags_is_pure(self):
        text = (WRITERS / "review_flags.py").read_text(encoding="utf-8")
        for forbidden in ("open(", "read_text", "write_text", "pyrekordbox", "os.environ"):
            self.assertNotIn(forbidden, text)


if __name__ == "__main__":
    unittest.main()
