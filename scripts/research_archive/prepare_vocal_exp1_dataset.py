"""Create frozen audio-only lattices and manifest for Vocal Experiment 1."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.audio_loader import load_audio
from src.beat_anchor import apply_anchor_shift, select_frozen_shift
from src.beat_clock import build_frozen_lf_lattice

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "audio/audios4"
OUT = ROOT / "output/layer_vocal_exp1"
LATTICES = OUT / "lattices"
ACTIVATIONS = OUT / "anchor_activations"
ROLES = {
    "John Moblack - Sofia (Ewan Rill Remix).wav": "INSTRUMENTAL",
    "Yashar - One Step Closer.wav": "INSTRUMENTAL",
    "Will DeKeizer - Dixieland.mp3": "INSTRUMENTAL",
    "Maze 28 - Quantum Touch.mp3": "VOCAL_ESPORADICA",
    "M.O.S. & Michael Simon - Without You (Quivver Extended Remix).wav": "VOCAL_ESPORADICA",
    "always__tinlicker_extended_mix_.mp3": "VOCAL_ESPORADICA",
    "The Chemicals Brothers - The Pills Won't Help You Now (Juani Ramirez Edit).wav": "VOCAL_CLARA",
    "your_call__hernan_cattaneo___mercurio_remix_.mp3": "VOCAL_CLARA",
    "lane_8__jyll___stay_still__a_little_while.mp3": "VOCAL_CLARA",
}
HISTORICAL = {
    "always__tinlicker_extended_mix_.mp3": {"duplicate_paths": ["audio/newvalidation2/always__tinlicker_extended_mix_.mp3"], "prior_tasks": ["Beat1/downbeat Holdout2", "Anchor refinement/conditional/Beat This studies", "Beat1 structural sampling/autopsy"]},
    "your_call__hernan_cattaneo___mercurio_remix_.mp3": {"duplicate_paths": ["audio/anchor_holdout3/your_call__hernan_cattaneo___mercurio_remix_.mp3"], "prior_tasks": ["Anchor Holdout3"]},
}


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""): h.update(block)
    return h.hexdigest()


def main():
    LATTICES.mkdir(parents=True, exist_ok=True)
    records = []
    for path in sorted(SOURCE.iterdir()):
        if not path.is_file(): continue
        audio, sr = load_audio(path)
        v1 = build_frozen_lf_lattice(audio, sr)
        probabilities = np.load(ACTIVATIONS / f"{path.stem}.npy")
        shift, _, _ = select_frozen_shift(v1["beat_times"], v1["period_seconds"], probabilities)
        clock = apply_anchor_shift(v1, shift)
        lattice = {
            "track": path.name, "version": "LF Clock V1 → Anchor V2",
            "bpm": clock["bpm"], "period_seconds": clock["period_seconds"],
            "anchor_seconds": clock["anchor_seconds"], "anchor_v2_shift_seconds": shift,
            "beat_times": [float(x) for x in clock["beat_times"]],
        }
        lattice_path = LATTICES / f"{path.stem}.json"
        lattice_path.write_text(json.dumps(lattice, indent=2) + "\n", encoding="utf-8")
        hist = HISTORICAL.get(path.name, {"duplicate_paths": [], "prior_tasks": []})
        records.append({
            "track": path.name, "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "user_supplied_role": ROLES[path.name], "audio_sha256": sha(path),
            "duration_seconds": len(audio) / sr, "beat_count": len(clock["beat_times"]),
            "lattice_version": lattice["version"], "lattice_path": str(lattice_path.relative_to(ROOT)).replace("\\", "/"),
            "lattice_sha256": sha(lattice_path), "historical_duplicate": bool(hist["duplicate_paths"]),
            **hist, "prior_vocal_development_or_evaluation": False, "vocal_eligible": True,
        })
    manifest = {
        "experiment": "VOCAL EXPERIMENT 1 — HUMAN-LABELED DATASET",
        "status": "PRE_ANNOTATION_FROZEN",
        "annotation_version": "v1", "semantic_target": "VOCAL_RELEVANT_FOR_MIXING",
        "track_count": len(records), "eligible_track_count": sum(x["vocal_eligible"] for x in records),
        "roles_are_selection_metadata_not_temporal_ground_truth": True,
        "detector_inference_run": False,
        "tracks": records,
        "frozen_baseline": {
            "model": "BS-RoFormer-Viperx-1297", "checkpoint": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
            "checkpoint_sha256": "5b84f37e8d444c8cb30c79d77f613a41c05868ff9c9ac6c7049c00aefae115aa",
            "raw_features": ["vocal_rms_loudness_proxy", "vocal_to_mixture_energy_ratio", "vocal_to_instrumental_energy_ratio"],
            "threshold": None, "smoothing": None,
        },
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"tracks": len(records), "eligible": manifest["eligible_track_count"]}, indent=2))


if __name__ == "__main__": main()
