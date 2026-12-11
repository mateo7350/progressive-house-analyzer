"""Section hot cues: whose pad is it, and the snapshot that remembers it. Pure + fake adapter; the real-database
checks live in test_harm_write_real_run_v1."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import rekordbox_adapter_v1 as ra  # noqa: E402
import section_hotcues_v1 as shc  # noqa: E402


def _cue(pad="C", id="10", uuid="u10", in_ms=1000, cti=14, comment="Main"):
    return {"id": id, "uuid": uuid, "kind": shc.PAD_KIND[pad], "in_ms": in_ms, "color_table_index": cti,
            "comment": comment}


class PadTableTests(unittest.TestCase):
    def test_five_fixed_pads_and_kind_four_is_skipped(self):
        self.assertEqual([shc.PAD_KIND[p] for p in shc.PADS], [1, 2, 3, 5, 6])

    def test_the_eight_memory_colours_map_to_eight_different_hot_colours(self):
        self.assertEqual(sorted(shc.HOT_COLOR_BY_MEMORY_COLOR), list(range(8)))
        self.assertEqual(len(set(shc.HOT_COLOR_BY_MEMORY_COLOR.values())), 8)


def _rows(*pairs):
    """(start_seconds, state_bits) quadratures."""
    return [{"start_seconds": s, "state_bits": b} for s, b in pairs]


# green from the start, voice at 32.25 s, orange at 64.25 s, neutral at 96.25 s, aqua at 128.25 s
ROWS = _rows((0.25, "000"), (32.25, "010"), (64.25, "200"), (96.25, "000"), (128.25, "400"))
GREEN, PINK, ORANGE, AQUA = (shc.HOT_COLOR_BY_MEMORY_COLOR[c] for c in (4, 0, 2, 5))


class ColourTests(unittest.TestCase):
    def _colour(self, seconds, rows=ROWS):
        got = shc.plan_pads_on_grid(_marks(buildup_main=seconds), _grid(), rows)
        return got["pads"]["C"]["color_table_index"]

    def test_the_colour_of_the_quadrature_it_falls_in_with_no_memory_cue_near(self):
        self.assertEqual(self._colour(80.25), ORANGE)  # half way through the orange stretch

    def test_on_the_boundary_it_takes_the_colour_of_the_quadrature_that_starts_there(self):
        self.assertEqual((self._colour(62.25), self._colour(64.25)), (PINK, ORANGE))
        self.assertEqual(self._colour(64.25, _rows((0.25, "000"), (64.2504, "200"))), ORANGE)  # ms rounding

    def test_voice_is_pink_and_neutral_is_green(self):
        self.assertEqual((self._colour(40.25), self._colour(100.25)), (PINK, GREEN))

    def test_before_the_first_quadrature_the_first_one_counts(self):
        self.assertEqual(self._colour(10.25, _rows((32.25, "400"), (64.25, "200"))), AQUA)


class ClassifyPadsTests(unittest.TestCase):
    def _state(self, live, snap):
        return shc.classify_pads(live, snap)["C"]["state"]

    def test_empty_pad(self):
        self.assertEqual(self._state([], None), shc.LIBRE)

    def test_exactly_what_pha_wrote(self):
        self.assertEqual(self._state([_cue()], [_cue()]), shc.PHA)

    def test_a_hot_cue_pha_never_wrote_is_foreign_even_with_the_same_text_place_and_colour(self):
        self.assertEqual(self._state([_cue()], None), shc.AJENO)
        self.assertEqual(self._state([_cue(id="99", uuid="u99")], [_cue()]), shc.AJENO)

    def test_pha_row_moved_recoloured_or_renamed(self):
        for edit in (_cue(in_ms=2000), _cue(cti=45), _cue(comment="mio")):
            self.assertEqual(self._state([edit], [_cue()]), shc.PHA_EDITADO)

    def test_pha_row_deleted_by_hand(self):
        self.assertEqual(self._state([], [_cue()]), shc.PHA_BORRADO)

    def test_pads_beyond_e_are_ignored(self):
        live = [{**_cue(), "kind": 7}]
        self.assertTrue(all(v["state"] == shc.LIBRE for v in shc.classify_pads(live, None).values()))


def _grid(beats=400, ms_per_beat=500, offset=250):
    return [{"beat_in_bar": i % 4 + 1, "time_ms": offset + i * ms_per_beat} for i in range(beats)]


def _marks(**answers):
    """tipo=seconds for a mark, tipo=None for "no_existe"; tipos left out are unanswered."""
    return {t: ({"answer": "no_existe", "seconds": 0.0} if v is None else {"answer": "marcado", "seconds": v})
            for t, v in answers.items()}


class PlanPadsTests(unittest.TestCase):
    def _plan(self, decisions):
        return shc.plan_pads_on_grid(decisions, _grid(), ROWS)

    def test_the_four_marks_give_all_five_pads_with_the_track_start_as_the_intro(self):
        got = self._plan(_marks(intro_buildup=32.25, buildup_main=64.25, main_builddown=96.25, builddown_outro=128.25))
        self.assertEqual(got["status"], "ok")
        self.assertEqual({p: (v["section"], v["in_ms"], v["color_table_index"], v["comment"]) for p, v in got["pads"].items()},
                         {"A": ("Intro", 250, GREEN, "Intro"), "B": ("Build Up", 32250, PINK, "Build Up"),
                          "C": ("Main", 64250, ORANGE, "Main"), "D": ("Build Down", 96250, GREEN, "Build Down"),
                          "E": ("Outro", 128250, AQUA, "Outro")})

    def test_a_mark_goes_to_the_nearest_bar_one_not_to_the_phrase_grid(self):
        # bars start at 0.25 + 2n s; 34.4 s is 0.15 s past the bar at 34.25 s, which is one bar off the 8-bar grid
        got = self._plan(_marks(intro_buildup=34.4))
        self.assertEqual(got["pads"]["B"]["in_ms"], 34250)

    def test_only_marked_sections_get_a_pad(self):
        self.assertEqual(list(self._plan(_marks(intro_buildup=None, buildup_main=64.25))["pads"]), ["C"])
        got = self._plan(_marks(intro_buildup=32.25, buildup_main=64.25, main_builddown=None, builddown_outro=128.25))
        self.assertEqual(list(got["pads"]), ["A", "B", "C", "E"])

    def test_no_intro_pad_without_the_intro_mark_or_with_a_transition_still_unanswered(self):
        self.assertEqual(list(self._plan(_marks(intro_buildup=32.25, buildup_main=64.25))["pads"]), ["B", "C"])
        got = self._plan(_marks(intro_buildup=None, buildup_main=64.25, main_builddown=96.25, builddown_outro=128.25))
        self.assertEqual(list(got["pads"]), ["C", "D", "E"])

    def test_marks_out_of_order_give_no_pads_at_all(self):
        got = self._plan(_marks(intro_buildup=96.25, buildup_main=64.25))
        self.assertEqual(got, {"status": "orden_inconsistente", "pads": {}})

    def test_no_marks(self):
        self.assertEqual(self._plan(_marks(intro_buildup=None))["status"], "sin_marcas")


class PadActionsTests(unittest.TestCase):
    WANT = {"C": {"kind": 3, "section": "Main", "in_ms": 1000, "color_table_index": 14, "comment": "Main"}}

    def test_only_an_empty_pad_or_phas_own_is_written(self):
        self.assertEqual(len(shc.pad_actions(self.WANT, [], None)["insert"]), 1)
        foreign = shc.pad_actions(self.WANT, [_cue()], None)
        self.assertEqual((foreign["insert"], foreign["delete"], foreign["keep"]), ([], [], []))
        self.assertEqual(foreign["conflicts"][0]["state"], shc.AJENO)

    def test_a_pad_nobody_wants_is_emptied_only_when_it_is_exactly_phas(self):
        self.assertEqual(shc.pad_actions({}, [_cue()], [_cue()])["delete"], [_cue()])
        for live in ([_cue(in_ms=5)], [_cue(id="9", uuid="u9")]):
            got = shc.pad_actions({}, live, [_cue()])
            self.assertEqual((got["delete"], got["conflicts"]), ([], []))


class ManualEditTests(unittest.TestCase):
    def test_moved_replaced_or_deleted_is_an_edit_and_a_foreign_pad_is_not(self):
        for live in ([], [_cue(in_ms=5)], [_cue(id="9", uuid="u9")]):
            self.assertEqual(len(shc.manual_edits(live, [_cue()])), 1)
        self.assertEqual(shc.manual_edits([_cue()], [_cue()]), [])
        self.assertEqual(shc.manual_edits([_cue()], None), [])

    def test_a_deleted_hot_cue_is_never_put_back(self):
        want = {"C": {"kind": 3, "section": "Main", "in_ms": 2000, "color_table_index": 14, "comment": "Main"}}
        got = shc.pad_actions(want, [], [_cue()])
        self.assertEqual((got["insert"], got["keep"]), ([], [_cue()]))

    def test_the_memory_cue_detector_reports_it(self):
        adapter = ra.FakeRekordboxAdapter()
        with tempfile.TemporaryDirectory() as tmp:
            ra.save_write_snapshot("1", [], Path(tmp), hot_cues=[_cue()])
            got = ra.detect_manual_edit("1", adapter, Path(tmp))
            self.assertEqual((got["manual_edit"], got["reason"]), (True, "hot_cue_edited"))
            adapter.seed_hot_cues("1", [_cue()])
            self.assertFalse(ra.detect_manual_edit("1", adapter, Path(tmp))["manual_edit"])


class SnapshotKeepsHotCuesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def _hot(self):
        return ra.load_write_snapshot("1", self.dir).get("hot_cues")

    def test_a_memory_only_write_does_not_forget_the_hot_cues(self):
        ra.save_write_snapshot("1", [], self.dir, hot_cues=[_cue()])
        ra.save_write_snapshot("1", [{"in_ms": 5, "color": 1, "comment": "PHA 100"}], self.dir)
        self.assertEqual(self._hot(), [_cue()])

    def test_an_empty_list_means_pha_owns_none(self):
        ra.save_write_snapshot("1", [], self.dir, hot_cues=[_cue()])
        ra.save_write_snapshot("1", [], self.dir, hot_cues=[])
        self.assertEqual(self._hot(), [])

    def test_a_snapshot_that_never_had_hot_cues_stays_as_before(self):
        ra.save_write_snapshot("1", [], self.dir)
        self.assertNotIn("hot_cues", ra.load_write_snapshot("1", self.dir))


class RemarkRequestTests(unittest.TestCase):
    """Marks whose position was lost: invisible to the pads, and the track asks for them until redone."""

    def test_flagged_marks_stop_counting_until_every_one_is_marked_again(self):
        import human_decisions_v1 as hd
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            record = lambda tipo, s: hd.record("1", "seccion", 0, s, 0, "q", "marcado", tipo=tipo, directory=d)
            record("intro_buildup", 30.0)
            record("buildup_main", 60.0)
            self.assertIsNone(hd.sections_to_remark("1", d))
            self.assertEqual(hd.request_section_remark("1", "volvé a marcar", d), 2)
            self.assertEqual(set(hd.section_decisions("1", d).values()), {None})
            self.assertEqual(len(hd.load("1", d, include_revoked=True)), 2)
            record("intro_buildup", 32.0)
            self.assertEqual(hd.sections_to_remark("1", d), "volvé a marcar")
            record("buildup_main", 64.0)
            self.assertIsNone(hd.sections_to_remark("1", d))
            self.assertEqual(hd.request_section_remark("2", "x", d), 0)


if __name__ == "__main__":
    unittest.main()
