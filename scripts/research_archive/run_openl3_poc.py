"""Minimal temporal OpenL3 encoder POC; no classifier, labels, or Layer Map changes."""

from __future__ import annotations

import json
import argparse
from pathlib import Path

import librosa
import numpy as np
import torchopenl3
from torchopenl3.core import load_audio_embedding_model


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "openl3_poc"

# These are the frozen Layer Map MASTER excerpts, in original-master seconds.
TRACKS = {
    "deadly_valentine": {
        "master": ROOT / "audio" / "newaudiosv3" / "Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "start_s": 59.57684255280669,
        "end_s": 119.11600997836949,
    },
    "neurotransmitter": {
        "master": ROOT / "audio" / "newaudiosv3" / "Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3",
        "start_s": 125.375523,
        "end_s": 187.814611,
    },
    "lane8": {
        "master": ROOT / "audio" / "audios4" / "lane_8__jyll___stay_still__a_little_while.mp3",
        "start_s": 76.86823879609852,
        "end_s": 199.74822081366105,
    },
}


def distance_summary(embeddings: np.ndarray) -> dict[str, float | int]:
    unit = embeddings / np.maximum(np.linalg.norm(embeddings, axis=1, keepdims=True), 1e-12)
    consecutive = 1.0 - np.sum(unit[1:] * unit[:-1], axis=1)
    lag = 100  # 10 seconds at the model-default 0.1 s hop; descriptive, not a threshold.
    distant = 1.0 - np.sum(unit[lag:] * unit[:-lag], axis=1)
    return {
        "frames": int(len(embeddings)),
        "consecutive_cosine_distance_mean": float(np.mean(consecutive)),
        "consecutive_cosine_distance_median": float(np.median(consecutive)),
        "consecutive_cosine_distance_p95": float(np.quantile(consecutive, 0.95)),
        "consecutive_cosine_distance_iqr": float(np.quantile(consecutive, 0.75) - np.quantile(consecutive, 0.25)),
        "lag_10s_cosine_distance_mean": float(np.mean(distant)),
        "local_to_10s_distance_ratio": float(np.mean(consecutive) / np.mean(distant)),
    }


def main(track_ids: list[str] | None = None) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # Official OpenL3 audio defaults: music, mel128, 6144-D, 1 s support,
    # center=True and hop_size=0.1 s. Only batch size is the library default.
    model = load_audio_embedding_model("mel128", "music", 6144)
    summaries: dict[str, object] = {
        "model": {
            "implementation": "torchopenl3 1.0.1",
            "weight_url": "https://github.com/torchopenl3/torchopenl3-models/raw/master/torchopenl3_mel128_music_6144.pth.tar",
            "openl3_configuration": {"content_type": "music", "input_repr": "mel128", "embedding_size": 6144},
            "native_window_seconds": 1.0,
            "hop_seconds": 0.1,
            "center": True,
            "note": "Continuous pretrained embeddings only; no classifier, threshold, aggregation, or fusion.",
        },
        "tracks": {},
    }
    selected = TRACKS if track_ids is None else {track_id: TRACKS[track_id] for track_id in track_ids}
    for track_id, spec in selected.items():
        duration = spec["end_s"] - spec["start_s"]
        audio, sr = librosa.load(spec["master"], sr=None, mono=True, offset=spec["start_s"], duration=duration)
        embeddings, relative_timestamps = torchopenl3.get_audio_embedding(
            audio, sr, model=model, input_repr="mel128", content_type="music", embedding_size=6144,
            center=True, hop_size=0.1, batch_size=32, verbose=False,
        )
        array = embeddings.detach().cpu().numpy()[0].astype(np.float32, copy=False)
        timestamps = relative_timestamps.detach().cpu().numpy()[0].astype(np.float64, copy=False) + spec["start_s"]
        np.savez_compressed(OUT / f"{track_id}.npz", timestamps_seconds=timestamps, embeddings=array)
        record = {
            "master": str(spec["master"].relative_to(ROOT)).replace("\\", "/"),
            "sampled_range_seconds": [spec["start_s"], spec["end_s"]],
            "timestamp_semantics": "center of each 1.0 s native support window; first/last support may extend 0.5 s beyond excerpt due to center=True padding",
            "npz": f"{track_id}.npz",
            "statistics": distance_summary(array),
        }
        summaries["tracks"][track_id] = record
    (OUT / "summary.json").write_text(json.dumps(summaries, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--track", choices=sorted(TRACKS), action="append")
    main(parser.parse_args().track)
