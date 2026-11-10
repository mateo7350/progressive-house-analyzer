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
sys.path.insert(0, str(Path(__file__).resolve().parent))

from unittest.mock import patch

try:
    import audio_probe  # noqa: E402
    import bar_positions as bp  # noqa: E402
    import delete_track_v1 as dt  # noqa: E402
    import forgotten_tracks as ft  # noqa: E402
    import review_api as api  # noqa: E402
    import review_decisions as rd  # noqa: E402
    import rekordbox_sync as sync  # noqa: E402
    from review_flags import compute_flags, summarize  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")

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

    def test_empty_intro_no_longer_flags_without_a_precomputed_unified_phase_decision(self):
        # EMPTY_INTRO is gone from compute_flags() (FRENTE 2, 2026-10-21) - folded into UNIFIED_PHASE, which needs
        # a precomputed plan["unified_phase"] to ever fire (see test_constant_phase_... above).
        self.assertEqual(compute_flags(plan(BAR_STARTS), GRID, first_audible_ms=1000 + 2 * 500), [])
        self.assertEqual(compute_flags(plan(BAR_STARTS), GRID, first_audible_ms=1000 + 100), [])
        self.assertEqual(compute_flags(plan(BAR_STARTS), GRID, first_audible_ms=None), [])

    def test_large_offset(self):
        # Redefined 2026-10-28: no longer the analyzer's own reference clock vs the grid (raw cue-time
        # arithmetic can no longer trigger it on its own) - now reads precomputed, real-audio kick-vs-grid
        # evidence from plan["grid_offset_review"] (scripts/product/grid_offset_review_v1.py), same pattern as
        # harm_review_flags/melody_flags. A synthetic plan with none attached shows nothing (even with a real
        # position offset) - the flag needs real audio evidence, not raw cue-time drift.
        self.assertEqual(codes(compute_flags(plan([3000 + 70, 5000 + 70, 9000 + 70]), GRID)), [])
        flagged_plan = plan([3000 + 70, 5000 + 70, 9000 + 70])
        flagged_plan["grid_offset_review"] = {"unmeasurable": False, "flagged": True, "calibrated_ms": -70.0,
                                              "mad_ms": 3.0, "n": 50, "message": "La grilla queda 70 ms después del golpe real: corregila."}
        self.assertEqual(codes(compute_flags(flagged_plan, GRID)), ["LARGE_OFFSET"])

    def test_cue_count_flags(self):
        # FEW_CUES removed entirely (2026-10-21): a track with 1-2 cues shows no flag at all any more - only
        # OVER_LIMIT (too many) still reports on cue count.
        self.assertEqual(codes(compute_flags(plan([3010]), GRID)), [])
        self.assertEqual(codes(compute_flags(plan([3010, 5010]), GRID)), [])
        # NO_CUES removed entirely (2026-10-21, FRENTE 2): a track with 0 cues never reaches Review any more (the
        # batch pipeline already fails that track's whole analysis run upstream, confirmed 0 real cases) - this
        # compute_flags() call simply has nothing to report for it now.
        self.assertEqual(codes(compute_flags(plan([]), GRID)), [])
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

    def test_audio_probe_detects_empty_intro(self):
        sr = 1000
        x = np.zeros(sr * 10, dtype=np.float32)
        x[1000:] = 0.5 * np.sin(np.arange(len(x) - 1000) * 0.3)  # music starts at 1.0 s
        self.assertAlmostEqual(audio_probe.first_audible_ms_from_samples(x, sr), 1000, delta=20)


class ForgottenTracksTests(unittest.TestCase):
    """"Olvidar" a ghost track (deleted by hand in Rekordbox, still shown in "Para revisar") - see
    forgotten_tracks.py. Never touches summary.json/rekordbox_write_plan.json/new_library_analysis; archives the
    PHA-local snapshot and harm_review_v1.known_tracks() filters the key out from there on."""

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

    def test_known_tracks_filters_out_a_forgotten_key(self):
        # 2026-11-02 (Paso b): all_plans()/_base_plans() are gone - harm_review_v1.known_tracks() is the new
        # track enumeration, filtered by forgotten_keys() the same way.
        import harm_review_v1 as hrv
        p1, p2 = plan([3012], content_id="1"), plan([3012], content_id="2")
        ft.forget_track("1", p1, None, None, self.path)

        class FakeSync:
            NEW_LIBRARY = Path("/does/not/exist")

            @staticmethod
            def plans_from_old_library_all():
                return [p1, p2]

            @staticmethod
            def plans_from_dev_projection():
                return []

        out = hrv.known_tracks(FakeSync, ft.forgotten_keys(self.path), lambda plans: plans)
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


class LoadForgetStateRealCallTests(unittest.TestCase):
    """F16 (2026-11-10): _load_forget_state() had a real NameError bug - it called _vocal_contexts(), which
    "Paso b" deleted along with the rest of the old Vocales machinery but left 2 call sites referencing (the
    other was cmd_forget_track's own now-removed inline duplicate). Found and fixed while using
    cmd_forget_track for real (Four Candles/Deepmind). Every other test touching this path
    (BatchDeleteForgetTests above) mocks _load_forget_state itself, which would hide this exact regression -
    this test calls it for real, unmocked, against a key that cannot exist in the real store."""

    def test_real_call_against_a_nonexistent_key_returns_cleanly_no_nameerror(self):
        decision, vocal_doc = api._load_forget_state("f16-regression-nonexistent-key-999", {"path": None})
        self.assertIsNone(decision)
        self.assertIsNone(vocal_doc)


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


class ConnectionReleaseTests(unittest.TestCase):
    def test_no_leaked_engines_in_the_ui_api_or_the_writer(self):
        # 2026-11-02 (Paso b): the WAL-checkpoint/fresh-process-readback assertions (wal_checkpoint(TRUNCATE),
        # --verify-persisted) went with run_write()/confirm_persisted() - the old writer. The one invariant
        # that still matters today - never leak a pooled connection, always dispose the engine - stays.
        api_src = (WRITERS / "review_api.py").read_text(encoding="utf-8")
        self.assertNotIn("db.session.close()", api_src)  # closing only the session leaves the pooled connection (and the WAL) open
        self.assertIn("sync._release_db(db)", api_src)
        sync_src = (WRITERS / "rekordbox_sync.py").read_text(encoding="utf-8")
        self.assertNotIn("db.session.close()", sync_src)
        self.assertIn("engine.dispose()", sync_src)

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
        # 2026-11-10: cmd_write now does call harm_write_v1.real_run() for real (the safeguards round) -
        # harm_write_v1.PersistenceUnconfirmed exists again (recovered from the old writer) and DOES
        # propagate through cmd_write -> main()'s generic exception handler, but as {"error": "INTERNAL",
        # "message": "Error interno: <raw English text>"} - main() never gives it (or
        # WriteVerificationFailed/WriteIntentMismatch) a dedicated Spanish ApiError the way REKORDBOX_OPEN/
        # SINGLE_TRACK_LIMIT/etc. get. Left as a known, real gap rather than silently claimed fixed - not
        # in scope for the safeguards round itself (confirmed with the user: 4 specific points, this isn't
        # one of them).
        self.skipTest("real_run()'s own exceptions surface as generic INTERNAL errors, not a dedicated "
                      "Spanish ApiError yet - real gap, out of scope for this round")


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
        # 2026-11-02 (Paso b): run_write() itself is gone (the old writer) - the guard it used to check is
        # the SAME rekordbox_pid()/_need_closed_for_write() exercised directly below and in
        # test_rekordbox_pid_sees_a_lone_agent above; nothing left here is specific to the old write path.
        orig = sync._running_processes
        self.addCleanup(lambda: setattr(sync, "_running_processes", orig))
        sync._running_processes = lambda: iter([(4321, "rekordboxAgent.exe")])
        with self.assertRaises(api.ApiError) as cm:
            api._need_closed_for_write(sync.rekordbox_pid)
        self.assertEqual(cm.exception.code, "REKORDBOX_OPEN")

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
