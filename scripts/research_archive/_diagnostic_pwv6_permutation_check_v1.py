"""Read-only diagnostic: test all 6 permutations of the 3 raw PWV6 byte
channels against the visual hierarchy seen in the real Rekordbox reference
screenshot (blue dominant/base, orange thinner, white thinnest cap).

Does NOT touch any ANLZ/DB6 file, does NOT change the product renderer or
palette, does NOT re-export data. Reads the already-exported JSON
(frontend/public/rekordbox-data/*.json) and generates throwaway diagnostic
PNGs only, replicating the same nested-opaque-envelope geometry and color
choice as the current CDJOverview.tsx 3-band renderer (blue/orange/white,
baseline-anchored, drawn low-role first, then mid-role, then high-role).

ch0/ch1/ch2 = the three raw byte channels in on-disk order (what our export
script currently labels low/mid/high, i.e. the ABC identity permutation).
This script does not assume that labeling is correct - it tests all 6
ways of assigning {ch0,ch1,ch2} to the {blue,orange,white} draw roles.
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "output" / "pwv6_permutation_diagnostic_v1"
OUT_DIR.mkdir(parents=True, exist_ok=True)

TRACKS = ["running_in_circles", "escape_velocity"]

PERMUTATIONS = {
    "ABC": (0, 1, 2),  # blue=ch0, orange=ch1, white=ch2 (current renderer assumption)
    "ACB": (0, 2, 1),
    "BAC": (1, 0, 2),
    "BCA": (1, 2, 0),
    "CAB": (2, 0, 1),
    "CBA": (2, 1, 0),
}

GAIN = 2.2
BLUE = "#0a53ff"
ORANGE = "#ff8c00"
WHITE = "#ffffff"


def load_channels(track_id):
    payload = json.loads((ROOT / "frontend" / "public" / "rekordbox-data" / f"{track_id}.json").read_text(encoding="utf-8"))
    p = payload["overview_3band_preview"]
    return np.array(p["low"], dtype=float), np.array(p["mid"], dtype=float), np.array(p["high"], dtype=float)


def nested_fill(ax, blue_vals, orange_vals, white_vals, gain=GAIN):
    x = np.arange(len(blue_vals))
    b = np.minimum(1.0, (blue_vals / 255.0) * gain)
    o = np.minimum(1.0, (orange_vals / 255.0) * gain)
    w = np.minimum(1.0, (white_vals / 255.0) * gain)
    ax.fill_between(x, 0, b, color=BLUE, linewidth=0)
    ax.fill_between(x, 0, o, color=ORANGE, linewidth=0)
    ax.fill_between(x, 0, w, color=WHITE, linewidth=0)
    ax.set_facecolor("#050607")
    ax.set_xlim(0, len(blue_vals))
    ax.set_ylim(0, 1)
    ax.set_xticks([])
    ax.set_yticks([])


def dominance_fraction(blue_vals, orange_vals, white_vals):
    n = len(blue_vals)
    blue_is_max = np.sum((blue_vals >= orange_vals) & (blue_vals >= white_vals)) / n
    return float(blue_is_max)


def main():
    summary_lines = []
    for track_id in TRACKS:
        ch0, ch1, ch2 = load_channels(track_id)
        channels = [ch0, ch1, ch2]

        fig, axes = plt.subplots(len(PERMUTATIONS), 1, figsize=(12, 2.2 * len(PERMUTATIONS)))
        fig.patch.set_facecolor("#050607")
        for ax, (name, (bi, oi, wi)) in zip(axes, PERMUTATIONS.items()):
            blue_vals, orange_vals, white_vals = channels[bi], channels[oi], channels[wi]
            nested_fill(ax, blue_vals, orange_vals, white_vals)
            frac = dominance_fraction(blue_vals, orange_vals, white_vals)
            ax.set_title(f"{name}  (blue=ch{bi}, orange=ch{oi}, white=ch{wi})  blue-is-max={frac:.1%}", color="#cccccc", fontsize=10, loc="left")
            summary_lines.append(f"{track_id} {name}: blue-is-max fraction = {frac:.3f}")

        fig.tight_layout()
        out_path = OUT_DIR / f"{track_id}_permutations.png"
        fig.savefig(out_path, dpi=110, facecolor="#050607")
        plt.close(fig)
        print(f"wrote {out_path}")

    (OUT_DIR / "summary.txt").write_text("\n".join(summary_lines), encoding="utf-8")
    print("\n".join(summary_lines))


if __name__ == "__main__":
    main()
