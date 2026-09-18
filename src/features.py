"""Feature extraction for the progressive-house analyzer.

This module keeps the original audio measurements, adds more objective spectral and
rhythmic dimensions, and exposes a clear baseline score without pretending it is the
final definition of musical energy.
"""

import librosa
import numpy as np

from src.loudness import loudness_normalize_for_analysis


DEFAULT_HOP_LENGTH = 512
BASELINE_ENERGY_WEIGHTS = {
    "rms": 0.35,
    "onset": 0.25,
    "bass": 0.25,
    "spectral_centroid": 0.15,
}
LOCAL_ENERGY_WEIGHTS = {
    "intensity": 0.24,
    "bass_presence": 0.20,
    "percussive_activity": 0.18,
    "drive": 0.16,
    "spectral_flux": 0.10,
    "spectral_entropy": 0.06,
    "density_proxy": 0.06,
}
TRACK_ENERGY_WEIGHTS = {
    "absolute_intensity": 0.25,
    "tempo_context": 0.15,
    "transient_activity": 0.15,
    "relative_spectral_flux": 0.10,
    "spectral_entropy": 0.10,
    "bass_ratio": 0.10,
    "absolute_percussive_level": 0.08,
    "pulse_clarity": 0.04,
    "rhythmic_regularity": 0.03,
}


def calculate_duration(audio, sample_rate):
    """Return the track duration in seconds."""
    return len(audio) / sample_rate


def detect_bpm(audio, sample_rate):
    """Estimate BPM for the track."""
    tempo, _ = librosa.beat.beat_track(y=audio, sr=sample_rate)
    tempo_array = np.asarray(tempo)
    return float(tempo_array.reshape(-1)[0])


def detect_beats(audio, sample_rate):
    """Return beat frames detected by librosa."""
    _, beat_frames = librosa.beat.beat_track(y=audio, sr=sample_rate)
    return beat_frames


def compute_rms(audio, hop_length=DEFAULT_HOP_LENGTH):
    """Return the RMS envelope over time."""
    rms_values = librosa.feature.rms(y=audio, hop_length=hop_length)[0]
    return rms_values.astype(float)


def compute_onset_strength(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH):
    """Estimate rhythmic transients that often coincide with drum attacks."""
    onset_strength = librosa.onset.onset_strength(
        y=audio,
        sr=sample_rate,
        hop_length=hop_length,
    )
    return onset_strength.astype(float)


def compute_spectral_centroid(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH):
    """Approximate brightness by tracking the spectral center of mass."""
    spectral_centroid = librosa.feature.spectral_centroid(
        y=audio,
        sr=sample_rate,
        hop_length=hop_length,
    )[0]
    return spectral_centroid.astype(float)


def compute_spectral_flux(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH):
    """Measure how much the spectral content changes from one frame to the next."""
    stft = librosa.stft(audio, hop_length=hop_length)
    magnitude = np.abs(stft)
    delta = np.maximum(np.diff(magnitude, axis=1), 0.0)
    flux = np.linalg.norm(delta, axis=0)
    flux = np.pad(flux, (0, 1), mode="edge")
    return flux.astype(float)


def compute_spectral_entropy(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH):
    """Estimate spectral concentration using Shannon entropy over the spectrum."""
    stft = librosa.stft(audio, hop_length=hop_length)
    magnitude = np.abs(stft)
    magnitude = np.clip(magnitude, 1e-12, None)
    energy = magnitude / (magnitude.sum(axis=0, keepdims=True) + 1e-12)
    entropy = -(energy * np.log2(energy + 1e-12)).sum(axis=0)
    max_entropy = np.log2(max(magnitude.shape[0], 2))
    entropy = entropy / max_entropy
    return np.nan_to_num(np.clip(entropy, 0.0, 1.0), nan=0.0, posinf=1.0, neginf=0.0).astype(float)


def compute_percussiveness(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH):
    """Approximate percussion by focusing on the percussive component from HPSS."""
    _, percussive_component = librosa.effects.hpss(audio)
    percussion_rms = librosa.feature.rms(y=percussive_component, hop_length=hop_length)[0]
    return percussion_rms.astype(float)


def compute_rhythmic_activity(audio, sample_rate, bpm=None, hop_length=DEFAULT_HOP_LENGTH):
    """Smooth onset activity to represent rhythmic drive in a windowed way."""
    onset_strength = compute_onset_strength(audio, sample_rate, hop_length=hop_length)
    if bpm is None or bpm <= 0:
        bpm = 120.0

    beat_duration_frames = int(round((60.0 / bpm) * sample_rate / hop_length))
    window_size = max(3, beat_duration_frames)
    if window_size % 2 == 0:
        window_size += 1

    return smooth_signal(onset_strength, window_size).astype(float)


def tempo_arousal_factor(bpm):
    """Convert BPM to a context-driven arousal contribution.

    This is intentionally not a linear mapping. The first version adopts a piecewise
    curve inspired by common musical usage ranges: slower tempos are treated as lower
    arousal context, while mid-tempo to fast dance tempos contribute more strongly.
    The curve is deliberately conservative and should be calibrated for progressive
    house later with real listener data.
    """
    bpm = float(bpm)
    if not np.isfinite(bpm) or bpm <= 0:
        return 0.0

    anchors = {
        40: 0.10,
        60: 0.30,
        90: 0.50,
        110: 0.72,
        128: 0.88,
        150: 0.96,
        180: 1.00,
        220: 1.00,
    }

    if bpm <= min(anchors):
        return anchors[min(anchors)]
    if bpm >= max(anchors):
        return anchors[max(anchors)]

    sorted_bpms = sorted(anchors)
    for i in range(len(sorted_bpms) - 1):
        low_bpm = sorted_bpms[i]
        high_bpm = sorted_bpms[i + 1]
        if low_bpm <= bpm <= high_bpm:
            low_value = anchors[low_bpm]
            high_value = anchors[high_bpm]
            if np.isclose(high_bpm - low_bpm, 0.0):
                return high_value
            return low_value + (bpm - low_bpm) / (high_bpm - low_bpm) * (high_value - low_value)

    return anchors[sorted_bpms[-1]]


def _extract_dominant_onset_peaks(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH):
    """Return strong onset times and a conservative filter for transient bursts."""
    onset_strength = compute_onset_strength(audio, sample_rate, hop_length=hop_length)
    if onset_strength.size < 8:
        return np.array([], dtype=float), onset_strength

    peak_indices = librosa.onset.onset_detect(
        onset_envelope=onset_strength,
        sr=sample_rate,
        hop_length=hop_length,
        delta=0.02,
        pre_avg=3,
        post_avg=3,
        wait=1,
    )
    if peak_indices.size == 0:
        return np.array([], dtype=float), onset_strength

    peak_times = librosa.frames_to_time(peak_indices, sr=sample_rate, hop_length=hop_length)
    peak_strengths = onset_strength[peak_indices]
    if peak_strengths.size > 0:
        cutoff = float(np.percentile(peak_strengths, 60))
        peak_times = peak_times[peak_strengths >= cutoff]

    return np.asarray(peak_times, dtype=float), onset_strength


def compute_pulse_clarity_components(audio, sample_rate, bpm=None, hop_length=DEFAULT_HOP_LENGTH):
    """Return interpretable periodicity and transient-evidence pulse components.

    Periodicity is estimated from inter-onset intervals. Transient evidence describes
    the shape of the onset envelope, so it is invariant to recording gain: sparse,
    prominent attacks score above smooth modulation or continuously noisy activity.
    """
    empty_result = {"periodicity_score": 0.0, "transient_evidence": 0.0, "pulse_clarity": 0.0}
    if audio is None or len(audio) == 0:
        return empty_result

    if bpm is None or bpm <= 0:
        bpm = detect_bpm(audio, sample_rate)
    beat_period = 60.0 / bpm

    onset_strength = compute_onset_strength(audio, sample_rate, hop_length=hop_length)
    if onset_strength.size < 8:
        return empty_result
    if float(np.max(onset_strength)) <= 1e-12:
        return empty_result

    onset_mean = float(np.mean(onset_strength))
    onset_std = float(np.std(onset_strength))
    onset_max = float(np.max(onset_strength))
    crest_factor = onset_max / (onset_mean + 1e-12)
    coefficient_of_variation = onset_std / (onset_mean + 1e-12)
    crest_score = float(np.clip((crest_factor - 3.0) / 12.0, 0.0, 1.0))
    sparsity_score = float(np.clip((coefficient_of_variation - 0.5) / 2.5, 0.0, 1.0))
    transient_evidence = float(np.sqrt(crest_score * sparsity_score))

    peak_times, _ = _extract_dominant_onset_peaks(audio, sample_rate, hop_length=hop_length)
    if peak_times.size < 2:
        return {**empty_result, "transient_evidence": transient_evidence}

    iois = np.diff(peak_times)
    iois = iois[np.isfinite(iois) & (iois > 0.0)]
    if iois.size == 0:
        return {**empty_result, "transient_evidence": transient_evidence}

    dominant_period = float(np.median(iois))
    if not np.isfinite(dominant_period) or dominant_period <= 0.0:
        dominant_period = beat_period
    dominant_period = float(np.clip(dominant_period, max(0.05, beat_period * 0.25), beat_period * 1.75))
    if abs(dominant_period - beat_period) > beat_period * 0.75:
        return {**empty_result, "transient_evidence": transient_evidence}

    valid_iois = iois[(iois >= dominant_period * 0.5) & (iois <= dominant_period * 1.5)]
    if valid_iois.size == 0:
        return {**empty_result, "transient_evidence": transient_evidence}

    mean_ioi = float(np.mean(valid_iois))
    if not np.isfinite(mean_ioi) or mean_ioi <= 0.0:
        return {**empty_result, "transient_evidence": transient_evidence}

    cv = float(np.std(valid_iois) / (mean_ioi + 1e-8))
    regularity = float(np.exp(-(cv * 5.0)))
    close_fraction = float(np.mean(np.abs(valid_iois - dominant_period) <= dominant_period * 0.15))
    periodicity_score = float(np.clip(0.70 * close_fraction + 0.30 * regularity, 0.0, 1.0))
    pulse_clarity = float(np.clip(periodicity_score * transient_evidence, 0.0, 1.0))
    return {
        "periodicity_score": periodicity_score,
        "transient_evidence": transient_evidence,
        "pulse_clarity": pulse_clarity,
    }


def compute_pulse_clarity(audio, sample_rate, bpm=None, hop_length=DEFAULT_HOP_LENGTH):
    """Measure clarity of a periodic sequence of perceptible rhythmic events."""
    return compute_pulse_clarity_components(
        audio, sample_rate, bpm=bpm, hop_length=hop_length
    )["pulse_clarity"]


def compute_rhythmic_regularity(audio, sample_rate, bpm=None, hop_length=DEFAULT_HOP_LENGTH):
    """Measure how stable the dominant rhythmic interval is, without over-penalizing subdivisions."""
    if audio is None or len(audio) == 0:
        return 0.0

    if bpm is None or bpm <= 0:
        bpm = detect_bpm(audio, sample_rate)
    beat_period = 60.0 / bpm

    onset_strength = compute_onset_strength(audio, sample_rate, hop_length=hop_length)
    if onset_strength.size < 8:
        return 0.0
    if float(np.max(onset_strength)) <= 1e-12:
        return 0.0

    peak_times, _ = _extract_dominant_onset_peaks(audio, sample_rate, hop_length=hop_length)
    if peak_times.size < 2:
        return 0.0

    iois = np.diff(peak_times)
    iois = iois[np.isfinite(iois) & (iois > 0.0)]
    if iois.size == 0:
        return 0.0

    dominant_period = float(np.median(iois))
    if not np.isfinite(dominant_period) or dominant_period <= 0.0:
        dominant_period = beat_period
    dominant_period = float(np.clip(dominant_period, max(0.05, beat_period * 0.25), beat_period * 1.75))
    if abs(dominant_period - beat_period) > beat_period * 0.75:
        return 0.0

    valid_iois = iois[(iois >= dominant_period * 0.5) & (iois <= dominant_period * 1.5)]
    if valid_iois.size < 2:
        return 0.0

    cv = float(np.std(valid_iois) / (np.mean(valid_iois) + 1e-6))
    regularity = float(np.exp(-(cv * 4.0)))
    alignment_fraction = float(np.mean(np.abs(valid_iois - dominant_period) <= dominant_period * 0.25))
    return float(np.clip(0.6 * alignment_fraction + 0.4 * regularity, 0.0, 1.0))


def compute_bass_energy(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, fmin=20, fmax=150):
    """Measure low-frequency energy in the bass band using the real FFT axis."""
    stft = librosa.stft(audio, hop_length=hop_length)
    magnitude = np.abs(stft)
    n_fft = 2 * (stft.shape[0] - 1)
    frequencies = librosa.fft_frequencies(sr=sample_rate, n_fft=n_fft)
    bass_mask = (frequencies >= fmin) & (frequencies <= fmax)

    if not np.any(bass_mask):
        return np.zeros(magnitude.shape[1], dtype=float)

    bass_energy = magnitude[bass_mask, :].sum(axis=0)
    return np.asarray(bass_energy, dtype=float)


def diagnose_bass_energy(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, fmin=20, fmax=150, fmax_diag=250):
    """Print low-frequency diagnostic values for troubleshooting and QA."""
    stft = librosa.stft(audio, hop_length=hop_length)
    n_fft = 2 * (stft.shape[0] - 1)
    frequencies = librosa.fft_frequencies(sr=sample_rate, n_fft=n_fft)
    mask_150 = (frequencies >= fmin) & (frequencies <= fmax)
    mask_250 = (frequencies >= fmin) & (frequencies <= fmax_diag)
    bass_energy_150 = np.abs(stft)[mask_150, :].sum(axis=0)
    bass_energy_250 = np.abs(stft)[mask_250, :].sum(axis=0)

    print("STFT shape:", stft.shape)
    print("frequency bins:", len(frequencies))
    print("20-150 Hz frequency bins selected:", int(np.sum(mask_150)))
    print("20-250 Hz frequency bins selected:", int(np.sum(mask_250)))
    print("selected 20-150 Hz frequencies sample:", frequencies[mask_150][:10])
    print("bass energy 20-150 Hz min/max/mean:", float(bass_energy_150.min()), float(bass_energy_150.max()), float(bass_energy_150.mean()))
    print("bass energy 20-250 Hz min/max/mean:", float(bass_energy_250.min()), float(bass_energy_250.max()), float(bass_energy_250.mean()))


def normalize_feature(values):
    """Map a feature to the range 0-1 while handling constant, silent or empty signals safely."""
    values = np.asarray(values, dtype=float)

    if values.size == 0:
        return values.astype(float)

    finite_values = values[np.isfinite(values)]
    if finite_values.size == 0:
        return np.zeros_like(values, dtype=float)

    minimum = float(np.min(finite_values))
    maximum = float(np.max(finite_values))
    value_range = maximum - minimum

    if np.isclose(value_range, 0.0):
        return np.zeros_like(values, dtype=float)

    normalized = (values - minimum) / value_range
    normalized = np.clip(normalized, 0.0, 1.0)
    return np.nan_to_num(normalized, nan=0.0, posinf=1.0, neginf=0.0).astype(float)


def smooth_signal(values, window_size):
    """Apply a moving average to reduce micro-variation while preserving trend."""
    values = np.asarray(values, dtype=float)
    if window_size < 1:
        raise ValueError("window_size must be at least 1.")
    if window_size == 1:
        return values

    kernel = np.ones(window_size) / window_size
    return np.convolve(values, kernel, mode="same")


def smooth_rms(rms_values, window_size):
    """Backward-compatible wrapper for RMS smoothing."""
    return smooth_signal(rms_values, window_size)


def estimate_window_frames_for_bars(bpm, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bars=8):
    """Approximate 8 bars in 4/4 from BPM, without assuming exact downbeats or phrase boundaries."""
    if bpm <= 0:
        return max(3, int(round(8 * 4 * 60 * sample_rate / hop_length)))

    beat_duration = 60.0 / bpm
    bar_duration = 4.0 * beat_duration
    smoothing_duration = bars * bar_duration
    window_frames = int(round(smoothing_duration * sample_rate / hop_length))

    if window_frames < 3:
        window_frames = 3
    if window_frames % 2 == 0:
        window_frames += 1

    return window_frames


def compute_baseline_energy_score(rms_values, onset_strength, bass_energy, spectral_centroid, weights=None):
    """Experimental baseline score: useful as comparator, not as a final definition of energy."""
    if weights is None:
        weights = BASELINE_ENERGY_WEIGHTS

    normalized_rms = normalize_feature(rms_values)
    normalized_onset = normalize_feature(onset_strength)
    normalized_bass = normalize_feature(bass_energy)
    normalized_centroid = normalize_feature(spectral_centroid)

    total_weight = float(sum(weights.values()))
    if np.isclose(total_weight, 0.0):
        total_weight = 1.0

    score = (
        weights.get("rms", 0.0) * normalized_rms
        + weights.get("onset", 0.0) * normalized_onset
        + weights.get("bass", 0.0) * normalized_bass
        + weights.get("spectral_centroid", 0.0) * normalized_centroid
    ) / total_weight

    return np.nan_to_num(np.clip(score, 0.0, 1.0), nan=0.0, posinf=1.0, neginf=0.0).astype(float)


def compute_energy_movement(signal, window_size=9):
    """Return a smoothed derivative-like curve showing whether signal is rising or falling."""
    signal = np.asarray(signal, dtype=float)
    if signal.size == 0:
        return signal.astype(float)

    smoothed = smooth_signal(signal, window_size)
    movement = np.gradient(smoothed)
    return np.nan_to_num(movement, nan=0.0, posinf=0.0, neginf=0.0).astype(float)


def compute_density_proxy(percussive_activity, spectral_flux, bass_presence, rhythmic_activity):
    """Heuristic density measure: proxy for simultaneous activity, not literal instrument count."""
    percussive_activity = normalize_feature(percussive_activity)
    spectral_flux_norm = normalize_feature(spectral_flux)
    bass_presence = normalize_feature(bass_presence)
    rhythmic_norm = normalize_feature(rhythmic_activity)

    density_proxy = (
        0.35 * percussive_activity
        + 0.35 * spectral_flux_norm
        + 0.20 * bass_presence
        + 0.10 * rhythmic_norm
    )
    return np.nan_to_num(np.clip(density_proxy, 0.0, 1.0), nan=0.0, posinf=1.0, neginf=0.0).astype(float)


def compute_drive(bass_presence, percussive_activity, rhythmic_activity):
    """Experimental electronic-drive proxy combining low-end, transients and rhythm."""
    bass_presence_norm = normalize_feature(bass_presence)
    percussive_norm = normalize_feature(percussive_activity)
    rhythmic_norm = normalize_feature(rhythmic_activity)

    drive = 0.45 * bass_presence_norm + 0.35 * percussive_norm + 0.20 * rhythmic_norm
    return np.nan_to_num(np.clip(drive, 0.0, 1.0), nan=0.0, posinf=1.0, neginf=0.0).astype(float)


def compute_local_energy_from_features(
    intensity,
    bass_presence,
    percussive_activity,
    drive,
    spectral_flux,
    spectral_entropy,
    density_proxy,
):
    """Combine within-track normalized local features into relative local energy."""
    curves = {
        "intensity": np.asarray(intensity, dtype=float),
        "bass_presence": np.asarray(bass_presence, dtype=float),
        "percussive_activity": np.asarray(percussive_activity, dtype=float),
        "drive": np.asarray(drive, dtype=float),
        "spectral_flux": np.asarray(spectral_flux, dtype=float),
        "spectral_entropy": np.asarray(spectral_entropy, dtype=float),
        "density_proxy": np.asarray(density_proxy, dtype=float),
    }
    if not curves["intensity"].size:
        return np.array([], dtype=float)

    target_length = min(len(curve) for curve in curves.values())
    local_energy = np.zeros(target_length, dtype=float)
    for name, curve in curves.items():
        local_energy += LOCAL_ENERGY_WEIGHTS[name] * normalize_feature(curve[:target_length])
    return np.nan_to_num(np.clip(local_energy, 0.0, 1.0), nan=0.0, posinf=1.0, neginf=0.0)


def compute_track_energy_analysis(audio, sample_rate, bpm=None, hop_length=DEFAULT_HOP_LENGTH, features=None):
    """Return the fixed Track Energy Score together with its diagnostic inputs.

    The fixed mappings make the architecture suitable for future cross-track
    calibration, but their anchors and weights are not validated as an absolute scale.
    """
    audio = np.asarray(audio, dtype=float)
    if audio.size == 0 or float(np.max(np.abs(audio))) <= 1e-12:
        components = {name: 0.0 for name in TRACK_ENERGY_WEIGHTS}
        return {
            "track_energy_score": 0.0,
            "components": components,
            "weighted_contributions": {name: 0.0 for name in TRACK_ENERGY_WEIGHTS},
            "references": {
                "rms_percentile_75": 0.0,
                "rms_dbfs_reference_value": -240.0,
                "percussive_percentile_75": 0.0,
                "percussive_dbfs_reference_value": -240.0,
                "mean_total_stft_magnitude": 0.0,
                "mean_spectral_flux": 0.0,
                "mean_bass_energy": 0.0,
            },
        }
    if bpm is None or bpm <= 0:
        bpm = detect_bpm(audio, sample_rate)

    if features is None:
        rms_values = compute_rms(audio, hop_length=hop_length)
        onset_strength = compute_onset_strength(audio, sample_rate, hop_length=hop_length)
        spectral_flux = compute_spectral_flux(audio, sample_rate, hop_length=hop_length)
        spectral_entropy = compute_spectral_entropy(audio, sample_rate, hop_length=hop_length)
        percussive_rms = compute_percussiveness(audio, sample_rate, hop_length=hop_length)
        pulse_clarity = compute_pulse_clarity(audio, sample_rate, bpm=bpm, hop_length=hop_length)
        rhythmic_regularity = compute_rhythmic_regularity(audio, sample_rate, bpm=bpm, hop_length=hop_length)
    else:
        rms_values = np.asarray(features["rms"], dtype=float)
        onset_strength = np.asarray(features["onset_strength"], dtype=float)
        spectral_flux = np.asarray(features["spectral_flux"], dtype=float)
        spectral_entropy = np.asarray(features["spectral_entropy"], dtype=float)
        percussive_rms = np.asarray(features["percussive_rms_raw"], dtype=float)
        pulse_clarity = float(features["pulse_clarity"])
        rhythmic_regularity = float(features["rhythmic_regularity"])

    rms_reference = float(np.percentile(rms_values, 75)) if rms_values.size else 0.0
    rms_dbfs = 20.0 * np.log10(max(rms_reference, 1e-12))
    absolute_intensity = float(np.clip((rms_dbfs + 60.0) / 52.0, 0.0, 1.0))
    transient_activity = float(1.0 - np.exp(-float(np.mean(onset_strength)) / 3.0)) if onset_strength.size else 0.0

    stft_magnitude = np.abs(librosa.stft(audio, hop_length=hop_length))
    total_magnitude = float(np.mean(np.sum(stft_magnitude, axis=0))) if stft_magnitude.size else 0.0
    flux_level = float(np.mean(spectral_flux)) if spectral_flux.size else 0.0
    relative_spectral_flux = float(1.0 - np.exp(-20.0 * flux_level / (total_magnitude + 1e-12)))
    bass_level = compute_bass_energy(audio, sample_rate, hop_length=hop_length)
    bass_ratio = float(np.clip((float(np.mean(bass_level)) / (total_magnitude + 1e-12)) / 0.45, 0.0, 1.0))

    percussive_reference = float(np.percentile(percussive_rms, 75)) if percussive_rms.size else 0.0
    percussive_dbfs = 20.0 * np.log10(max(percussive_reference, 1e-12))
    absolute_percussive_level = float(np.clip((percussive_dbfs + 70.0) / 62.0, 0.0, 1.0))

    components = {
        "absolute_intensity": absolute_intensity,
        "tempo_context": tempo_arousal_factor(bpm),
        "transient_activity": transient_activity,
        "relative_spectral_flux": relative_spectral_flux,
        "spectral_entropy": float(np.mean(spectral_entropy)) if spectral_entropy.size else 0.0,
        "bass_ratio": bass_ratio,
        "absolute_percussive_level": absolute_percussive_level,
        "pulse_clarity": pulse_clarity,
        "rhythmic_regularity": rhythmic_regularity,
    }
    weighted_contributions = {
        name: TRACK_ENERGY_WEIGHTS[name] * value for name, value in components.items()
    }
    score = float(np.clip(sum(weighted_contributions.values()), 0.0, 1.0))
    return {
        "track_energy_score": score,
        "components": components,
        "weighted_contributions": weighted_contributions,
        "references": {
            "rms_percentile_75": rms_reference,
            "rms_dbfs_reference_value": rms_dbfs,
            "percussive_percentile_75": percussive_reference,
            "percussive_dbfs_reference_value": percussive_dbfs,
            "mean_total_stft_magnitude": total_magnitude,
            "mean_spectral_flux": flux_level,
            "mean_bass_energy": float(np.mean(bass_level)) if np.size(bass_level) else 0.0,
        },
    }


def compute_track_energy_score(audio, sample_rate, bpm=None, hop_length=DEFAULT_HOP_LENGTH, features=None):
    """Return the current fixed Track Energy Score without diagnostic metadata."""
    analysis = compute_track_energy_analysis(
        audio,
        sample_rate,
        bpm=bpm,
        hop_length=hop_length,
        features=features,
    )
    return analysis["track_energy_score"]


def compute_track_energy_v3(audio, sample_rate, target_lufs=-14.0, hop_length=DEFAULT_HOP_LENGTH):
    """Compute experimental cross-track energy after in-memory LUFS matching.

    V3 deliberately reuses the exact legacy Track Energy components,
    transformations, and weights. Its only model difference is loudness
    preprocessing of a copy of the original signal.
    """
    normalized_audio, loudness_metadata = loudness_normalize_for_analysis(
        audio, sample_rate, target_lufs=target_lufs
    )
    analysis_audio = (
        np.asarray(librosa.to_mono(normalized_audio.T), dtype=np.float32)
        if normalized_audio.ndim == 2 else normalized_audio
    )
    bpm = detect_bpm(analysis_audio, sample_rate)
    features = build_multidimensional_features(
        analysis_audio, sample_rate, hop_length=hop_length, bpm=bpm
    )
    analysis = compute_track_energy_analysis(
        analysis_audio,
        sample_rate,
        bpm=bpm,
        hop_length=hop_length,
        features=features,
    )
    return {
        "track_energy_v3": analysis["track_energy_score"],
        "track_energy_v3_components": dict(analysis["components"]),
        "weighted_contributions": dict(analysis["weighted_contributions"]),
        "references": dict(analysis["references"]),
        "loudness_metadata": loudness_metadata,
        "bpm": bpm,
    }


def summarize_feature(name, values):
    """Print min, max, mean, NaN count and infinity count for a feature curve."""
    values = np.asarray(values, dtype=float)
    finite_values = values[np.isfinite(values)]
    min_value = float(np.min(finite_values)) if finite_values.size else 0.0
    max_value = float(np.max(finite_values)) if finite_values.size else 0.0
    mean_value = float(np.mean(finite_values)) if finite_values.size else 0.0
    nan_count = int(np.sum(np.isnan(values)))
    inf_count = int(np.sum(np.isinf(values)))
    print(f"{name}: min={min_value:.6f} max={max_value:.6f} mean={mean_value:.6f} NaN={nan_count} inf={inf_count}")


def build_multidimensional_features(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bpm=None):
    """Create all the objective dimensions for musical analysis using the same time grid."""
    rms_values = compute_rms(audio, hop_length=hop_length)
    onset_strength = compute_onset_strength(audio, sample_rate, hop_length=hop_length)
    spectral_centroid = compute_spectral_centroid(audio, sample_rate, hop_length=hop_length)
    spectral_flux = compute_spectral_flux(audio, sample_rate, hop_length=hop_length)
    spectral_entropy = compute_spectral_entropy(audio, sample_rate, hop_length=hop_length)
    bass_energy = compute_bass_energy(audio, sample_rate, hop_length=hop_length)
    percussive_activity = compute_percussiveness(audio, sample_rate, hop_length=hop_length)
    rhythmic_activity = compute_rhythmic_activity(audio, sample_rate, bpm=bpm, hop_length=hop_length)
    pulse_clarity = compute_pulse_clarity(audio, sample_rate, bpm=bpm, hop_length=hop_length)
    rhythmic_regularity = compute_rhythmic_regularity(audio, sample_rate, bpm=bpm, hop_length=hop_length)

    feature_lengths = [
        len(rms_values),
        len(onset_strength),
        len(spectral_centroid),
        len(spectral_flux),
        len(spectral_entropy),
        len(bass_energy),
        len(percussive_activity),
        len(rhythmic_activity),
    ]
    target_length = max(feature_lengths)

    def pad_curve(values):
        values = np.asarray(values, dtype=float)
        if len(values) == target_length:
            return values
        if len(values) < target_length:
            return np.pad(values, (0, target_length - len(values)), mode="edge")
        return values[:target_length]

    rms_values = pad_curve(rms_values)
    onset_strength = pad_curve(onset_strength)
    spectral_centroid = pad_curve(spectral_centroid)
    spectral_flux = pad_curve(spectral_flux)
    spectral_entropy = pad_curve(spectral_entropy)
    bass_energy = pad_curve(bass_energy)
    percussive_activity = pad_curve(percussive_activity)
    rhythmic_activity = pad_curve(rhythmic_activity)

    intensity = normalize_feature(rms_values)
    bass_presence = normalize_feature(bass_energy)
    percussive_activity_norm = normalize_feature(percussive_activity)
    spectral_activity = normalize_feature(spectral_flux + spectral_entropy)
    brightness = normalize_feature(spectral_centroid)
    density_proxy = compute_density_proxy(percussive_activity, spectral_flux, bass_energy, rhythmic_activity)
    drive = compute_drive(bass_energy, percussive_activity, rhythmic_activity)
    baseline_energy_score = compute_baseline_energy_score(rms_values, onset_strength, bass_energy, spectral_centroid)
    energy_movement = compute_energy_movement(baseline_energy_score, window_size=max(3, int(round(target_length / 200))))
    local_energy_curve = compute_local_energy_from_features(
        intensity,
        bass_presence,
        percussive_activity_norm,
        drive,
        spectral_flux,
        spectral_entropy,
        density_proxy,
    )

    pulse_curve = np.full(target_length, pulse_clarity, dtype=float)
    regularity_curve = np.full(target_length, rhythmic_regularity, dtype=float)
    tempo_curve = np.full(target_length, tempo_arousal_factor(bpm if bpm is not None and bpm > 0 else 120.0), dtype=float)

    # LITERATURE-INFORMED HEURISTIC WEIGHTS. These are not statistically fitted;
    # keep them fixed while the component metrics are being validated.
    scientific_core = (
        0.20 * tempo_curve
        + 0.22 * normalize_feature(spectral_flux)
        + 0.15 * normalize_feature(spectral_entropy)
        + 0.15 * pulse_curve
        + 0.14 * regularity_curve
        + 0.08 * normalize_feature(spectral_centroid)
        + 0.06 * intensity
    )
    edm_specific = 0.50 * bass_presence + 0.30 * percussive_activity_norm + 0.20 * normalize_feature(drive)
    energy_v2_curve = 0.75 * scientific_core + 0.25 * edm_specific
    energy_v2_curve = np.nan_to_num(np.clip(energy_v2_curve, 0.0, 1.0), nan=0.0, posinf=1.0, neginf=0.0).astype(float)

    return {
        "rms": rms_values,
        "intensity": intensity,
        "onset_strength": onset_strength,
        "bass_energy": bass_energy,
        "bass_presence": bass_presence,
        "percussive_activity": percussive_activity_norm,
        "percussive_rms_raw": percussive_activity,
        "spectral_flux": spectral_flux,
        "spectral_entropy": spectral_entropy,
        "spectral_activity": spectral_activity,
        "spectral_centroid": spectral_centroid,
        "brightness": brightness,
        "density_proxy": density_proxy,
        "drive": drive,
        "rhythmic_activity": normalize_feature(rhythmic_activity),
        "pulse_clarity": pulse_clarity,
        "rhythmic_regularity": rhythmic_regularity,
        "tempo_arousal_factor": tempo_arousal_factor(bpm if bpm is not None and bpm > 0 else 120.0),
        "baseline_energy_score": baseline_energy_score,
        "energy_movement": energy_movement,
        "local_energy_curve": local_energy_curve,
        "scientific_core": scientific_core,
        "edm_specific_component": edm_specific,
        "energy_v2": energy_v2_curve,
    }


def energy_v2(audio, sample_rate, bpm=None, hop_length=DEFAULT_HOP_LENGTH):
    """Return the experimental Energy V2 temporal curve.

    The scientific component is backed by commonly cited music-arousal predictors
    (tempo context, spectral flux, entropy, pulse clarity, rhythmic regularity,
    brightness and intensity). The EDM-specific component is intentionally smaller
    and domain-specific: low-end presence, percussive activity, and drive.
    """
    features = build_multidimensional_features(audio, sample_rate, hop_length=hop_length, bpm=bpm)
    return np.asarray(features["energy_v2"], dtype=float)


def compute_windowed_rhythm_audit(
    audio,
    sample_rate,
    bpm=None,
    hop_length=DEFAULT_HOP_LENGTH,
    window_seconds=None,
    step_seconds=None,
    features=None,
    energy_v2_movement=None,
):
    """Aggregate global feature curves and local rhythm scalars into track windows.

    Expensive frame-level features are computed once for the full track (or accepted
    through ``features``). Pulse clarity and rhythmic regularity remain local because
    their public representations are scalar rather than temporal curves.
    """
    if audio is None or len(audio) == 0:
        return []

    if bpm is None or bpm <= 0:
        bpm = detect_bpm(audio, sample_rate)
    if window_seconds is None:
        window_seconds = 8.0 * (60.0 / bpm) * 4.0
    if step_seconds is None:
        step_seconds = window_seconds / 2.0

    if features is None:
        features = build_multidimensional_features(
            audio, sample_rate, hop_length=hop_length, bpm=bpm
        )
    if energy_v2_movement is None:
        v2_curve = np.asarray(features["energy_v2"], dtype=float)
        movement_window = max(3, int(round(len(v2_curve) / 200)))
        energy_v2_movement = smooth_signal(
            np.gradient(v2_curve), movement_window
        )

    frame_times = build_rms_time_axis(features["rms"], sample_rate, hop_length=hop_length)
    curve_names = (
        "intensity",
        "bass_presence",
        "percussive_activity",
        "spectral_activity",
        "brightness",
        "density_proxy",
        "drive",
        "rhythmic_activity",
        "baseline_energy_score",
        "energy_v2",
        "local_energy_curve",
    )

    audio_length = len(audio)
    window_size = int(max(1, round(window_seconds * sample_rate)))
    step_size = int(max(1, round(step_seconds * sample_rate)))
    results = []

    for start_index in range(0, max(1, audio_length - window_size + 1), step_size):
        segment = audio[start_index:start_index + window_size]
        if len(segment) < max(1, window_size // 4):
            continue

        segment_bpm = bpm
        pulse_components = compute_pulse_clarity_components(
            segment, sample_rate, bpm=segment_bpm, hop_length=hop_length
        )
        start_time = float(start_index / sample_rate)
        end_time = float(min(audio_length, start_index + window_size) / sample_rate)
        frame_mask = (frame_times >= start_time) & (frame_times < end_time)
        window_values = {}
        for name in curve_names:
            curve = np.asarray(features[name], dtype=float)
            usable = min(len(curve), len(frame_mask))
            selected = curve[:usable][frame_mask[:usable]]
            window_values[name] = float(np.mean(selected)) if selected.size else 0.0

        movement_curve = np.asarray(energy_v2_movement, dtype=float)
        usable = min(len(movement_curve), len(frame_mask))
        selected_movement = movement_curve[:usable][frame_mask[:usable]]

        results.append(
            {
                "start_time": start_time,
                "end_time": end_time,
                "intensity": window_values["intensity"],
                "bass_presence": window_values["bass_presence"],
                "percussive_activity": window_values["percussive_activity"],
                "spectral_activity": window_values["spectral_activity"],
                "brightness": window_values["brightness"],
                "density_proxy": window_values["density_proxy"],
                "drive": window_values["drive"],
                "periodicity_score": pulse_components["periodicity_score"],
                "transient_evidence": pulse_components["transient_evidence"],
                "pulse_clarity": pulse_components["pulse_clarity"],
                "rhythmic_regularity": float(compute_rhythmic_regularity(segment, sample_rate, bpm=segment_bpm, hop_length=hop_length)),
                "rhythmic_activity": window_values["rhythmic_activity"],
                "baseline_energy_score": window_values["baseline_energy_score"],
                "energy_v2": window_values["energy_v2"],
                "local_energy_curve": window_values["local_energy_curve"],
                "energy_v2_movement": float(np.mean(selected_movement)) if selected_movement.size else 0.0,
            }
        )

    return results


def build_rms_time_axis(rms_values, sample_rate, hop_length=DEFAULT_HOP_LENGTH):
    """Convert frame positions into time values in seconds."""
    frame_numbers = np.arange(len(rms_values))
    return librosa.frames_to_time(frame_numbers, sr=sample_rate, hop_length=hop_length)
