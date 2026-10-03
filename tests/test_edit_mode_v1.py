"""Review "Editar cuadraturas" (2026-10-03).

1. Moving the whole grid by N pulses: the frontend (frontend/src/prepare/editModeLogic.ts, compiled and run with
   node) builds a draft decision; the REAL backend rule (rekordbox_sync.decide_track) must then put every movable cue
   exactly N pulses from where it was, ties at 2 pulses included, and leave pinned cues where they are.
2. The read-only quadrature view (quadrature_view.py / vocal_questions.quadrature_states).

Synthetic grids plus the real Rekordbox grids of tests/golden_cues_v1.json. Nothing here reads or writes master.db.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

import bar_positions as bp  # noqa: E402
import quadrature_view as qv  # noqa: E402
import rekordbox_sync as sync  # noqa: E402
import vocal_questions as vq  # noqa: E402

FRONTEND = ROOT / "frontend"
TSC = FRONTEND / "node_modules" / ".bin" / ("tsc.cmd" if sys.platform == "win32" else "tsc")
NODE = shutil.which("node")
GOLDEN = json.loads((ROOT / "tests" / "golden_cues_v1.json").read_text(encoding="utf-8"))
SHIFTS = (-13, -9, -8, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6, 7, 8, 11, 16)

RUNNER = """
const fs = require('fs')
const { shiftGridDraft } = require(process.argv[2])
const cases = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'))
const out = cases.map((c) => {
  const r = shiftGridDraft(c.draft, { after: c.after, grid: c.grid }, c.n)
  return r && { draft: r.draft, exact: r.exact, positions: [...r.positions], pinned: r.pinned }
})
fs.writeFileSync(process.argv[4], JSON.stringify(out))
"""


def make_grid(bpm=124.0, beats=700, first_bib=1, start_ms=120.0, drift=0.0):
    out, t = [], start_ms
    for i in range(beats):
        out.append({"beat_index": i, "beat_in_bar": (first_bib - 1 + i) % 4 + 1, "tempo_x100": 12400, "time_ms": int(round(t))})
        t += 60000.0 / (bpm + drift * i)
    return out


def plan_at(grid, indexes, late_ms=9.0):
    return {"content_id": "1", "path": "x.wav", "track": "T",
            "cues": [{"start_seconds": (grid[i]["time_ms"] + late_ms) / 1000, "state_bits": "101", "color_label": "X"} for i in indexes]}


def draft_of(phase=0, bars=0, beats=0, overrides=None):
    return {"status": "pending", "phase_offset_beats": phase, "global_shift": {"bars": bars, "beats": beats}, "cue_overrides": overrides or {}}


def positions(decided, loc):
    return {c["source_index"]: loc.nearest_index(c["pqtz_ms"]) for c in decided["cues"]}


def after_rows(decided, loc):
    """The fields of the preview's ``after`` rows the frontend uses (review_api._cue_rows + _with_bar_pulse)."""
    return [{"index": c["source_index"], "ms": c["pqtz_ms"], "simple_ms": c["simple_ms"], "absolutePulse": loc.nearest_index(c["pqtz_ms"]) + 1}
            for c in decided["cues"]]


@unittest.skipUnless(NODE and TSC.is_file(), "node / frontend tsc not available")
class GridShiftAgainstBackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="pha_edit_mode_")
        res = subprocess.run([str(TSC), "src/prepare/editModeLogic.ts", "--outDir", cls.tmp, "--module", "commonjs", "--target", "es2020",
                              "--esModuleInterop", "--skipLibCheck", "--ignoreConfig"], cwd=FRONTEND, capture_output=True, text=True,
                             shell=sys.platform == "win32")
        found = list(Path(cls.tmp).rglob("editModeLogic.js"))
        if not found:
            raise unittest.SkipTest(f"could not compile editModeLogic.ts: {res.stdout[-400:]}{res.stderr[-400:]}")
        cls.module = found[0]
        (Path(cls.tmp) / "runner.cjs").write_text(RUNNER, encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_cases(self, scenarios):
        """scenarios: (name, plan, grid, base draft, audible_ms). Returns one record per (scenario, N)."""
        cases, meta = [], []
        for name, plan, grid, base, audible in scenarios:
            loc = bp.Locator(grid)
            before = sync.decide_track(plan, grid, 0, decision=base, audible_ms=audible)
            self.assertTrue(before["cues"], f"{name}: the baseline has no cues ({before['reasons']})")
            wire_grid = [[b["time_ms"], b["beat_in_bar"]] for b in grid]
            for n in SHIFTS:
                cases.append({"draft": base, "after": after_rows(before, loc), "grid": wire_grid, "n": n})
                meta.append((name, plan, grid, base, audible, n, positions(before, loc)))
        src, dst = Path(self.tmp) / "cases.json", Path(self.tmp) / "out.json"
        src.write_text(json.dumps(cases), encoding="utf-8")
        subprocess.run([NODE, str(Path(self.tmp) / "runner.cjs"), str(self.module), str(src), str(dst)], check=True)
        results = json.loads(dst.read_text(encoding="utf-8"))
        out = []
        for (name, plan, grid, base, audible, n, was), res in zip(meta, results):
            rec = {"name": name, "n": n, "was": was, "res": res, "now": None, "status": None}
            if res is not None:
                d = sync.decide_track(plan, grid, 0, decision=res["draft"], audible_ms=audible)
                rec["now"], rec["status"], rec["reasons"] = positions(d, bp.Locator(grid)), d["status"], d["reasons"]
            out.append(rec)
        return out

    def assert_exact(self, records, min_exact_share=1.0):
        exact = 0
        for r in records:
            label = f"{r['name']} N={r['n']}"
            if r["res"] is None:
                continue
            pinned = set(r["res"]["pinned"])
            # 1. what the frontend shows while dragging IS what the backend answers
            self.assertEqual({int(k): v for k, v in r["res"]["positions"]}, {k: v for k, v in r["now"].items() if k not in pinned}, label)
            # 2. cues fixed by hand never move with the grid
            for i in pinned:
                self.assertEqual(r["now"][i], r["was"][i], f"{label}: pinned cue {i} moved")
            if r["res"]["exact"]:
                exact += 1
                # 3. every other cue moved exactly N pulses
                for i, at in r["was"].items():
                    if i not in pinned:
                        self.assertEqual(r["now"][i] - at, r["n"], f"{label}: cue {i}")
        answered = [r for r in records if r["res"] is not None]
        self.assertTrue(answered)
        self.assertGreaterEqual(exact / len(answered), min_exact_share, f"exact {exact} of {len(answered)}")
        return exact, len(answered)

    def test_every_cue_moves_exactly_n_pulses_from_a_corrected_decision(self):
        grid = make_grid()
        cues = (64, 96, 160, 224, 320, 352)
        scenarios = [(f"phase{p} bars{b} beats{s}", plan_at(grid, cues), grid, draft_of(p, b, s), None)
                     for p, b, s in ((1, 0, 0), (2, 1, 0), (3, -1, 1), (0, 2, -2), (1, 0, 3), (0, 0, 1))]
        self.assertEqual(self.assert_exact(self.run_cases(scenarios)), (len(scenarios) * len(SHIFTS),) * 2)

    def test_from_the_automatic_proposal_without_any_correction(self):
        """Before any edit the cues come from the automatic rule (not from phase/shift): the shift must still be exact."""
        scenarios = []
        for first_bib in (1, 2, 3, 4):
            grid = make_grid(first_bib=first_bib)
            for off in (0, 1, 3):  # the analysis sits 0 / 1 / 3 pulses from the Rekordbox bar start
                scenarios.append((f"auto bib{first_bib} off{off}", plan_at(grid, [i + off for i in (64, 96, 160, 224)]), grid, draft_of(), None))
            scenarios.append((f"approved bib{first_bib}", plan_at(grid, (64, 96, 160)), grid, {**draft_of(), "status": "approved"}, None))
        self.assert_exact(self.run_cases(scenarios))

    def test_ties_at_two_pulses(self):
        """Every cue exactly 2 pulses from two bar starts: millisecond rounding of the grid decides the tie, cue by cue."""
        scenarios = []
        for bpm in (120.0, 124.0, 126.5, 128.0):
            grid = make_grid(bpm=bpm)
            tie = [i + 2 for i in (64, 96, 160, 224, 320)]
            for late in (-9.0, 0.0, 9.0):
                scenarios.append((f"tie auto {bpm} {late}", plan_at(grid, tie, late), grid, draft_of(), None))
                scenarios.append((f"tie phase1 {bpm} {late}", plan_at(grid, tie, late), grid, draft_of(1), None))
                scenarios.append((f"tie beats2 {bpm} {late}", plan_at(grid, tie, late), grid, draft_of(0, 0, 2), None))
                scenarios.append((f"tie phase2 bars1 {bpm} {late}", plan_at(grid, tie, late), grid, draft_of(2, 1, 0), None))
        self.assert_exact(self.run_cases(scenarios))

    def test_tempo_drift_and_mixed_cues(self):
        """A grid whose tempo changes, and cues that do not all sit on the same pulse of the bar."""
        grid = make_grid(drift=0.004)
        scenarios = [("drift phase1", plan_at(grid, (64, 96, 160, 224)), grid, draft_of(1), None),
                     ("drift auto", plan_at(grid, (65, 97, 161, 225)), grid, draft_of(), None),
                     ("mixed 0/1", plan_at(grid, (64, 97, 160, 225)), grid, draft_of(1), None),
                     ("mixed 0/3", plan_at(grid, (64, 99, 160, 227)), grid, draft_of(0, 1, 0), None)]
        self.assert_exact(self.run_cases(scenarios))

    def test_pinned_moved_and_removed_cues(self):
        grid = make_grid()
        cues = (64, 96, 160, 224, 320)
        pin_ms = float(grid[130]["time_ms"])
        scenarios = [("pin", plan_at(grid, cues), grid, draft_of(1, 0, 0, {"2": {"action": "pin", "ms": pin_ms}}), None),
                     ("pin only", plan_at(grid, cues), grid, draft_of(0, 0, 0, {"1": {"action": "pin", "ms": pin_ms}}), None),
                     ("move", plan_at(grid, cues), grid, draft_of(0, 0, 0, {"1": {"action": "move", "bars": 2}}), None),
                     ("delete", plan_at(grid, cues), grid, draft_of(2, 0, 0, {"0": {"action": "delete"}, "3": {"action": "move", "bars": -1}}), None)]
        records = self.run_cases(scenarios)
        self.assert_exact(records)
        for r in records:
            if r["name"].startswith("pin") and r["res"] is not None:
                idx = 2 if r["name"] == "pin" else 1
                self.assertEqual(r["res"]["pinned"], [idx])
                self.assertEqual(r["now"][idx], 130)  # exactly where it was fixed, whatever N
                self.assertEqual(r["res"]["draft"]["cue_overrides"], r_base_overrides(scenarios, r["name"]))

    def test_real_rekordbox_grids(self):
        """The real grids and cues of the golden file, from the automatic proposal (phrase rule included) and from a
        corrected decision."""
        scenarios = []
        for t in GOLDEN["tracks"]:
            grid = [{"beat_index": i, "beat_in_bar": (t["grid_first_beat_in_bar"] - 1 + i) % 4 + 1, "tempo_x100": 12400, "time_ms": ms} for i, ms in enumerate(t["grid_ms"])]
            plan = {"content_id": t["content_id"], "path": "x.wav", "track": t["name"],
                    "cues": [{"start_seconds": c["start_seconds"], "state_bits": c["state_bits"], "color_label": "X"} for c in t["cues"]]}
            scenarios.append((f"{t['name']} auto", plan, grid, draft_of(), t.get("first_audible_ms")))
            scenarios.append((f"{t['name']} phase2", plan, grid, draft_of(2), t.get("first_audible_ms")))
            scenarios.append((f"{t['name']} beats1 bars-1", plan, grid, draft_of(0, -1, 1), t.get("first_audible_ms")))
        exact, answered = self.assert_exact(self.run_cases(scenarios))
        self.assertGreater(answered, 0)

    def test_out_of_grid_is_refused_not_guessed(self):
        grid = make_grid(beats=120)
        records = self.run_cases([("edge", plan_at(grid, (8, 40, 104)), grid, draft_of(1), None)])
        for r in records:
            if r["n"] in (-13, 16):  # the first cue would leave the grid at the start, or the last one at the end
                self.assertIsNone(r["res"], f"N={r['n']}")
        self.assert_exact(records)


def r_base_overrides(scenarios, name):
    return next(s[3]["cue_overrides"] for s in scenarios if s[0] == name)


class QuadratureViewTests(unittest.TestCase):
    def setUp(self):
        self.grid = make_grid()
        self.loc = bp.Locator(self.grid)
        self.rows = [{"quadrature": q + 1, "start_seconds": (self.grid[32 * q]["time_ms"] + 9) / 1000, "end_seconds": (self.grid[32 * (q + 1)]["time_ms"] + 9) / 1000,
                      "state_bits": bits} for q, bits in enumerate(("000", "001", "101", "101", "111", "001"))]

    def label(self, bits, scheme):
        return f"{scheme}:{bits}"

    def test_blocks_follow_the_decided_cues(self):
        plan = plan_at(self.grid, (32, 64, 128, 160))
        for decision, shift in ((draft_of(), 0), (draft_of(1), 1), (draft_of(3, 1, 0), 3)):
            d = sync.decide_track(plan, self.grid, 0, decision=decision)
            view = qv.place_quadratures(self.rows, d["cues"], self.loc, decision["cue_overrides"], self.label)
            self.assertEqual([v["absolutePulse"] for v in view], [32 * q + shift + 1 for q in range(6)], decision)
            self.assertEqual([v["startMs"] for v in view][1:], [v["endMs"] for v in view][:-1])  # contiguous
            self.assertEqual([v["stateBits"] for v in view], [r["state_bits"] for r in self.rows])
            self.assertEqual(view[2]["colorLabel"], "HVR:101")
            cue_at = {self.loc.nearest_index(c["pqtz_ms"]) + 1 for c in d["cues"]}
            self.assertTrue(cue_at <= {v["absolutePulse"] for v in view})  # every cue sits on a block start

    def test_a_cue_moved_or_fixed_by_hand_does_not_drag_its_blocks(self):
        plan = plan_at(self.grid, (32, 64, 128, 160))
        ov = {"1": {"action": "move", "bars": 2}, "2": {"action": "pin", "ms": float(self.grid[140]["time_ms"])}}
        d = sync.decide_track(plan, self.grid, 0, decision=draft_of(1, 0, 0, ov))
        view = qv.place_quadratures(self.rows, d["cues"], self.loc, ov, self.label)
        self.assertEqual([v["absolutePulse"] for v in view], [32 * q + 2 for q in range(6)])

    def test_no_cues_no_grid(self):
        self.assertEqual([v["absolutePulse"] for v in qv.place_quadratures(self.rows, [], self.loc)], [32 * q + 1 for q in range(6)])
        self.assertEqual(qv.place_quadratures(self.rows, [], bp.Locator([])), [])

    def test_palette_is_the_canonical_table_of_each_scheme(self):
        for scheme in ("HVR", "MVR"):
            pal = qv.palette(scheme, vq.dry.label)
            self.assertEqual([p["bits"] for p in pal], [f"{n:03b}" for n in range(8)])
            self.assertEqual(len({p["colorLabel"] for p in pal}), 8)
            for p in pal:
                self.assertEqual(p["colorLabel"], sync.canonical_label(p["bits"], scheme))
        self.assertEqual(qv.KIND_OF_BIT, {"HVR": (None, "vocal", "rhythm"), "MVR": ("melody", "vocal", "rhythm")})


sys.path.insert(0, str(ROOT / "tests"))
from test_preguntas_v1 import OFF, ON, TempAnswers, make_ctx  # noqa: E402


class QuadratureStatesTests(TempAnswers):
    """vocal_questions.quadrature_states(): the state of every quadrature the blocks are coloured with."""

    def assert_same_as_the_cues(self, ctx):
        rows = vq.quadrature_states(ctx)
        self.assertEqual(vq.dry.project(rows), vq.effective_state(ctx)["cues"])  # the very bits the cues come from
        return [r["state_bits"] for r in rows]

    def test_without_answers_it_is_the_analysis(self):
        self.assertEqual(self.assert_same_as_the_cues(make_ctx(melody_bars=[OFF, ON, ON, OFF, OFF])), ["001", "101", "101", "001", "001"])
        self.assertEqual(self.assert_same_as_the_cues(make_ctx(rhythm=[0, 1, 1, 1, 0])), ["100", "101", "101", "101", "100"])  # H/V/R track

    def test_a_picked_colour_saved_as_answers_gives_exactly_that_state(self):
        """What "Editar cuadraturas" sends for a colour (one answer per bit, colorPickSteps) lands on that quadrature."""
        ctx = make_ctx(melody_bars=[OFF, ON, ON, OFF, OFF])
        for kind, answer in (("melody", "no"), ("vocal", "si"), ("rhythm", "no")):  # quadrature 3: 101 -> 010
            vq.save_answer(ctx, 3, answer, kind=kind)
        self.assertEqual(self.assert_same_as_the_cues(ctx)[2], "010")
        self.assertEqual(vq.dry.label("010", "MVR"), "PINK")

    def test_without_melody_only_voice_and_rhythm_are_answered(self):
        hvr = make_ctx()
        vq.save_answer(hvr, 2, "si")  # voice only: harmony cannot be answered
        vq.save_answer(hvr, 2, "no", kind="rhythm")
        self.assertEqual(self.assert_same_as_the_cues(hvr), ["101", "110", "101", "101", "101"])

    def test_two_equal_neighbours_are_one_section_without_a_cue(self):
        ctx = make_ctx(melody_bars=[OFF, ON, OFF, OFF, OFF])
        before = vq.effective_state(ctx)["cues"]
        vq.save_answer(ctx, 2, "no", kind="melody")  # quadrature 2 now equals its neighbours
        self.assertEqual(len({r["state_bits"] for r in vq.quadrature_states(ctx)}), 1)
        self.assertLess(len(vq.effective_state(ctx)["cues"]), len(before))


if __name__ == "__main__":
    unittest.main()
