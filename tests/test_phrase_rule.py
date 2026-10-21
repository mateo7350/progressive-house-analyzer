"""Phrase rule (align cues to phrase starts anchored at the first audible sound) + golden reference cues.

Synthetic Rekordbox grids only; the golden file holds the real grids of 4 tracks verified by the user + dreams.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

import bar_positions as bp  # noqa: E402
import rekordbox_sync as sync  # noqa: E402
from review_flags import MAX_PHRASE_SHIFT_BEATS, compute_flags, evaluate_phrase_rule  # noqa: E402

GOLDEN = json.loads((ROOT / "tests" / "golden_cues_v1.json").read_text(encoding="utf-8"))


def grid_from(times, first_bib):
    return [{"beat_index": i, "beat_in_bar": (first_bib - 1 + i) % 4 + 1, "tempo_x100": 13200, "time_ms": t} for i, t in enumerate(times)]


def dreams_like(n=400):
    """Beat 0 = pulse 3 (mid-bar), so bar 1 starts at beat index 2 - exactly the dreams situation."""
    return grid_from([round(48 + 454.545 * i) for i in range(n)], first_bib=3)


def plan(times_ms, bits="101"):
    return {"content_id": "1", "path": "x.wav", "track": "T",
            "cues": [{"start_seconds": t / 1000, "state_bits": bits, "color_label": "X"} for t in times_ms]}


def ms_of(grid, idx, late=9):
    return grid[idx]["time_ms"] + late


def pos(grid, ms):
    p = bp.Locator(grid).locate(ms)
    return f"{p['bar']}.{p['pulse']}"


AUDIBLE = 930  # first sound at bar 1 pulse 1 (beat index 2, 957 ms), 27 ms early


class PhraseRuleTests(unittest.TestCase):
    def setUp(self):
        self.grid = dreams_like()
        # analyzer cues 8 bars apart on Rekordbox pulse 3 (bars 24, 32, 40, 72), 9 ms EARLY like dreams (-11 ms):
        # the nearest-downbeat snap then falls on the earlier bar start (the +-2 tie resolved the wrong way)
        self.cues = [ms_of(self.grid, i, late=-9) for i in (96, 128, 160, 288)]

    def test_dreams_case_all_cues_go_to_phrase_starts_plus_two_pulses(self):
        r = evaluate_phrase_rule(self.cues, self.grid, AUDIBLE)
        self.assertEqual((r["status"], r["shift_beats"], r["anchor_bar"], r["confidence"]), ("ALIGNED", 2, 1, "high"))
        self.assertEqual([f"{c['bar']}.{c['beat_in_bar']}" for c in r["cues"]], ["25.1", "33.1", "41.1", "73.1"])
        self.assertTrue(all((c["bar"] - 1) % 8 == 0 for c in r["cues"]))  # bar congruent to the anchor (mod 8)
        self.assertTrue(all(abs(c["shift_beats"]) <= MAX_PHRASE_SHIFT_BEATS for c in r["cues"]))

    def test_tie_plus_minus_two_is_resolved_by_the_anchor_in_both_directions(self):
        # cues on pulse 3 of bars 24 and 32: a bar start is 2 pulses before AND 2 after; only +2 lands on a phrase start
        r = evaluate_phrase_rule([ms_of(self.grid, 96), ms_of(self.grid, 128)], self.grid, AUDIBLE)
        self.assertEqual((r["status"], r["shift_beats"]), ("ALIGNED", 2))
        self.assertEqual([c["bar"] for c in r["cues"]], [25, 33])
        # cues on pulse 3 of bars 25 and 33: now the phrase start is 2 pulses BEFORE
        r2 = evaluate_phrase_rule([ms_of(self.grid, 100), ms_of(self.grid, 132)], self.grid, AUDIBLE)
        self.assertEqual((r2["status"], r2["shift_beats"]), ("ALIGNED", -2))
        self.assertEqual([f"{c['bar']}.1" for c in r2["cues"]], ["25.1", "33.1"])

    def test_engine_uses_the_rule_instead_of_the_nearest_downbeat_tie(self):
        plain = sync.decide_track(plan(self.cues), self.grid)  # no audio anchor: old behaviour (tie -> earlier bar start)
        ruled = sync.decide_track(plan(self.cues), self.grid, audible_ms=AUDIBLE)
        self.assertEqual([pos(self.grid, c["pqtz_ms"]) for c in sorted(plain["cues"], key=lambda c: c["pqtz_ms"])], ["24.1", "32.1", "40.1", "72.1"])
        self.assertEqual(ruled["status"], "OK")
        self.assertTrue(ruled["phrase_aligned"])
        self.assertEqual([pos(self.grid, c["pqtz_ms"]) for c in sorted(ruled["cues"], key=lambda c: c["pqtz_ms"])], ["25.1", "33.1", "41.1", "73.1"])

    def test_rule_never_changes_colors_or_cue_count(self):
        p = plan(self.cues)
        for i, bits in enumerate(("101", "111", "000", "110")):
            p["cues"][i]["state_bits"] = bits
        d = sync.decide_track(p, self.grid, audible_ms=AUDIBLE)
        self.assertEqual(len(d["cues"]), 4)
        by_index = {c["source_index"]: c for c in d["cues"]}
        for i, want in enumerate((6, 1, 4, 7)):  # canonical colours of 101, 111, 000, 110
            self.assertEqual(by_index[i]["color"], want)
            self.assertEqual(by_index[i]["comment"], f"PHA {p['cues'][i]['state_bits']}")

    def test_no_audio_means_no_rule(self):
        r = evaluate_phrase_rule(self.cues, self.grid, None)
        self.assertEqual(r["status"], "NO_ANCHOR")
        self.assertIn("audio", r["reason"])
        d = sync.decide_track(plan(self.cues), self.grid, audible_ms=None)
        self.assertFalse(d.get("phrase_aligned"))
        # FRENTE 2 (2026-10-21): PHASE_DISAGREEMENT/PHRASE_NO_ANCHOR are gone from compute_flags() - the doubt they
        # raised is now UNIFIED_PHASE, which needs real kick/inicio anchors precomputed offline
        # (scripts/product/unified_phase_v1.resolve(), see tests/test_unified_phase_v1.py) and passed through
        # plan["unified_phase"] - compute_flags() cannot detect this from grid+cues alone any more, by design (it
        # is pure/audio-free). Without that precomputed field (as here, a synthetic plan), no flag fires.
        codes = {f["code"] for f in compute_flags(plan(self.cues), self.grid, first_audible_ms=None)}
        self.assertNotIn("PHRASE_NO_ANCHOR", codes)
        self.assertNotIn("PHASE_DISAGREEMENT", codes)

    def test_first_sound_off_a_bar_start_disables_the_rule(self):
        for audible in (ms_of(self.grid, 4, 0), ms_of(self.grid, 3, 0)):  # pulse 3 / pulse 2 of bar 1
            r = evaluate_phrase_rule(self.cues, self.grid, audible)
            self.assertEqual(r["status"], "NO_ANCHOR", audible)
            self.assertIn("inicio de compás", r["reason"])
        d = sync.decide_track(plan(self.cues), self.grid, audible_ms=ms_of(self.grid, 4, 0))
        self.assertFalse(d.get("phrase_aligned"))

    def test_anchor_far_from_the_bar_start_is_not_used(self):
        r = evaluate_phrase_rule(self.cues, self.grid, self.grid[2]["time_ms"] + 200)  # 200 ms after the bar start
        self.assertEqual(r["status"], "NO_ANCHOR")

    def test_inconsistent_cues_are_uncertain_and_not_moved(self):
        mixed = [ms_of(self.grid, 96), ms_of(self.grid, 128 + 1)]  # 24.3 and 40.4
        r = evaluate_phrase_rule(mixed, self.grid, AUDIBLE)
        self.assertEqual(r["status"], "UNCERTAIN")
        self.assertEqual(r["cues"], [])
        d = sync.decide_track(plan(mixed), self.grid, audible_ms=AUDIBLE)
        self.assertFalse(d.get("phrase_aligned"))  # falls back to the plain rule, nothing invented
        # PHRASE_UNCERTAIN is gone from compute_flags() (FRENTE 2, 2026-10-21) - see the comment in
        # test_no_audio_means_no_rule above.
        self.assertNotIn("PHRASE_UNCERTAIN", {f["code"] for f in compute_flags(plan(mixed), self.grid, first_audible_ms=AUDIBLE)})

    def test_never_more_than_three_pulses(self):
        # cues on 24.1 (a bar start, but bar 24 is not a phrase start): the nearest phrase start is 4 pulses away -> uncertain
        far = [ms_of(self.grid, 94), ms_of(self.grid, 126)]
        self.assertEqual(evaluate_phrase_rule(far, self.grid, AUDIBLE)["status"], "UNCERTAIN")
        # +3 is allowed: cues on 24.2 -> 25.1
        near = [ms_of(self.grid, 95), ms_of(self.grid, 127)]
        r = evaluate_phrase_rule(near, self.grid, AUDIBLE)
        self.assertEqual((r["status"], r["shift_beats"]), ("ALIGNED", 3))

    def test_manual_decision_always_beats_the_rule(self):
        d = sync.decide_track(plan(self.cues), self.grid, decision={"phase_offset_beats": 2}, audible_ms=AUDIBLE)
        self.assertEqual(d["status"], "OK")
        self.assertFalse(d.get("phrase_aligned"))
        self.assertEqual([pos(self.grid, c["pqtz_ms"]) for c in sorted(d["cues"], key=lambda c: c["pqtz_ms"])], ["24.3", "32.3", "40.3", "72.3"])

    def test_no_phase_doubt_flags_without_a_precomputed_unified_phase_decision(self):
        # FRENTE 2 (2026-10-21): compute_flags() no longer derives phase/phrase doubts from grid+cues itself (that
        # was PHASE_DISAGREEMENT/SHIFT_AMBIGUOUS's old interaction with evaluate_phrase_rule) - UNIFIED_PHASE only
        # ever fires from a precomputed plan["unified_phase"] (real kick/inicio anchors, computed offline). A
        # synthetic plan with none behaves as "nothing to report" on that front, aligned or not.
        codes = {f["code"] for f in compute_flags(plan(self.cues), self.grid, first_audible_ms=AUDIBLE)}
        self.assertNotIn("PHASE_DISAGREEMENT", codes)
        self.assertNotIn("PHRASE_UNCERTAIN", codes)
        self.assertNotIn("UNIFIED_PHASE", codes)

    def test_no_extra_flag_when_the_track_has_no_phase_doubt(self):
        clean = plan([ms_of(self.grid, 98), ms_of(self.grid, 130), ms_of(self.grid, 162)])  # already 25.1 / 33.1 / 41.1
        self.assertEqual(compute_flags(clean, self.grid, first_audible_ms=None), [])
        # EMPTY_INTRO is gone from compute_flags() (FRENTE 2, 2026-10-21) - folded into UNIFIED_PHASE, which needs
        # a precomputed plan["unified_phase"] to ever fire (see test_no_phase_doubt_flags_... above).
        self.assertEqual(compute_flags(clean, self.grid, first_audible_ms=AUDIBLE), [])

    def test_already_correct_cues_are_not_moved(self):
        r = evaluate_phrase_rule([ms_of(self.grid, 98), ms_of(self.grid, 130)], self.grid, AUDIBLE)
        self.assertEqual((r["status"], r["shift_beats"]), ("ALIGNED", 0))

    def test_grid_starting_on_pulse_one_with_audio_at_the_start(self):
        g = grid_from([round(100 + 500 * i) for i in range(300)], first_bib=1)
        cues = [ms_of(g, 32 + 2), ms_of(g, 64 + 2)]  # pulse 3 of bars 9 and 17
        r = evaluate_phrase_rule(cues, g, 90)  # music starts at the first beat
        self.assertEqual((r["status"], r["anchor_bar"]), ("ALIGNED", 1))
        self.assertTrue(all((c["bar"] - 1) % 8 == 0 for c in r["cues"]))


def golden_plan(t):
    return {"content_id": t["content_id"], "path": "golden.wav", "track": t["name"], "cues": t["cues"]}


def golden_grid(t):
    return grid_from(t["grid_ms"], t["grid_first_beat_in_bar"])


class GoldenCueTests(unittest.TestCase):
    """The user verified 4 tracks by eye in Rekordbox; dreams is the phrase-rule target. Nothing may move them."""

    def test_file_has_the_five_reference_tracks(self):
        self.assertEqual(sorted(t["name"] for t in GOLDEN["tracks"]),
                         sorted(["Gentleman (DJ) - Whispers", "Gentleman (DJ) - Reflections", "Christian Hornbostel - Out of the Matrix",
                                 "Valdovinos - Yellow Flowers", "Azzecca - dreams (Extended Mix)"]))
        dreams = next(t for t in GOLDEN["tracks"] if "dreams" in t["name"])
        self.assertEqual(dreams["expected_bar_pulse"], ["25.1", "41.1", "49.1", "57.1", "65.1", "73.1", "81.1", "97.1", "145.1", "161.1"])

    def test_engine_output_matches_every_golden_track(self):
        for t in GOLDEN["tracks"]:
            grid, p = golden_grid(t), golden_plan(t)
            d = sync.decide_track(p, grid, 0, audible_ms=t["first_audible_ms"])
            self.assertEqual(d["status"], "OK", t["name"])
            got = [pos(grid, c["pqtz_ms"]) for c in sorted(d["cues"], key=lambda c: c["pqtz_ms"])]
            self.assertEqual(got, t["expected_bar_pulse"], t["name"])

    def test_phrase_status_of_each_golden_track_is_stable(self):
        for t in GOLDEN["tracks"]:
            r = evaluate_phrase_rule([c["start_seconds"] * 1000 for c in t["cues"]], golden_grid(t), t["first_audible_ms"])
            self.assertEqual(r["status"], t["expected_phrase_status"], t["name"])

    def test_verified_tracks_are_not_moved_by_the_rule_or_the_snap(self):
        for t in GOLDEN["tracks"]:
            if "dreams" in t["name"]:
                continue
            grid, p = golden_grid(t), golden_plan(t)
            with_rule = sync.decide_track(p, grid, 0, audible_ms=t["first_audible_ms"])
            without = sync.decide_track(p, grid, 0)
            a = sorted(c["pqtz_ms"] for c in with_rule["cues"])
            b = sorted(c["pqtz_ms"] for c in without["cues"])
            self.assertEqual(a, b, t["name"])  # the rule changes nothing on the verified tracks
            self.assertTrue(all(c["beat_in_bar"] == 1 for c in with_rule["cues"]), t["name"])

    def test_dreams_moves_only_because_of_the_rule(self):
        t = next(t for t in GOLDEN["tracks"] if "dreams" in t["name"])
        grid, p = golden_grid(t), golden_plan(t)
        self.assertNotEqual([pos(grid, c["pqtz_ms"]) for c in sorted(sync.decide_track(p, grid, 0)["cues"], key=lambda c: c["pqtz_ms"])], t["expected_bar_pulse"])
        d = sync.decide_track(p, grid, 0, audible_ms=t["first_audible_ms"])
        self.assertTrue(d["phrase_aligned"])
        self.assertEqual(d["constant_shift"], 2)

    def test_a_manual_decision_still_wins_on_a_golden_track(self):
        t = next(t for t in GOLDEN["tracks"] if "dreams" in t["name"])
        grid, p = golden_grid(t), golden_plan(t)
        d = sync.decide_track(p, grid, 0, decision={"phase_offset_beats": 2}, audible_ms=t["first_audible_ms"])
        self.assertEqual({pos(grid, c["pqtz_ms"]).split(".")[1] for c in d["cues"]}, {"3"})


DREAMS_IN_REKORDBOX = [43684, 72775, 87321, 101866, 118230, 130957, 145503, 174594, 261866, 290957]  # read from master.db 2026-09-21


class NoChangeOnDreamsTests(unittest.TestCase):
    """Phase 2 on dreams: the saved decision (phase 2 + cue 5 one bar later) reproduces what Rekordbox already has."""

    def setUp(self):
        self.t = next(t for t in GOLDEN["tracks"] if "dreams" in t["name"])
        self.grid, self.plan = golden_grid(self.t), golden_plan(self.t)

    def ms(self, decision):
        d = sync.decide_track(self.plan, self.grid, 0, decision=decision, audible_ms=self.t["first_audible_ms"])
        self.assertEqual(d["status"], "OK")
        return sorted(c["pqtz_ms"] for c in d["cues"])

    def test_saved_decision_equals_what_rekordbox_has(self):
        saved = {"phase_offset_beats": 2, "global_shift": {"bars": 0, "beats": 0}, "cue_overrides": {"4": {"action": "move", "bars": 1}}}
        self.assertEqual(self.ms(saved), DREAMS_IN_REKORDBOX)  # -> the UI must warn "no mueve ningún cue"

    def test_phase_two_alone_moves_exactly_one_cue(self):
        got = self.ms({"phase_offset_beats": 2})
        self.assertEqual(sum(a != b for a, b in zip(got, DREAMS_IN_REKORDBOX)), 1)
        self.assertEqual(got[4], 116412)

    def test_the_phrase_rule_does_change_every_cue_versus_rekordbox_today(self):
        rule = self.ms(None)
        self.assertTrue(all(a != b for a, b in zip(rule, DREAMS_IN_REKORDBOX)))  # 25.1... instead of 24.3...
        self.assertEqual(len(rule), 10)


# --------------------------------------------------------------------------------------------------------------
# An approval WITHOUT edits must not switch the phrase rule off.
DREAMS_TARGET = ["25.1", "41.1", "49.1", "57.1", "65.1", "73.1", "81.1", "97.1", "145.1", "161.1"]
NO_EDITS = {"status": "approved", "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0}, "cue_overrides": {}}


class _Row:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Tables:
    class DjmdContent(_Row):
        pass

    class DjmdCue(_Row):
        pass

    class ContentCue(_Row):
        pass


class _Query:
    def __init__(self, rows):
        self.rows = rows

    def filter_by(self, **kw):
        return self

    def all(self):
        return list(self.rows)


class _Session:
    """Just enough of a SQLAlchemy session for inspect_track / _write_track. Nothing is ever persisted."""

    def __init__(self, track):
        self.track, self.added = track, []

    def query(self, model):
        return _Query([self.track] if model is _Tables.DjmdContent else [])

    def add(self, obj):
        self.added.append(obj)


class _Db:
    def __init__(self, session):
        self.session, self.ids = session, 0

    def generate_unused_id(self, model, is_28_bit=False):
        self.ids += 1
        return 900000 + self.ids

    def delete(self, obj):
        raise AssertionError("nothing to delete in this simulation")


def _tuples(d):
    return sorted((c["pqtz_ms"], c["color"], c["comment"]) for c in d["cues"])


class ApprovalWithoutEditsKeepsThePhraseRuleTests(unittest.TestCase):
    def setUp(self):
        import audio_probe
        import review_decisions as rd

        self.rd = rd
        self.t = next(t for t in GOLDEN["tracks"] if "dreams" in t["name"])
        self.grid, self.plan = golden_grid(self.t), golden_plan(self.t)
        self.track = _Row(ID=self.t["content_id"], UUID="uuid-dreams", FolderPath="golden.wav", AnalysisDataPath="/fake")
        self.session = _Session(self.track)
        originals = (sync.load_grid, audio_probe.first_audible_ms)
        sync.load_grid = lambda track: (self.grid, None)
        audio_probe.first_audible_ms = lambda path: self.t["first_audible_ms"]

        def restore():
            sync.load_grid, audio_probe.first_audible_ms = originals

        self.addCleanup(restore)

    def bar_pulses(self, d):
        return [pos(self.grid, c["pqtz_ms"]) for c in sorted(d["cues"], key=lambda c: c["pqtz_ms"])]

    # ---- what counts as a manual decision
    def test_only_real_edits_are_manual(self):
        he = self.rd.has_edits
        self.assertFalse(he(None))
        self.assertFalse(he({}))
        self.assertFalse(he(NO_EDITS))
        self.assertFalse(he({"status": "corrected", "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0}, "cue_overrides": {}}))
        self.assertTrue(he({**NO_EDITS, "phase_offset_beats": 2}))  # manual bar anchor
        self.assertTrue(he({**NO_EDITS, "global_shift": {"bars": 1, "beats": 0}}))
        self.assertTrue(he({**NO_EDITS, "global_shift": {"bars": 0, "beats": -2}}))
        self.assertTrue(he({**NO_EDITS, "cue_overrides": {"3": {"action": "move", "bars": 1}}}))
        self.assertTrue(he({**NO_EDITS, "cue_overrides": {"3": {"action": "delete"}}}))  # a removed cue

    def test_engine_ignores_an_approval_without_edits_and_keeps_the_rule(self):
        d = sync.decide_track(self.plan, self.grid, 0, decision=NO_EDITS, audible_ms=self.t["first_audible_ms"])
        self.assertTrue(d["phrase_aligned"])
        self.assertEqual(self.bar_pulses(d), DREAMS_TARGET)

    def test_real_edits_still_beat_the_rule(self):
        for decision, pulse in (({**NO_EDITS, "phase_offset_beats": 2}, "3"), ({**NO_EDITS, "status": "corrected", "phase_offset_beats": 1}, "2")):
            d = sync.decide_track(self.plan, self.grid, 0, decision=decision, audible_ms=self.t["first_audible_ms"])
            self.assertFalse(d.get("phrase_aligned"))
            self.assertEqual({p.split(".")[1] for p in self.bar_pulses(d)}, {pulse})
        moved = sync.decide_track(self.plan, self.grid, 0, decision={**NO_EDITS, "cue_overrides": {"0": {"action": "delete"}}}, audible_ms=self.t["first_audible_ms"])
        self.assertFalse(moved.get("phrase_aligned"))
        self.assertEqual(len(moved["cues"]), 9)

    def test_an_approval_without_edits_equals_the_automatic_proposal_on_every_golden_track(self):
        for t in GOLDEN["tracks"]:
            grid, p = golden_grid(t), golden_plan(t)
            auto = sync.decide_track(p, grid, 0, audible_ms=t["first_audible_ms"])
            approved = sync.decide_track(p, grid, 0, decision=NO_EDITS, audible_ms=t["first_audible_ms"])
            self.assertEqual(_tuples(auto), _tuples(approved), t["name"])
            self.assertEqual(auto.get("phrase_aligned"), approved.get("phrase_aligned"), t["name"])

    def test_phase_table_still_answers_what_each_phase_would_give(self):
        import review_api as api

        table = api._phase_table(self.plan, self.grid, 0, {}, bp.Locator(self.grid))
        for k in range(4):
            self.assertEqual({c["pulse"] for c in table[str(k)]["cues"]}, {k + 1})  # pure phase, not the rule
        forced = sync.decide_track(self.plan, self.grid, 0, decision={"phase_offset_beats": 0}, audible_ms=self.t["first_audible_ms"], force_manual=True)
        self.assertFalse(forced.get("phrase_aligned"))

    # ---- restore + approve + preview + write, all through the same function
    def _flow(self, tmp):
        key, fp = self.t["content_id"], self.rd.fingerprint(self.plan, self.grid)
        self.rd.save_decision(key, self.plan, fp, {"status": "corrected", "phase_offset_beats": 2, "cue_overrides": {"4": {"action": "move", "bars": 1}}}, Path(tmp))
        self.rd.restore_proposal(key, self.plan, fp, Path(tmp))  # "Restaurar propuesta": edits gone, back to the automatic proposal
        self.rd.save_decision(key, self.plan, fp, {"status": "approved"}, Path(tmp))  # "Aprobar" with no edits
        preview = sync.inspect_track(self.session, _Tables, self.plan, decisions_dir=Path(tmp), decision_override=dict(NO_EDITS))  # UI draft
        write_plan = sync.inspect_track(self.session, _Tables, self.plan, decisions_dir=Path(tmp))  # what run_write() acts on
        return preview, write_plan

    def test_restore_approve_write_gives_the_phrase_positions_on_dreams(self):
        with tempfile.TemporaryDirectory() as tmp:
            preview, write_plan = self._flow(tmp)
            self.assertEqual(self.bar_pulses(write_plan), DREAMS_TARGET)
            self.assertTrue(write_plan["eligible"], write_plan["eligibility_reason"])
            # simulated write: the DjmdCue rows that WOULD be inserted (nothing is persisted anywhere)
            db = _Db(self.session)
            audit = sync._write_track(db, _Tables, write_plan)
            inserted = [r for r in self.session.added if isinstance(r, _Tables.DjmdCue)]
            self.assertEqual(len(inserted), 10)
            self.assertEqual([pos(self.grid, r.InMsec) for r in sorted(inserted, key=lambda r: r.InMsec)], DREAMS_TARGET)
            self.assertTrue(all(r.InFrame == round(r.InMsec * 150 / 1000) for r in inserted))
            self.assertEqual(sorted(r.Comment for r in inserted), sorted(f"PHA {c['state_bits']}" for c in self.t["cues"]))
            self.assertFalse(audit["unchanged"])

    def test_preview_and_write_plan_are_the_same(self):
        with tempfile.TemporaryDirectory() as tmp:
            preview, write_plan = self._flow(tmp)
            self.assertEqual(_tuples(preview), _tuples(write_plan))
            self.assertEqual(preview["state_hash"], write_plan["state_hash"])  # the preview the user saw IS the state that gets written
            self.assertEqual(preview["eligible"], write_plan["eligible"])
            self.assertTrue(preview.get("phrase_aligned") and write_plan.get("phrase_aligned"))

    def test_saved_pending_or_approved_never_differ_when_there_are_no_edits(self):
        with tempfile.TemporaryDirectory() as tmp:
            key, fp = self.t["content_id"], self.rd.fingerprint(self.plan, self.grid)
            self.rd.restore_proposal(key, self.plan, fp, Path(tmp))
            pending = sync.inspect_track(self.session, _Tables, self.plan, decisions_dir=Path(tmp))
            self.rd.save_decision(key, self.plan, fp, {"status": "approved"}, Path(tmp))
            approved = sync.inspect_track(self.session, _Tables, self.plan, decisions_dir=Path(tmp))
            self.assertEqual(_tuples(pending), _tuples(approved))
            self.assertFalse(pending["eligible"])  # still needs the user's approval...
            self.assertTrue(approved["eligible"])  # ...which now approves the automatic proposal

    def test_real_edits_in_the_saved_decision_still_win_at_write_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            key, fp = self.t["content_id"], self.rd.fingerprint(self.plan, self.grid)
            self.rd.save_decision(key, self.plan, fp, {"status": "corrected", "phase_offset_beats": 2}, Path(tmp))
            plan_ = sync.inspect_track(self.session, _Tables, self.plan, decisions_dir=Path(tmp))
            self.assertEqual({p.split(".")[1] for p in self.bar_pulses(plan_)}, {"3"})  # the user's manual phase, untouched

    def test_approve_clean_saves_an_approval_without_edits(self):
        text = (WRITERS / "review_api.py").read_text(encoding="utf-8")
        self.assertIn('{"status": "approved"}', text)  # approve-all-without-doubts: automatic proposal, rule included
        self.assertNotIn("phase_offset_beats", text.split("def cmd_decision")[1].split("def cmd_write")[0].split("approve_clean")[1].split("key = str(req.get")[0])

    def test_preview_and_write_share_one_planner(self):
        api_src = (WRITERS / "review_api.py").read_text(encoding="utf-8")
        sync_src = (WRITERS / "rekordbox_sync.py").read_text(encoding="utf-8")
        self.assertIn("sync.inspect_track(db.session, tables, plan, decision_override=override)", api_src)  # preview
        self.assertIn("d = inspect_track(db.session, tables, plan, probe=True)", sync_src)  # run_write
        self.assertEqual(sync_src.count("d = decide_track(plan, grid, 0, decision=eff, audible_ms=audible)"), 1)  # single call site


if __name__ == "__main__":
    unittest.main()
