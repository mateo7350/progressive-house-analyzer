"""Visualization helpers for the multidimensional musical analysis."""

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np


def plot_multidimensional_analysis(
    audio,
    sample_rate,
    rms_times,
    intensity,
    bass_presence,
    percussive_activity,
    drive,
    spectral_activity,
    brightness,
    density_proxy,
    baseline_energy_score,
    energy_v2=None,
    energy_v2_movement=None,
    window_marker_seconds=None,
    save_path=None,
):
    """Plot the track waveform and the main objective musical dimensions."""
    time_axis = np.arange(len(audio)) / sample_rate
    max_time = max(time_axis[-1], rms_times[-1])

    figure, axes = plt.subplots(
        6,
        1,
        figsize=(14, 16),
        sharex=True,
    )

    axes[0].plot(time_axis, audio, color="tab:blue", linewidth=1)
    axes[0].set_ylabel("Amplitude")
    axes[0].set_title("Waveform")
    axes[0].grid(alpha=0.2)

    axes[1].plot(rms_times, intensity, color="tab:green", linewidth=2, label="Intensity")
    axes[1].plot(rms_times, bass_presence, color="tab:red", linewidth=2, label="Bass Presence")
    axes[1].set_ylabel("Intensity / Bass")
    axes[1].legend(loc="upper right")
    axes[1].grid(alpha=0.2)

    axes[2].plot(rms_times, percussive_activity, color="tab:purple", linewidth=2, label="Percussive")
    axes[2].plot(rms_times, drive, color="tab:orange", linewidth=2, label="Drive")
    axes[2].set_ylabel("Percussive / Drive")
    axes[2].legend(loc="upper right")
    axes[2].grid(alpha=0.2)

    axes[3].plot(rms_times, spectral_activity, color="tab:cyan", linewidth=2, label="Spectral Activity")
    axes[3].plot(rms_times, brightness, color="tab:gray", linewidth=2, label="Brightness")
    axes[3].set_ylabel("Spectral / Brightness")
    axes[3].legend(loc="upper right")
    axes[3].grid(alpha=0.2)

    axes[4].plot(rms_times, density_proxy, color="tab:brown", linewidth=2, label="Density Proxy")
    axes[4].set_ylabel("Density")
    axes[4].legend(loc="upper right")
    axes[4].grid(alpha=0.2)

    axes[5].plot(rms_times, baseline_energy_score, color="tab:olive", linewidth=2, label="Energy V1")
    if energy_v2 is not None:
        axes[5].plot(rms_times[: len(energy_v2)], energy_v2, color="tab:blue", linewidth=2, label="Energy V2")
    if energy_v2_movement is not None:
        axes[5].plot(rms_times[: len(energy_v2_movement)], energy_v2_movement, color="black", linewidth=2, label="Energy V2 Movement")
    axes[5].set_xlabel("Tiempo (segundos)")
    axes[5].set_ylabel("Energy V1 / V2")
    axes[5].legend(loc="upper right")
    axes[5].grid(alpha=0.2)

    for axis in axes:
        axis.set_xlim(0, max_time)
        if window_marker_seconds is not None and window_marker_seconds > 0:
            for marker_time in np.arange(window_marker_seconds, max_time, window_marker_seconds):
                axis.axvline(marker_time, color="black", linewidth=0.7, alpha=0.16, zorder=0)

    figure.tight_layout()

    if save_path is not None:
        figure.savefig(save_path, dpi=150)

    plt.close(figure)
