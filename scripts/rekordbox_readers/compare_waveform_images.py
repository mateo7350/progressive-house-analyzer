"""Small research helper for comparing a cropped rekordbox waveform with our UI render."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", type=Path, help="Cropped rekordbox screenshot")
    parser.add_argument("candidate", type=Path, help="Analyzer overview PNG")
    parser.add_argument("--output-dir", type=Path, default=Path("output/rekordbox_reference/comparison"))
    args = parser.parse_args()

    reference = Image.open(args.reference).convert("RGB")
    candidate = Image.open(args.candidate).convert("RGB")
    if reference.size != candidate.size:
        reference = reference.resize(candidate.size, Image.Resampling.NEAREST)

    reference_values = np.asarray(reference, dtype=np.float32)
    candidate_values = np.asarray(candidate, dtype=np.float32)
    difference = np.abs(reference_values - candidate_values)
    metrics = {
        "width": candidate.width,
        "height": candidate.height,
        "mean_absolute_error": float(np.mean(difference)),
        "root_mean_square_error": float(np.sqrt(np.mean(np.square(difference)))),
        "pixels_with_large_difference_fraction": float(np.mean(np.max(difference, axis=2) >= 48)),
        "alignment": "reference resized to candidate dimensions with nearest-neighbor sampling",
    }

    args.output_dir.mkdir(parents=True, exist_ok=True)
    ImageChops.difference(reference, candidate).save(args.output_dir / "difference.png")
    (args.output_dir / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
