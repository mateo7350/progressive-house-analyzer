"""Entry point for the progressive-house analyzer."""

import csv
from pathlib import Path

import numpy as np

from src.audio_loader import load_audio
from src.beat_anchor import refine_anchor
from src.beat_clock import build_frozen_lf_lattice
from src.features import (
    DEFAULT_HOP_LENGTH,
    build_multidimensional_features,
    build_rms_time_axis,
    calculate_duration,
    compute_windowed_rhythm_audit,
    compute_track_energy_score,
    diagnose_bass_energy,
    estimate_window_frames_for_bars,
    smooth_signal,
    summarize_feature,
    tempo_arousal_factor,
)
from src.frontend_export import export_frontend_analysis
from src.visualization import plot_multidimensional_analysis


DEFAULT_AUDIO_PATH = Path("audio/test.wav")
OUTPUT_PATH = Path("output/track_analysis.png")
WINDOWS_CSV_PATH = Path("output/track_analysis_windows.csv")
FRONTEND_JSON_PATH = Path("output/track_analysis.json")
WINDOW_FIELDS = (
    "start_time", "end_time", "intensity", "bass_presence",
    "percussive_activity", "spectral_activity", "brightness",
    "density_proxy", "drive", "pulse_clarity", "rhythmic_regularity",
    "rhythmic_activity", "baseline_energy_score", "energy_v2",
    "energy_v2_movement", "local_energy_curve",
)


def export_window_summary_csv(windows, path):
    """Write one temporal feature-summary row per analysis window."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=WINDOW_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(windows)


def select_metric_extremes(windows, metric, count=5):
    """Return the lowest and highest windows for a metric."""
    ordered = sorted(windows, key=lambda window: window[metric])
    return ordered[:count], list(reversed(ordered[-count:]))


def select_metric_changes(windows, metric, count=5):
    """Return the largest consecutive decreases and increases for a metric."""
    changes = [
        {"start_time": current["start_time"], "change": current[metric] - previous[metric]}
        for previous, current in zip(windows, windows[1:])
    ]
    ordered = sorted(changes, key=lambda item: item["change"])
    return ordered[:count], list(reversed(ordered[-count:]))


def print_metric_extremes(windows, metric, count=5):
    lowest, highest = select_metric_extremes(windows, metric, count=count)
    print(f"\n{metric} - mayores:")
    for item in highest:
        print(f"  {item['start_time']:7.2f}s -> {item['end_time']:7.2f}s  {item[metric]:.4f}")
    print(f"{metric} - menores:")
    for item in lowest:
        print(f"  {item['start_time']:7.2f}s -> {item['end_time']:7.2f}s  {item[metric]:.4f}")


def print_metric_changes(windows, metric, count=5):
    decreases, increases = select_metric_changes(windows, metric, count=count)
    print(f"\n{metric} - principales aumentos:")
    for item in increases:
        print(f"  {item['start_time']:7.2f}s  {item['change']:+.4f}")
    print(f"{metric} - principales caídas:")
    for item in decreases:
        print(f"  {item['start_time']:7.2f}s  {item['change']:+.4f}")


def main():
    """Load the test track, compute objective dimensions, and save the visual analysis."""
    if not DEFAULT_AUDIO_PATH.exists():
        raise FileNotFoundError(f"No se encontró el archivo de audio: {DEFAULT_AUDIO_PATH}")

    audio, sample_rate = load_audio(str(DEFAULT_AUDIO_PATH))
    duration = calculate_duration(audio, sample_rate)
    v1_clock = build_frozen_lf_lattice(audio, sample_rate)
    beat_clock = refine_anchor(DEFAULT_AUDIO_PATH, v1_clock)
    tempo = beat_clock["bpm"]
    beat_times = beat_clock["beat_times"]
    beat_frames = np.rint(beat_times * sample_rate / DEFAULT_HOP_LENGTH).astype(int)

    hop_length = DEFAULT_HOP_LENGTH
    diagnose_bass_energy(audio, sample_rate, hop_length=hop_length)
    features = build_multidimensional_features(audio, sample_rate, hop_length=hop_length, bpm=tempo)
    track_energy_score = compute_track_energy_score(
        audio, sample_rate, bpm=tempo, hop_length=hop_length, features=features
    )
    rms_times = build_rms_time_axis(features["rms"], sample_rate, hop_length=hop_length)
    v2_curve = np.asarray(features["energy_v2"], dtype=float)

    smoothing_window = estimate_window_frames_for_bars(tempo, sample_rate, hop_length=hop_length, bars=8)
    baseline_score_smoothed = smooth_signal(features["baseline_energy_score"], smoothing_window)
    v2_movement = smooth_signal(np.gradient(v2_curve), max(3, int(round(len(v2_curve) / 200))))

    beat_duration = 60.0 / tempo
    bar_duration = 4.0 * beat_duration
    eight_bars_duration = 8.0 * bar_duration

    print("Track cargado correctamente")
    print("Sample rate:", sample_rate)
    print("Cantidad de samples:", len(audio))
    print("Duración:", duration, "segundos")
    print("BPM estimado:", tempo)
    print("tempo_arousal_factor:", tempo_arousal_factor(tempo))
    print("pulse_clarity:", features["pulse_clarity"])
    print("rhythmic_regularity:", features["rhythmic_regularity"])
    print("Cantidad de beats detectados:", len(beat_frames))
    print("Anchor method:", beat_clock["anchor_method"])
    if "anchor_v2_error" in beat_clock:
        print("Anchor V2 fallback:", beat_clock["anchor_v2_error"])

    windows = compute_windowed_rhythm_audit(
        audio,
        sample_rate,
        bpm=tempo,
        hop_length=hop_length,
        window_seconds=eight_bars_duration,
        step_seconds=eight_bars_duration / 2.0,
        features=features,
        energy_v2_movement=v2_movement,
    )
    export_window_summary_csv(windows, WINDOWS_CSV_PATH)
    export_frontend_analysis(
        FRONTEND_JSON_PATH,
        track_name=DEFAULT_AUDIO_PATH.name,
        audio_url="/audio/test.wav",
        audio=audio,
        sample_rate=sample_rate,
        bpm=tempo,
        windows=windows,
        track_energy_score=track_energy_score,
    )
    print("\nResumen temporal por ventanas (8 compases aprox.):")
    print(" start    end    intensity bass   perc   spectral bright density drive  pulse  regular rhythm baseline energy_v2 movement local")
    for window in windows:
        print(
            f"{window['start_time']:7.2f} {window['end_time']:7.2f} "
            + " ".join(f"{window[name]:.4f}" for name in WINDOW_FIELDS[2:])
        )
    for metric in ("energy_v2", "bass_presence", "pulse_clarity", "percussive_activity"):
        print_metric_extremes(windows, metric)
    for metric in ("energy_v2", "bass_presence", "percussive_activity"):
        print_metric_changes(windows, metric)
    print_metric_extremes(windows, "local_energy_curve")
    print_metric_changes(windows, "local_energy_curve")
    print("Duración aproximada de un beat:", round(beat_duration, 3), "segundos")
    print("Duración aproximada de un compás 4/4:", round(bar_duration, 3), "segundos")
    print("Duración aproximada de 8 compases:", round(eight_bars_duration, 3), "segundos")

    print("\nEnergy V2 diagnostics:")
    summarize_feature("energy_v2", v2_curve)
    summarize_feature("local_energy_curve", features["local_energy_curve"])
    print("track_energy_score (experimental, not calibrated):", track_energy_score)
    print("scientific_core approx contribution:", float(np.mean(features["scientific_core"])))
    print("EDM_specific_component approx contribution:", float(np.mean(features["edm_specific_component"])))

    print("\nDiagnóstico de dimensiones:")
    for name, values in {
        "intensity": features["intensity"],
        "bass_presence": features["bass_presence"],
        "percussive_activity": features["percussive_activity"],
        "spectral_activity": features["spectral_activity"],
        "brightness": features["brightness"],
        "density_proxy": features["density_proxy"],
        "drive": features["drive"],
        "baseline_energy_score": baseline_score_smoothed,
        "energy_movement": features["energy_movement"],
    }.items():
        summarize_feature(name, values)

    output_directory = OUTPUT_PATH.parent
    output_directory.mkdir(parents=True, exist_ok=True)

    plot_multidimensional_analysis(
        audio=audio,
        sample_rate=sample_rate,
        rms_times=rms_times,
        intensity=features["intensity"],
        bass_presence=features["bass_presence"],
        percussive_activity=features["percussive_activity"],
        drive=features["drive"],
        spectral_activity=features["spectral_activity"],
        brightness=features["brightness"],
        density_proxy=features["density_proxy"],
        baseline_energy_score=baseline_score_smoothed,
        energy_v2=v2_curve,
        energy_v2_movement=v2_movement,
        window_marker_seconds=eight_bars_duration,
        save_path=str(OUTPUT_PATH),
    )

    print(f"Gráfico guardado en: {OUTPUT_PATH}")
    print(f"CSV guardado en: {WINDOWS_CSV_PATH}")
    print(f"JSON para frontend guardado en: {FRONTEND_JSON_PATH}")


if __name__ == "__main__":
    main()
