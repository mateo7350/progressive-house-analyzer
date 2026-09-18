"""Subprocess worker: run the existing frozen stem-separation pipeline
(htdemucs_ft Bass + MDX23C DrumSep Kick) on one bass-quality track.

This does not modify audio_separator, the cached checkpoints, or any
frozen src/ component. It reuses exactly the pattern already used in
scripts/complete_continuous_evidence_rezident_poc_v1.py: same
Separator(...) construction, same model_file_dir locations (already
cached locally, "new_models": False), same output-name parsing. No new
model download occurs - if the cached checkpoints are missing this will
fail loudly rather than fetch anything.

Invoked under .venv-vocal-separation (has audio_separator 0.47.0 +
CUDA torch); the rest of the bass-quality diagnostic runs under the root
.venv (librosa only) because the two dependency sets are not installed
together in any single tracked venv in this repo - the same situation
already handled for Anchor V2 in
scripts/_bass_quality_anchor_worker_v1.py.

Args: <audio_path> <drums_out_dir> <demucs_out_dir> <result_json_path>
Always writes result_json_path, never raises past this file.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DRUM_MODELS = ROOT / "output" / "rhythmic_layers_bakeoff1" / "models"
DEMUCS_MODELS = ROOT / "output" / "layer_drumsep_probe" / "models"
DRUM_STEM_NAMES = ("kick", "snare", "hh", "ride", "crash", "toms")


def main():
    audio_path, drums_out, demucs_out, result_path = sys.argv[1:5]
    drums_out = Path(drums_out)
    demucs_out = Path(demucs_out)
    result_path = Path(result_path)
    drums_out.mkdir(parents=True, exist_ok=True)
    demucs_out.mkdir(parents=True, exist_ok=True)

    try:
        if not (DRUM_MODELS / "MDX23C-DrumSep-aufr33-jarredou.ckpt").is_file():
            raise RuntimeError(f"cached DrumSep checkpoint missing at {DRUM_MODELS}; refusing to download")
        if not any(DEMUCS_MODELS.glob("*.th")):
            raise RuntimeError(f"cached htdemucs_ft checkpoints missing at {DEMUCS_MODELS}; refusing to download")

        from audio_separator.separator import Separator

        drum_sep = Separator(
            log_level=30,
            model_file_dir=str(DRUM_MODELS),
            output_dir=str(drums_out),
            output_format="WAV",
            sample_rate=44100,
            mdxc_params={"segment_size": 256, "override_model_segment_size": False, "batch_size": 1, "overlap": None, "pitch_shift": 0},
        )
        drum_sep.load_model("MDX23C-DrumSep-aufr33-jarredou.ckpt")
        drum_paths_raw = drum_sep.separate(str(audio_path))
        drum_paths = {
            Path(p).stem.split("_(")[1].split(")_")[0]: str(Path(p) if Path(p).is_absolute() else drums_out / Path(p))
            for p in drum_paths_raw
        }
        if "kick" not in drum_paths:
            raise RuntimeError(f"no kick output from DrumSep: {sorted(drum_paths)}")

        demucs_sep = Separator(
            log_level=30,
            model_file_dir=str(DEMUCS_MODELS),
            output_dir=str(demucs_out),
            output_format="WAV",
            sample_rate=44100,
            mdxc_params={"segment_size": 256, "override_model_segment_size": False, "batch_size": 1, "overlap": None, "pitch_shift": 0},
        )
        demucs_sep.load_model("htdemucs_ft.yaml")
        demucs_paths_raw = demucs_sep.separate(str(audio_path))
        demucs_paths = {
            Path(p).stem.split("_(")[1].split(")_")[0].lower(): str(Path(p) if Path(p).is_absolute() else demucs_out / Path(p))
            for p in demucs_paths_raw
        }
        if "bass" not in demucs_paths:
            raise RuntimeError(f"no bass output from htdemucs_ft: {sorted(demucs_paths)}")

        payload = {"ok": True, "kick_path": drum_paths["kick"], "bass_path": demucs_paths["bass"]}
    except Exception as error:  # noqa: BLE001 - worker boundary must always report, never raise
        payload = {"ok": False, "error": f"{type(error).__name__}: {error}"}

    result_path.write_text(json.dumps(payload), encoding="utf-8")


if __name__ == "__main__":
    main()
