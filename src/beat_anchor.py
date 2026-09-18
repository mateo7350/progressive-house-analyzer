"""Beat This Anchor V2: global phase refinement over the frozen LF lattice."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np


BEAT_THIS_VERSION = "1.1.0"
BEAT_THIS_CHECKPOINT = "final0"
BEAT_THIS_CHECKPOINT_SHA256 = "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331"
ACTIVATION_FRAME_RATE_HZ = 50.0
BLOCK_SECONDS = 30.0
TRIM_FRACTION = 0.10


def _sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _trimmed_mean(values):
    values = np.sort(np.asarray(values, dtype=float))
    trim_count = int(len(values) * TRIM_FRACTION)
    selected = values[trim_count : len(values) - trim_count] if trim_count else values
    return float(np.mean(selected))


def blockwise_robust(values, times):
    """Frozen median of 10%-trimmed means in 30-second blocks."""
    values = np.asarray(values, dtype=float)
    times = np.asarray(times, dtype=float)
    blocks = []
    for block_index in range(int(times[-1] // BLOCK_SECONDS) + 1):
        selected = values[
            (times >= block_index * BLOCK_SECONDS)
            & (times < (block_index + 1) * BLOCK_SECONDS)
        ]
        if len(selected) >= 8:
            blocks.append(_trimmed_mean(selected))
    return float(np.median(blocks))


def select_frozen_shift(beat_times, period_seconds, beat_probabilities):
    """Apply the validated 50 Hz shift grid and global peak selection."""
    beat_times = np.asarray(beat_times, dtype=float)
    probabilities = np.asarray(beat_probabilities, dtype=float)
    frame_times = np.arange(len(probabilities)) / ACTIVATION_FRAME_RATE_HZ
    shift_step = 1 / ACTIVATION_FRAME_RATE_HZ
    shifts = np.arange(
        -period_seconds / 2,
        period_seconds / 2 + shift_step / 2,
        shift_step,
    )
    valid_beats = beat_times[
        (beat_times > period_seconds)
        & (beat_times < frame_times[-1] - period_seconds)
    ]
    curve = [
        blockwise_robust(
            np.interp(valid_beats + shift, frame_times, probabilities),
            valid_beats + shift,
        )
        for shift in shifts
    ]
    winner = int(np.argmax(curve))
    return float(shifts[winner]), shifts, np.asarray(curve)


def apply_anchor_shift(v1_clock, shift_seconds):
    """Move every V1 timestamp by one constant shift and preserve clock shape."""
    beat_times = np.asarray(v1_clock["beat_times"], dtype=float)
    shifted = beat_times + float(shift_seconds)
    return {
        **v1_clock,
        "anchor_seconds": float(v1_clock["anchor_seconds"] + shift_seconds),
        "beat_times": shifted,
        "beat_count": int(len(shifted)),
        "anchor_method": "beatthis_v2",
        "anchor_shift_seconds": float(shift_seconds),
    }


def _beat_this_probabilities(audio_path, checkpoint_path=None):
    import importlib.metadata

    if importlib.metadata.version("beat-this") != BEAT_THIS_VERSION:
        raise RuntimeError(f"Beat This {BEAT_THIS_VERSION} is required")
    checkpoint = Path(checkpoint_path) if checkpoint_path else Path.home() / ".cache/torch/hub/checkpoints/beat_this-final0.ckpt"
    if not checkpoint.is_file() or _sha256(checkpoint) != BEAT_THIS_CHECKPOINT_SHA256:
        raise RuntimeError("validated Beat This final0 checkpoint is unavailable or has the wrong SHA256")
    import torch
    from beat_this.inference import Audio2Frames
    from beat_this.preprocessing import load_audio

    signal, sample_rate = load_audio(str(Path(audio_path).resolve()))
    model = Audio2Frames(checkpoint_path=BEAT_THIS_CHECKPOINT, device="cpu", float16=False)
    with torch.inference_mode():
        raw_beat_logits, _unused_downbeat_logits = model(signal, sample_rate)
    return torch.sigmoid(raw_beat_logits).cpu().numpy().astype(float)


def refine_anchor(audio_path, v1_clock, activation_provider=None):
    """Return Anchor V2, or the unchanged V1 clock on controlled failure."""
    provider = activation_provider or _beat_this_probabilities
    try:
        probabilities = provider(audio_path)
        shift, shifts, curve = select_frozen_shift(
            v1_clock["beat_times"],
            v1_clock["period_seconds"],
            probabilities,
        )
        result = apply_anchor_shift(v1_clock, shift)
        result["anchor_v2"] = {
            "aggregation": "blockwise_robust",
            "activation": "sigmoid(raw beat logit)",
            "frame_rate_hz": ACTIVATION_FRAME_RATE_HZ,
            "downbeat_activation_used": False,
            "shift_grid_seconds": shifts,
            "aggregation_curve": curve,
        }
        return result
    except (ImportError, ModuleNotFoundError, OSError, RuntimeError, ValueError) as error:
        return {
            **v1_clock,
            "beat_times": np.asarray(v1_clock["beat_times"], dtype=float).copy(),
            "anchor_method": "lf_clock_v1",
            "anchor_shift_seconds": 0.0,
            "anchor_v2_error": f"{type(error).__name__}: {error}",
        }
