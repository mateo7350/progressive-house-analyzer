"""DESIGN/SIMULATION ONLY (2026-10-16) - picks which of the 2 possible circle-of-fifths phase alignments (6 arcs of
2 adjacent positions each) puts its 6 "cut" boundaries on the LEAST-used positions in the real library, using the
per-quadrature winning roots sim_harmonic_compat_color_v1.py already computed (read-only, no new computation).
"""
import json
from pathlib import Path
from collections import Counter

OUT_DIR = Path(r"C:\progressive-house-analyzer\output\harmonic_compat_color_sim_v1")

CIRCLE_OF_FIFTHS_PC_ORDER = [(0 + 7 * i) % 12 for i in range(12)]
PC_TO_CIRCLE_POS = {pc: i for i, pc in enumerate(CIRCLE_OF_FIFTHS_PC_ORDER)}
NOTE_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
CIRCLE_NAMES = [NOTE_NAMES[pc] for pc in CIRCLE_OF_FIFTHS_PC_ORDER]

PHASE_A_ARCS = [(0, 1), (2, 3), (4, 5), (6, 7), (8, 9), (10, 11)]  # user's proposed mapping (Do/Sol, Re/La, ...)
PHASE_B_ARCS = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 0)]  # shifted by one position

PHASE_A_CUTS = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 0)]
PHASE_B_CUTS = [(0, 1), (2, 3), (4, 5), (6, 7), (8, 9), (10, 11)]


def main():
    all_results = json.loads((OUT_DIR / "_all_results.json").read_text(encoding="utf-8"))
    position_counts = Counter()
    for track in all_results:
        for q in track["per_quadrature"]:
            if q["vocal"] or q["winner_root_pc"] is None:
                continue
            pos = PC_TO_CIRCLE_POS[q["winner_root_pc"]]
            position_counts[pos] += 1

    print("Circle-of-fifths position usage (non-neutral, non-voice quadratures only), real data:")
    for i, name in enumerate(CIRCLE_NAMES):
        print(f"  {name:4s} (pos {i:2d}): {position_counts.get(i, 0)}")

    def cut_mass(cuts):
        return sum(position_counts.get(a, 0) + position_counts.get(b, 0) for a, b in cuts)

    mass_a = cut_mass(PHASE_A_CUTS)
    mass_b = cut_mass(PHASE_B_CUTS)
    print(f"\nPhase A (user's proposed Do/Sol,Re/La,Mi/Si,Fa#/Reb,Lab/Mib,Sib/Fa) - cut-boundary usage mass: {mass_a}")
    print(f"Phase B (shifted by one) - cut-boundary usage mass: {mass_b}")
    print(f"\nRecommendation: {'Phase A (as proposed)' if mass_a <= mass_b else 'Phase B (shift by one)'} puts cuts on the sparser positions.")

    total = sum(position_counts.values())
    print(f"\ntotal non-neutral non-voice quadratures: {total}")


if __name__ == "__main__":
    main()
