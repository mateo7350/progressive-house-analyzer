"""Descriptive-only macro timeline for the supplied Hernán Cattáneo live WAV.

No beat grid, narrative labels, scoring, learning, or Rekordbox access is
performed. The public Set79 tracklist is a reference manifest only.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import librosa
import matplotlib.pyplot as plt
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "set_structure_research" / "hernan_sunsetstrip_2025_day2_v1"
N_FFT = 2048
HOP = 512
TARGET_SR = 22050
UNIT_SECONDS = 300.0
LOW_BAND_HZ = (30.0, 250.0)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def hms(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 3600:02}:{(seconds % 3600) // 60:02}:{seconds % 60:02}"


def parse_set79(html_path: Path) -> list[dict]:
    text = html_path.read_text(encoding="utf-8")
    matches = re.findall(r'\{\s*name:\s*("(?:\\.|[^"\\])*")\s*,\s*startMs:\s*(\d+)\s*\}', text)
    if not matches:
        raise RuntimeError("No Set79 `{ name, startMs }` entries found in supplied HTML")
    rows = []
    for index, (quoted, milliseconds) in enumerate(matches, 1):
        name = json.loads(quoted)
        lower = name.strip().lower()
        confidence = "unknown" if lower.startswith("unknown") or lower.startswith("id (") or lower == "id" else "identified"
        rows.append({"index": index, "artist_title_text": name, "timestamp_start_seconds": int(milliseconds) / 1000.0,
                     "timestamp_start_hhmmss": hms(int(milliseconds) / 1000.0), "source": "set79", "confidence": confidence})
    return rows


def robust_plot_normalize(values: np.ndarray) -> np.ndarray:
    """P05-P95 clipped visualization transform; raw values remain untouched."""
    lo, hi = np.percentile(values, [5, 95])
    if not math.isfinite(float(lo)) or not math.isfinite(float(hi)) or hi <= lo:
        return np.full(len(values), 0.5, dtype=float)
    return np.clip((values - lo) / (hi - lo), 0.0, 1.0)


def analyze_unit(audio: np.ndarray, source_sr: int, start_seconds: float, end_seconds: float) -> dict:
    if source_sr != TARGET_SR:
        audio = resample_poly(audio, TARGET_SR, source_sr).astype(np.float32, copy=False)
    stft = librosa.stft(audio, n_fft=N_FFT, hop_length=HOP)
    magnitude = np.abs(stft).astype(np.float32)
    _harmonic, percussive = librosa.decompose.hpss(stft)
    frequencies = librosa.fft_frequencies(sr=TARGET_SR, n_fft=N_FFT)
    low = (frequencies >= LOW_BAND_HZ[0]) & (frequencies <= LOW_BAND_HZ[1])
    total_power = np.sum(magnitude ** 2, axis=0)
    low_power = np.sum(magnitude[low] ** 2, axis=0)
    low_ratio = np.divide(low_power, total_power, out=np.zeros_like(low_power), where=total_power > 1e-12)
    onset = librosa.onset.onset_strength(S=np.abs(percussive), sr=TARGET_SR, hop_length=HOP)
    event_frames = librosa.onset.onset_detect(onset_envelope=onset)
    flatness = librosa.feature.spectral_flatness(y=audio, n_fft=N_FFT, hop_length=HOP, power=2.0)[0]
    centroid = librosa.feature.spectral_centroid(S=magnitude, sr=TARGET_SR, hop_length=HOP)[0]
    rms = librosa.feature.rms(S=magnitude, frame_length=N_FFT, hop_length=HOP)[0]
    minutes = max((end_seconds - start_seconds) / 60.0, 1e-12)
    return {
        "start_seconds": start_seconds, "end_seconds": end_seconds, "duration_seconds": end_seconds - start_seconds,
        "low_frequency_ratio": float(np.mean(low_ratio)),
        "rhythm_activity_events_per_minute": float(len(event_frames) / minutes),
        "spectral_flatness": float(np.median(flatness)),
        "spectral_centroid_hz": float(np.median(centroid)),
        "rms_linear_median": float(np.median(rms)),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio", required=True)
    parser.add_argument("--set79-html", required=True, help="Temporary downloaded public page snapshot")
    args = parser.parse_args()
    audio_path, html_path = Path(args.audio), Path(args.set79_html)
    if not audio_path.is_file() or not html_path.is_file():
        raise FileNotFoundError("audio or Set79 HTML snapshot missing")
    OUT.mkdir(parents=True, exist_ok=True)

    info = sf.info(str(audio_path))
    duration = float(info.duration)
    audio_sha = sha256(audio_path)
    manifest = {
        "schema_version": "hernan_sunsetstrip_2025_day2_audio_manifest_v1", "source_path": str(audio_path.resolve()),
        "file_size_bytes": audio_path.stat().st_size, "sha256": audio_sha, "duration_seconds": duration,
        "duration_hhmmss": hms(duration), "sample_rate_hz": int(info.samplerate), "channels": int(info.channels),
        "format": info.format, "subtype": info.subtype, "bit_depth_recoverable": "16" if "16" in info.subtype else None,
        "read_only": True,
    }
    (OUT / "audio_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    tracks = parse_set79(html_path)
    with (OUT / "tracklist_reference.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(tracks[0]))
        writer.writeheader(); writer.writerows(tracks)
    last_tracklist_time = max(row["timestamp_start_seconds"] for row in tracks)
    # The local file ends 66+ minutes before the public reference's final
    # timestamp. That disproves a full-set direct overlay, but cannot establish
    # a global offset for its overlapping prefix without independent landmarks.
    alignment = {
        "schema_version": "hernan_sunsetstrip_2025_day2_alignment_audit_v1", "reference_source": "https://set79.com/tracklist/soundcloud.com/user672896173/hernan-cattaneo-sunsetstrip",
        "reference_snapshot_sha256": sha256(html_path), "audio_duration_seconds": duration,
        "audio_duration_hhmmss": hms(duration), "tracklist_last_timestamp_seconds": last_tracklist_time,
        "tracklist_last_timestamp_hhmmss": hms(last_tracklist_time),
        "duration_difference_seconds_reference_minus_audio": last_tracklist_time - duration,
        "alignment_status": "UNVERIFIED",
        "estimated_global_offset_seconds": None,
        "reason": "Local HQ Remastered WAV ends materially before the public reference; duration alone cannot prove a constant offset or alignment through a remaster/edit.",
        "track_overlay_performed": False,
    }
    (OUT / "alignment_audit.json").write_text(json.dumps(alignment, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    rows = []
    with sf.SoundFile(str(audio_path), "r") as handle:
        unit_index, start = 1, 0.0
        while start < duration:
            end = min(start + UNIT_SECONDS, duration)
            handle.seek(int(round(start * info.samplerate)))
            raw = handle.read(int(round((end - start) * info.samplerate)), dtype="float32", always_2d=True)
            mono = raw.mean(axis=1, dtype=np.float32)
            row = analyze_unit(mono, int(info.samplerate), start, end)
            row.update({"unit_index": unit_index, "start_hhmmss": hms(start), "end_hhmmss": hms(end), "unit_type": "fixed_time_window"})
            rows.append(row)
            print(f"[{unit_index:03}] {hms(start)}–{hms(end)} done", flush=True)
            unit_index += 1; start = end
    descriptors = ("low_frequency_ratio", "rhythm_activity_events_per_minute", "spectral_flatness", "spectral_centroid_hz", "rms_linear_median")
    for descriptor in descriptors:
        normalized = robust_plot_normalize(np.asarray([row[descriptor] for row in rows], dtype=float))
        for row, value in zip(rows, normalized): row[f"{descriptor}_plot_robust_0_1"] = float(value)
    fields = ["unit_index", "unit_type", "start_seconds", "end_seconds", "duration_seconds", "start_hhmmss", "end_hhmmss", *descriptors,
              *[f"{key}_plot_robust_0_1" for key in descriptors]]
    with (OUT / "timeline_descriptors.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(rows)

    x = np.asarray([(row["start_seconds"] + row["end_seconds"]) / 2 / 3600 for row in rows])
    labels = [("Low-frequency ratio", "low_frequency_ratio", "#4f82c3"), ("Rhythmic activity (HPSS-percussive onset events/min)", "rhythm_activity_events_per_minute", "#d45b48"),
              ("Spectral flatness", "spectral_flatness", "#6eaf78"), ("Spectral centroid (Hz)", "spectral_centroid_hz", "#8c6bba"), ("RMS (relative/local descriptor)", "rms_linear_median", "#a6804b")]
    figure, axes = plt.subplots(len(labels), 1, figsize=(18, 13), sharex=True, constrained_layout=True)
    for axis, (label, key, color) in zip(axes, labels):
        values = [row[f"{key}_plot_robust_0_1"] for row in rows]
        axis.plot(x, values, color=color, marker="o", markersize=2.5, linewidth=1.25)
        axis.set_ylim(-0.03, 1.03); axis.set_ylabel(label); axis.grid(alpha=.2)
    axes[-1].set_xlabel("Local WAV time (HH:MM)")
    axes[-1].set_xticks(np.arange(0, math.ceil(duration / 3600) + 1, 1))
    axes[-1].set_xticklabels([f"{hour:02}:00" for hour in axes[-1].get_xticks()])
    figure.suptitle("Hernán Cattáneo Sunsetstrip 2025 Día 2 — descriptive macro timeline\nRobust intra-set normalization for plotting only; no narrative labels or composite", fontsize=14)
    figure.savefig(OUT / "macro_timeline.png", dpi=160)
    plt.close(figure)

    post_start = 7 * 3600 + 13 * 60 + 54
    summary = {
        "schema_version": "hernan_sunsetstrip_2025_day2_set_structure_v1", "audio_manifest": str(OUT / "audio_manifest.json"),
        "tracklist_reference": str(OUT / "tracklist_reference.csv"), "alignment_audit": str(OUT / "alignment_audit.json"),
        "timeline_descriptors": str(OUT / "timeline_descriptors.csv"), "macro_timeline": str(OUT / "macro_timeline.png"),
        "timeline": {"unit_type": "fixed_time_window", "unit_duration_seconds": UNIT_SECONDS, "reason_no_beat_grid": "A continuous DJ mix has blends and no verified long-set LF Clock/Anchor lattice; fixed macro windows avoid asserting beat-phase precision.",
                     "analysis_sample_rate_hz": TARGET_SR, "units": len(rows), "descriptors": list(descriptors),
                     "plot_normalization": "per descriptor, clipped P05-P95 transform to 0..1; raw values retained"},
        "tracklist": {"entries": len(tracks), "identified": sum(row["confidence"] == "identified" for row in tracks),
                      "unknown_or_ambiguous": sum(row["confidence"] != "identified" for row in tracks), "last_timestamp_seconds": last_tracklist_time},
        "change_points": {"implemented": False, "reason": "No unsupervised parameterization was selected independently of a validated use case; curves are retained without arbitrary segmentation."},
        "closing_region": {"reference_post_set_candidate": True, "reference_start_seconds": post_start, "reference_start_hhmmss": hms(post_start),
                           "within_local_audio": post_start <= duration, "status": "NON_COMPARABLE_OR_POST_SET_CANDIDATE"},
        "narrative_labels_assigned": False, "rating_generated": False, "rekordbox_writes": False,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
