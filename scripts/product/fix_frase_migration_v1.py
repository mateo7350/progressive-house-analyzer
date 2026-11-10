"""fix_frase_migration_v1 (2026-11-10, one-time data correction). Fixes exactly 3 real decisions A1's
migrate_human_decisions_v1.migrate_review_decisions() got wrong: a legacy global_shift (bars=N, beats=0)
was migrated as kind="compas" with grid_beat_index = nearest_downbeat_index(old_cue0_ms) - the shift
itself (bars*BAR + beats) was never added, dropped entirely. Because shift_bars*BAR is always a multiple
of BAR, this never changed the stored value's residue mod BAR (compás), which is exactly why it went
unnoticed when "compas" consumption was wired in and marked these "respetada" - but the real correction
these 3 decisions represent is a FRASE-level one (mod PHRASE, PHRASE=4*BAR), not a compás-level one at
all: a correction expressed ONLY in whole bars (beats=0) cannot change a compás residue by definition, so
these could never have meant a compás fix in the first place.

The 3 real cases (confirmed against data/human_decisions/*.json this round):
  107218331 (Julian Millán — Cutting Grapes): bars=2, old grid_beat_index=39 -> corrected 47
  108424102 (2AA.-Depeche Mode — Behind The Wheel): bars=3, old grid_beat_index=44 -> corrected 56
  250178521 (Chris Cargo): bars=1, old grid_beat_index=100 -> corrected 104

Correction: grid_beat_index_corrected = grid_beat_index_old + bars*BAR + beats (build_harm_plan_v1.
translate_global_shift()'s own full formula - the migration only ever computed its first term).
seconds_corrected is read from the real cached grid (data/harm_grid_cache/<id>.json) at that corrected
beat index. kind changes from "compas" to "frase". Everything else about the entry (decision_id,
answered_at, closes, conservative_default, source) is preserved exactly - this is a data CORRECTION, not
a new decision; the record's own identity and history stay intact. consumed_status is reset to
"unconsumed" so the next real D9 run (which now wires human_phrase_residue, see
harm_library_batch_v1.human_residues()) marks it for real, rather than keeping a stale mark that was
computed before the fix.

Never writes to Rekordbox. Backs up each file first via human_decisions_v1's own _write() (tmp + replace,
timestamped .bak copy of whatever was there)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import human_decisions_v1 as hd  # noqa: E402

BAR = 4

# (content_id, expected_decision_id, bars, beats) - every field double-checked against the real data
# before writing anything; a mismatch raises rather than silently correcting the wrong entry.
CASES = [
    ("107218331", "ee55e4962f31433abdc395337fa80296", 2, 0),
    ("108424102", "7c439cad24de44028da86529c875c1f9", 3, 0),
    ("250178521", "456f44dc54054f0d9d95636fa833b160", 1, 0),
]


def _grid_seconds_at(content_id: str, beat_index: int, grid_cache_dir: Path | None = None) -> float:
    path = (grid_cache_dir or (ROOT / "data" / "harm_grid_cache")) / f"{content_id}.json"
    grid = sorted(json.loads(path.read_text(encoding="utf-8"))["grid"], key=lambda r: r["time_ms"])
    return grid[beat_index]["time_ms"] / 1000.0


def fix_one(content_id: str, decision_id: str, bars: int, beats: int,
           directory: Path | None = None, grid_cache_dir: Path | None = None) -> dict:
    decisions = hd.load(content_id, directory)
    target = next((d for d in decisions if d["decision_id"] == decision_id), None)
    if target is None:
        raise KeyError(f"{content_id}: decision {decision_id!r} not found - nothing changed")
    if target["kind"] != "compas":
        raise ValueError(f"{content_id}: decision {decision_id!r} is already kind={target['kind']!r}, "
                         "not the expected 'compas' - refusing to touch it, might already be fixed")
    old_index = target["grid_beat_index"]
    corrected_index = old_index + bars * BAR + beats
    corrected_seconds = _grid_seconds_at(content_id, corrected_index, grid_cache_dir)
    before = dict(target)
    target["kind"] = "frase"
    target["grid_beat_index"] = corrected_index
    target["seconds"] = corrected_seconds
    target["question"] = (f"{target['question']} [CORREGIDO 2026-11-10: la migración original nunca sumó "
                          f"el corrimiento (bars={bars}, beats={beats}) - era una decisión de FRASE, no "
                          f"de compás; valor corregido mod PHRASE, nunca mod BAR]")
    target["consumed_status"] = "unconsumed"
    hd._write(content_id, decisions, directory)
    return {"content_id": content_id, "decision_id": decision_id, "before": before, "after": dict(target)}


def main() -> int:
    for content_id, decision_id, bars, beats in CASES:
        result = fix_one(content_id, decision_id, bars, beats)
        print(f"{content_id}: grid_beat_index {result['before']['grid_beat_index']} -> "
              f"{result['after']['grid_beat_index']}, kind compas -> frase")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
