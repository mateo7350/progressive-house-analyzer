"""Quality gate (2026-11-13): harm_preview_panel_v1 is the ONE translation from a HARM plan to the shape Review's
"Corregir cues" panel draws. These tests pin its rules with synthetic data (no Rekordbox, no real data):

* afterStatus is a pure relabeling of harm_write_v1.dry_run() - 'OK' only for WOULD_WRITE, NOOP = "ya está al día",
  every REVIEW_* / PENDIENTE status is NOT 'OK' and keeps its reasons;
* ``after`` is exactly what the writer would insert (harm_write_v1._cues_from_projected), bar/pulse from the real grid;
* every panel field is ALWAYS present (explicit null / empty), also for a track with no plan;
* barMs is never invented: bar1Ms comes from the grid's first beat_in_bar == 1."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers", ROOT / "src"):
    sys.path.insert(0, str(p))

import harm_preview_panel_v1 as hpp  # noqa: E402
import harm_write_v1 as hw  # noqa: E402

PANEL_KEYS = {"after", "proposal", "afterStatus", "afterReasons", "afterWarnings", "currentInRekordbox", "vocalBefore", "phases",
              "firstAudible", "analyzerBeat1", "bar1Ms", "grid", "firstAudibleMs", "manualCues", "quadratures", "quadratureInfo", "sections", "phaDecided"}


def grid(n=64, start_ms=500, step_ms=500, first_bib=2):
    """A fixed-tempo PQTZ-like grid whose first beat is NOT a downbeat (so bar1Ms is not simply the first beat)."""
    return [{"time_ms": start_ms + i * step_ms, "beat_in_bar": ((i + first_bib - 1) % 4) + 1} for i in range(n)]


def plan(blocked=False, origin=3):
    return {
        "blocked": blocked, "windows": [], "vocal_meta": {}, "human_vocal_conflicts": [], "harm_review_flags": {}, "harm_compressed": False,
        "unified_phase": {"origin": origin, "production_delta": 0, "bar_status": "confirmado"},
        "projected_cues": [
            {"start_seconds": 2.0, "quadrature": 1, "state_bits": "000", "state_scheme": "HARM", "color": "GREEN"},
            {"start_seconds": 10.0, "quadrature": 2, "state_bits": "300", "state_scheme": "HARM", "color": "YELLOW"},
        ],
        "rows": [{"quadrature": 1, "start_seconds": 2.0, "end_seconds": 10.0, "state_bits": "000"},
                 {"quadrature": 2, "start_seconds": 10.0, "end_seconds": 18.0, "state_bits": "300"}],
    }


class AfterStatusIsTheDryRun(unittest.TestCase):
    def test_ok_only_for_would_write(self):
        self.assertEqual(hpp.after_status({"status": "WOULD_WRITE", "reasons": []}), ("OK", []))

    def test_noop_is_up_to_date_and_not_ok(self):
        status, reasons = hpp.after_status({"status": "NOOP_ALREADY_CURRENT", "reasons": []})
        self.assertEqual(status, "NOOP")
        self.assertNotEqual(status, "OK")
        self.assertIn("al día", reasons[0])

    def test_every_review_or_blocked_status_is_not_ok_and_keeps_its_reason(self):
        for st in ("REVIEW_MANUAL_EDIT_DETECTED", "PENDIENTE_DE_ANALISIS", "REVIEW_SOMETHING_NEW"):
            status, reasons = hpp.after_status({"status": st, "reasons": ["motivo concreto"]})
            self.assertEqual(status, st)
            self.assertNotEqual(status, "OK")
            self.assertEqual(reasons, ["motivo concreto"])

    def test_a_status_without_reasons_still_explains_itself(self):
        status, reasons = hpp.after_status({"status": "REVIEW_X", "reasons": []})
        self.assertNotEqual(status, "OK")
        self.assertTrue(reasons and reasons[0])

    def test_agrees_with_the_real_dry_run_for_each_outcome(self):
        g = grid()
        secs = sorted(b["time_ms"] / 1000 for b in g)
        pl = plan()
        cues = hw.plan_to_cues(pl, secs)
        cases = {
            "WOULD_WRITE": hw.dry_run("1", pl, [], secs),
            "NOOP_ALREADY_CURRENT": hw.dry_run("1", pl, cues, secs),
            "REVIEW_MANUAL_EDIT_DETECTED": hw.dry_run("1", pl, [], secs, manual_edit={"manual_edit": True}),
            "PENDIENTE_DE_ANALISIS": hw.dry_run("1", plan(blocked=True), [], secs),
        }
        for expected_dry_status, report in cases.items():
            self.assertEqual(report["status"], expected_dry_status)
            status, _ = hpp.after_status(report)
            self.assertEqual(status == "OK", expected_dry_status == "WOULD_WRITE", expected_dry_status)


class PanelShape(unittest.TestCase):
    def setUp(self):
        import tempfile
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self._tmp = Path(self._td.name)

    def test_every_field_is_present_with_a_plan(self):
        g = grid()
        panel = hpp.build_panel(content_id="1", plan=plan(), grid=g, live_cues=[], write_report={"status": "WOULD_WRITE", "reasons": []}, decisions_dir=self._tmp)
        self.assertEqual(set(panel), PANEL_KEYS)

    def test_every_field_is_present_without_a_plan(self):
        panel = hpp.build_panel(content_id="1", plan=None, grid=None, live_cues=[], write_report=None, decisions_dir=self._tmp)
        self.assertEqual(set(panel), PANEL_KEYS)
        self.assertEqual((panel["after"], panel["proposal"], panel["grid"], panel["currentInRekordbox"]), ([], [], [], []))
        self.assertIsNone(panel["firstAudible"])
        self.assertIsNone(panel["bar1Ms"])
        self.assertNotEqual(panel["afterStatus"], "OK")

    def test_after_is_exactly_what_the_writer_would_insert(self):
        g = grid()
        pl = plan()
        panel = hpp.build_panel(content_id="1", plan=pl, grid=g, live_cues=[], write_report={"status": "WOULD_WRITE", "reasons": []})
        written = hw.plan_to_cues(pl, sorted(b["time_ms"] / 1000 for b in g))
        self.assertEqual([(c["ms"], c["cue"], c["color"]) for c in panel["after"]], [(w["in_ms"], w["comment"], w["color"]) for w in written])
        self.assertEqual([c["index"] for c in panel["after"]], [0, 1])
        for c in panel["after"]:
            self.assertIsNotNone(c["bar"])
            self.assertIn(c["pulse"], (1, 2, 3, 4))

    def test_a_blocked_plan_proposes_nothing(self):
        panel = hpp.build_panel(content_id="1", plan=plan(blocked=True), grid=grid(), live_cues=[], write_report={"status": "PENDIENTE_DE_ANALISIS", "reasons": ["x"]})
        self.assertEqual(panel["after"], [])

    def test_current_cues_are_sorted_and_foreign_ones_are_counted(self):
        live = [{"in_ms": 9000, "color": 3, "comment": "PHA 300"}, {"in_ms": 1000, "color": 9, "comment": "my own cue"}, {"in_ms": 2000, "color": 4, "comment": "PHA 000"}]
        panel = hpp.build_panel(content_id="1", plan=plan(), grid=grid(), live_cues=live, write_report={"status": "WOULD_WRITE", "reasons": []})
        self.assertEqual([c["ms"] for c in panel["currentInRekordbox"]], [1000, 2000, 9000])
        self.assertEqual(panel["manualCues"], 1)

    def test_a_hand_edited_pha_comment_counts_as_a_manual_cue(self):
        live = [{"in_ms": 1000, "color": 3, "comment": "PHA algo"}, {"in_ms": 2000, "color": 4, "comment": "PHA 000"}]
        panel = hpp.build_panel(content_id="1", plan=plan(), grid=grid(), live_cues=live, write_report={"status": "WOULD_WRITE", "reasons": []})
        self.assertEqual(panel["manualCues"], 1)

    def test_a_dissenting_section_mark_is_shown_as_a_note_and_never_moved(self):
        pl = plan()
        pl["section_phrase_vote"] = {"status": "majority", "residue": 4, "marks": [], "dissenters": [
            {"tipo": "builddown_outro", "seconds": 192.0, "beat_index": 96, "bars_from_phrase_start": 2, "index": 3,
             "question": "Esta marca está a 2 compases de un inicio de frase, ¿la frase arranca acá?"}]}
        panel = hpp.build_panel(content_id="1", plan=pl, grid=grid(), live_cues=[], write_report={"status": "WOULD_WRITE", "reasons": []})
        notes = [n for n in panel["phaDecided"] if n["kind"] == "marca_seccion_discrepa"]
        self.assertEqual(len(notes), 1)
        self.assertIn("2 compases", notes[0]["text"])
        self.assertIn("No la movimos", notes[0]["text"])

    def test_bars_come_from_the_grid_never_a_fixed_length(self):
        g = grid(first_bib=2)  # first beat is pulse 2: the first real downbeat is the 4th beat of the grid
        panel = hpp.build_panel(content_id="1", plan=plan(origin=3), grid=g, live_cues=[], write_report={"status": "WOULD_WRITE", "reasons": []})
        self.assertEqual(panel["bar1Ms"], g[3]["time_ms"])
        self.assertEqual(panel["firstAudible"]["ms"], g[3]["time_ms"])
        self.assertEqual(panel["firstAudibleMs"], g[3]["time_ms"])
        self.assertEqual(panel["firstAudible"]["bar"], 1)
        self.assertEqual(panel["firstAudible"]["pulse"], 1)
        self.assertEqual(panel["grid"][0], [g[0]["time_ms"], g[0]["beat_in_bar"]])

    def test_a_variable_tempo_grid_is_not_flattened(self):
        g = [{"time_ms": t, "beat_in_bar": b} for t, b in [(0, 1), (400, 2), (900, 3), (1500, 4), (2200, 1), (3000, 2)]]
        panel = hpp.build_panel(content_id="1", plan=plan(origin=4), grid=g, live_cues=[], write_report=None)
        self.assertEqual(panel["firstAudible"]["ms"], 2200)
        self.assertEqual(panel["bar1Ms"], 0)
        self.assertEqual([t for t, _ in panel["grid"]], [0, 400, 900, 1500, 2200, 3000])

    def test_meaningless_fields_are_explicit_null_or_empty(self):
        panel = hpp.build_panel(content_id="1", plan=plan(), grid=grid(), live_cues=[], write_report={"status": "WOULD_WRITE", "reasons": []})
        self.assertIsNone(panel["analyzerBeat1"])
        self.assertEqual(panel["phases"], {})
        self.assertIsNone(panel["vocalBefore"])
        self.assertIsNone(panel["quadratures"])

    def test_quadratures_only_when_asked(self):
        asked = hpp.build_panel(content_id="1", plan=plan(), grid=grid(), live_cues=[], write_report=None, include_quadratures=True)
        self.assertEqual([q["quadrature"] for q in asked["quadratures"]], [1, 2])
        self.assertEqual([q["stateBits"] for q in asked["quadratures"]], ["000", "300"])
        self.assertEqual(asked["quadratureInfo"]["contentId"], "1")
        self.assertLess(asked["quadratures"][0]["absolutePulse"], asked["quadratures"][0]["endPulse"])


if __name__ == "__main__":
    unittest.main()


class SectionsAndPhaDecidedPanel(unittest.TestCase):
    """2026-12-09: the 4 energy-section transitions as answered + the plan's own informational notes."""

    def setUp(self):
        import tempfile
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.dec = Path(self._td.name)

    def test_unmarked_track_has_four_slots_in_the_fixed_order_and_is_not_complete(self):
        panel = hpp.build_panel(content_id="1", plan=plan(), grid=grid(), live_cues=[], write_report=None, decisions_dir=self.dec)
        sec = panel["sections"]
        self.assertEqual([s["tipo"] for s in sec["slots"]], ["intro_buildup", "buildup_main", "main_builddown", "builddown_outro"])
        self.assertTrue(all(s["status"] == "sin_marcar" for s in sec["slots"]))
        self.assertFalse(sec["complete"])
        self.assertEqual(sec["names"], ["Intro", "Build Up", "Main", "Build Down", "Outro"])

    def test_marked_no_existe_and_snapped_positions_are_reported(self):
        import human_decisions_v1 as hd
        hd.record("1", "seccion", 0, 11.0, 0, "q", "marcado", tipo="intro_buildup", directory=self.dec)
        hd.record("1", "seccion", 0, 0.0, 0, "q", "no_existe", tipo="buildup_main", directory=self.dec)
        pl = plan()
        pl["section_plan"] = {"boundaries": [{"tipo": "intro_buildup", "seconds": 11.0, "quadrature": 2, "window_start_seconds": 10.0}],
                              "order_conflict": False, "forced_quadratures": [2]}
        sec = hpp.build_panel(content_id="1", plan=pl, grid=grid(), live_cues=[], write_report=None, decisions_dir=self.dec)["sections"]
        by = {s["tipo"]: s for s in sec["slots"]}
        self.assertEqual(by["intro_buildup"]["status"], "marcado")
        self.assertEqual(by["intro_buildup"]["snappedMs"], 10000)
        self.assertEqual(by["buildup_main"]["status"], "no_existe")
        self.assertEqual(by["main_builddown"]["status"], "sin_marcar")
        self.assertFalse(sec["complete"])

    def test_pha_decided_lists_replaced_voice_cue_notes_deletes_kept_ties_and_compression(self):
        pl = plan()
        pl["human_vocal_replaced"] = [{"answers": [{"start": 144.0, "end": 160.0}], "reason": "criterio anterior a HARM; reemplazada según la muestra escuchada el 7/12."}]
        pl["human_cue_replaced"] = [{"kind": "move_or_pin_not_reconciled", "reason": "Un cue que moviste no se usa."}]
        pl["human_cue_deletes_kept"] = [{"human_time": 100.0, "removed_cue_time": 103.0}]
        pl["harm_review_flags"] = {"nonadjacent_tie": [{"start_seconds": 130.0}, {"start_seconds": 290.0}]}
        pl["harm_compressed"] = True
        kinds = [n["kind"] for n in hpp.build_panel(content_id="1", plan=pl, grid=grid(), live_cues=[], write_report=None, decisions_dir=self.dec)["phaDecided"]]
        self.assertEqual(kinds, ["voz_reemplazada", "cue_reemplazado", "borrado_mantenido", "empate_lejano", "compresion"])

    def test_pha_decided_gives_the_real_reasons(self):
        pl = plan()
        pl["human_vocal_replaced"] = [{"answers": [{"start": 144.0, "end": 160.0}], "reason": "no llega al 30 % de cobertura"}]
        pl["human_cue_replaced"] = [{"kind": "move_or_pin_not_reconciled", "reason": "texto viejo de un plan anterior"}]
        pl["harm_compressed"] = True
        pl["rows"] = [{"state_bits": b} for b in ("100", "100", "200", "300", "100")]
        pl["projected_cues"] = pl.get("projected_cues") or []
        notes = {n["kind"]: n["text"] for n in hpp.build_panel(content_id="1", plan=pl, grid=grid(), live_cues=[], write_report=None, decisions_dir=self.dec)["phaDecided"]}
        self.assertIn("HARM no admite cues fijados a mano", notes["cue_reemplazado"])      # the real reason, never the stored old wording
        self.assertNotIn("texto viejo", notes["cue_reemplazado"])
        self.assertIn("definición oficial", notes["voz_reemplazada"])                       # the 7/12 definition of «voz»
        self.assertIn("4 cambios de color", notes["compresion"])                            # what the compression hid, counted from the rows

    def test_pha_decided_has_the_tie_note_in_plain_words_and_never_asks_anything(self):
        pl = plan()
        pl["harm_review_flags"] = {"nonadjacent_tie": [{"start_seconds": 130.0}]}
        note = hpp.build_panel(content_id="1", plan=pl, grid=grid(), live_cues=[], write_report=None, decisions_dir=self.dec)["phaDecided"][0]["text"]
        self.assertIn("no pudo decidir entre dos colores lejanos", note)
        self.assertIn("Neutro", note)
