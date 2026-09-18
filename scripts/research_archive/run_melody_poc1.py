"""Development-only adapters for Melody POC 1.

Runs one frozen upstream checkpoint at a time and preserves its native temporal
matrix.  This is descriptive evidence, not a LEAD detector or product code.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
DEEP_REPO = ROOT / "experiments/third_party/ismir2017-deepsalience"
SEG_REPO = ROOT / "experiments/third_party/melodic-segnet"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def summaries(matrix: np.ndarray, times: np.ndarray) -> dict:
    values = np.asarray(matrix, dtype=np.float64)
    top = np.max(values, axis=0)
    sorted_values = np.sort(values, axis=0)
    second = sorted_values[-2]
    totals = np.sum(values, axis=0) + 1e-12
    probabilities = values / totals
    concentration = np.sum(probabilities * probabilities, axis=0)
    pitch_index = np.argmax(values, axis=0).astype(float)
    motion = np.abs(np.diff(pitch_index, prepend=pitch_index[0]))
    return {
        "frames": int(values.shape[1]),
        "pitch_bins": int(values.shape[0]),
        "start_time": float(times[0]),
        "end_time": float(times[-1]),
        "frame_step_median_seconds": float(np.median(np.diff(times))),
        "peak_salience_mean": float(np.mean(top)),
        "peak_salience_median": float(np.median(top)),
        "peak_salience_p90": float(np.quantile(top, 0.90)),
        "salience_concentration_mean": float(np.mean(concentration)),
        "effective_pitch_count_mean": float(np.mean(1.0 / (concentration + 1e-12))),
        "dominance_ratio_mean": float(np.mean(top / (second + 1e-12))),
        "dominant_pitch_motion_bins_median": float(np.median(motion)),
        "dominant_pitch_motion_bins_p90": float(np.quantile(motion, 0.90)),
        "dominant_pitch_stability_fraction": float(np.mean(motion <= 2.0)),
    }


def run_deep_salience(audio: Path, output: Path) -> None:
    import librosa
    import tensorflow as tf

    sr = 22050
    hop = 256
    bins_per_octave = 60
    bins = 360
    fmin = 32.7
    harmonics = [0.5, 1, 2, 3, 4, 5]
    y, _ = librosa.load(audio, sr=sr, mono=True)
    cqts = [
        librosa.cqt(y, sr=sr, hop_length=hop, fmin=fmin * h,
                    n_bins=bins, bins_per_octave=bins_per_octave)
        for h in harmonics
    ]
    width = min(x.shape[1] for x in cqts)
    hcqt = np.asarray([x[:, :width] for x in cqts])
    hcqt = ((1.0 / 80.0) * librosa.amplitude_to_db(np.abs(hcqt), ref=np.max)) + 1.0
    x = hcqt.transpose(1, 2, 0)[None].astype(np.float32)

    inputs = tf.keras.Input(shape=(None, None, 6))
    z = tf.keras.layers.BatchNormalization()(inputs)
    z = tf.keras.layers.Conv2D(128, (5, 5), padding="same", activation="relu", name="bendy1")(z)
    z = tf.keras.layers.BatchNormalization()(z)
    z = tf.keras.layers.Conv2D(64, (5, 5), padding="same", activation="relu", name="bendy2")(z)
    z = tf.keras.layers.BatchNormalization()(z)
    z = tf.keras.layers.Conv2D(64, (3, 3), padding="same", activation="relu", name="smoothy1")(z)
    z = tf.keras.layers.BatchNormalization()(z)
    z = tf.keras.layers.Conv2D(64, (3, 3), padding="same", activation="relu", name="smoothy2")(z)
    z = tf.keras.layers.BatchNormalization()(z)
    z = tf.keras.layers.Conv2D(8, (70, 3), padding="same", activation="relu", name="distribute")(z)
    z = tf.keras.layers.BatchNormalization()(z)
    z = tf.keras.layers.Conv2D(1, (1, 1), padding="same", activation="sigmoid", name="squishy")(z)
    model = tf.keras.Model(inputs, tf.keras.layers.Lambda(lambda v: tf.squeeze(v, axis=3))(z))
    checkpoint = DEEP_REPO / "predict/weights/melody1.h5"
    model.load_weights(checkpoint)
    chunks = []
    for start in range(0, x.shape[2], 2000):
        chunks.append(model.predict(x[:, :, start:start + 2000, :], verbose=0)[0])
    raw = np.hstack(chunks).astype(np.float32)
    times = librosa.frames_to_time(np.arange(raw.shape[1]), sr=sr, hop_length=hop)
    freqs = librosa.cqt_frequencies(bins, fmin=fmin, bins_per_octave=bins_per_octave)
    np.savez_compressed(output, salience=raw, times=times, frequencies=freqs)
    metadata = summaries(raw, times)
    metadata.update({"model": "Deep Salience melody1", "checkpoint_sha256": sha256(checkpoint)})
    output.with_suffix(".json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def run_melodic_segnet(audio: Path, output: Path) -> None:
    import types
    import scipy.signal
    import torch

    np.float = float  # upstream NumPy compatibility, local process only
    if not hasattr(scipy.signal, "blackmanharris"):
        scipy.signal.blackmanharris = scipy.signal.windows.blackmanharris
    # Upstream imports pandas only for the optional ground-truth CSV path. The
    # POC performs inference only, so avoid installing that unused dependency.
    if "pandas" not in sys.modules:
        sys.modules["pandas"] = types.ModuleType("pandas")
    sys.path.insert(0, str(SEG_REPO))
    from MSnet.cfp import cfp_process
    from MSnet.model import MSnet_melody

    data, frequencies, times = cfp_process(str(audio), model_type="melody", sr=44100, hop=256)
    checkpoint = SEG_REPO / "MSnet/pretrain_model/MSnet_melody"
    net = MSnet_melody().eval()
    state = torch.load(checkpoint, map_location="cpu", weights_only=False)
    net.load_state_dict(state)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    net.to(device)
    matrices = []
    bottlenecks = []
    with torch.no_grad():
        for start in range(0, data.shape[-1], 5120):
            batch = torch.from_numpy(data[:, :, start:start + 5120][None]).float().to(device)
            prediction, bottleneck = net(batch)
            matrices.append(prediction[0, 0].cpu().numpy())
            bottlenecks.append(bottleneck[0, 0].cpu().numpy())
    raw = np.concatenate(matrices, axis=1).astype(np.float32)
    bottleneck = np.concatenate(bottlenecks, axis=1).astype(np.float32)
    times = np.asarray(times[:raw.shape[1]], dtype=np.float64)
    frequencies = np.asarray(frequencies, dtype=np.float64)
    melody_existence = 1.0 - raw[0]
    np.savez_compressed(output, class_probability=raw, bottleneck=bottleneck,
                        melody_existence=melody_existence, times=times,
                        frequencies=frequencies)
    # The single bottom-map class is concatenated before the 400 decoded pitch
    # classes. Upstream sets frequency index 0 to 0 Hz when decoding, therefore
    # class 0 is the published no-melody/unvoiced class.
    metadata = summaries(raw[1:], times)
    metadata.update({
        "model": "Melodic SegNet melody",
        "checkpoint_sha256": sha256(checkpoint),
        "device": str(device),
        "native_cli_exposes_probability": False,
        "adapter_preserves_forward_softmax": True,
        "melody_existence_mean": float(np.mean(melody_existence)),
        "melody_existence_median": float(np.median(melody_existence)),
        "melody_existence_p10": float(np.quantile(melody_existence, 0.10)),
        "melody_existence_p90": float(np.quantile(melody_existence, 0.90)),
        "explicit_binary_melody_existence_probability": True,
        "note": "Class 0 is upstream's 0-Hz/no-melody class; melody existence is exactly 1-P(class 0). The native CLI discards this probability when saving F0 argmax.",
    })
    output.with_suffix(".json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=("deep-salience", "melodic-segnet"))
    parser.add_argument("audio", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    if args.model == "deep-salience":
        run_deep_salience(args.audio, args.output)
    else:
        run_melodic_segnet(args.audio, args.output)
    runtime = time.perf_counter() - started
    meta_path = args.output.with_suffix(".json")
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))
    metadata["runtime_seconds"] = runtime
    metadata["audio_sha256"] = sha256(args.audio)
    meta_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
