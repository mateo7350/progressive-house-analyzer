"""Level-invariant, uncombined Track Energy diagnostic candidates."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
from pathlib import Path

import numpy as np


N_FFT = 2048
HOP_LENGTH = 512
LOW_BAND_HZ = (30.0, 250.0)  # Existing master low-end POC convention; fixed only for this POC.
PERCENTILES = (70, 75, 80, 85, 90)
EPSILON = 1e-12
SCHEMA = "track_energy_poc_v1"


def source_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pipeline_signature() -> str:
    root = Path(__file__).resolve().parents[1]
    payload = {"schema": SCHEMA, "module": source_sha256(__file__), "audio_loader": source_sha256(root / "src" / "audio_loader.py"),
               "stft": {"n_fft": N_FFT, "hop_length": HOP_LENGTH, "representation": "linear magnitude"},
               "transient_impact": "quadrature p90(HPSS percussive frame RMS)/median(HPSS percussive frame RMS)",
               "low_frequency_ratio": {"band_hz": LOW_BAND_HZ, "formula": "band power/total STFT power per frame"},
               "spectral_flux": "L2(M[t]-M[t-1])/(L2(M[t])+L2(M[t-1])+epsilon)",
               "aggregation": "mean native-frame candidate values inside frozen cached quadrature",
               "librosa": importlib.metadata.version("librosa")}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _mean_or_zero(values: np.ndarray) -> float:
    return float(np.mean(values)) if len(values) else 0.0


def frame_candidates(audio: np.ndarray, sample_rate: int) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Return native frame times and three scale-invariant continuous candidates."""
    import librosa

    stft = librosa.stft(audio, n_fft=N_FFT, hop_length=HOP_LENGTH)
    magnitude = np.abs(stft).astype(float)
    _harmonic, percussive = librosa.decompose.hpss(stft)
    percussion_rms = np.sqrt(np.mean(np.abs(percussive).astype(float) ** 2, axis=0))
    frequencies = librosa.fft_frequencies(sr=sample_rate, n_fft=N_FFT)
    low_mask = (frequencies >= LOW_BAND_HZ[0]) & (frequencies <= LOW_BAND_HZ[1])
    total_power = np.sum(magnitude ** 2, axis=0)
    low_power = np.sum(magnitude[low_mask] ** 2, axis=0)
    low_ratio = np.divide(low_power, total_power, out=np.zeros_like(low_power), where=total_power > EPSILON)
    flux = np.zeros(magnitude.shape[1], dtype=float)
    if magnitude.shape[1] > 1:
        numerator = np.linalg.norm(magnitude[:, 1:] - magnitude[:, :-1], axis=0)
        denominator = np.linalg.norm(magnitude[:, 1:], axis=0) + np.linalg.norm(magnitude[:, :-1], axis=0)
        flux[1:] = np.divide(numerator, denominator + EPSILON, out=np.zeros_like(numerator), where=denominator > EPSILON)
    times = librosa.frames_to_time(np.arange(magnitude.shape[1]), sr=sample_rate, hop_length=HOP_LENGTH)
    return times, {"percussion_rms": percussion_rms, "low_frequency_ratio": low_ratio, "spectral_flux": flux}


def quadrature_features(frame_times: np.ndarray, values: dict[str, np.ndarray], quadratures: list[dict]) -> list[dict]:
    rows = []
    for quadrature in quadratures:
        start, end = float(quadrature["start_seconds"]), float(quadrature["end_seconds"])
        selected = (frame_times >= start) & (frame_times < end)
        percussion = values["percussion_rms"][selected]
        median = float(np.median(percussion)) if len(percussion) else 0.0
        impact = float(np.percentile(percussion, 90) / median) if median > EPSILON else 0.0
        rows.append({"quadrature": int(quadrature["quadrature"]), "start_seconds": start, "end_seconds": end,
                     "transient_impact": impact,
                     "low_frequency_ratio": _mean_or_zero(values["low_frequency_ratio"][selected]),
                     "spectral_flux": _mean_or_zero(values["spectral_flux"][selected])})
    return rows


def summarize_quadratures(rows: list[dict]) -> dict[str, dict[str, float]]:
    result = {}
    for key in ("transient_impact", "low_frequency_ratio", "spectral_flux"):
        values = np.asarray([row[key] for row in rows], dtype=float)
        if not np.all(np.isfinite(values)):
            raise ValueError(f"non-finite {key}")
        result[key] = {f"p{percentile}": float(np.percentile(values, percentile)) for percentile in PERCENTILES}
    return result


def average_ranks(values: list[float]) -> np.ndarray:
    values = np.asarray(values, dtype=float)
    order = np.argsort(values, kind="mergesort")
    ranks = np.empty(len(values), dtype=float)
    cursor = 0
    while cursor < len(values):
        end = cursor + 1
        while end < len(values) and values[order[end]] == values[order[cursor]]:
            end += 1
        ranks[order[cursor:end]] = ((cursor + 1) + end) / 2.0
        cursor = end
    return ranks


def spearman(left: list[float], right: list[float]) -> float:
    a, b = average_ranks(left), average_ranks(right)
    if len(a) < 2 or np.std(a) <= EPSILON or np.std(b) <= EPSILON:
        return 1.0
    return float(np.corrcoef(a, b)[0, 1])


def ranking_stability(records: list[dict], candidate: str) -> dict:
    values = {f"p{p}": [float(row[candidate][f"p{p}"]) for row in records] for p in PERCENTILES}
    rank_values = {key: average_ranks(value) for key, value in values.items()}
    correlations = {f"{left}_{right}": spearman(values[left], values[right])
                    for index, left in enumerate(values) for right in list(values)[index + 1:]}
    movements = np.ptp(np.vstack(list(rank_values.values())), axis=0)
    p80 = values["p80"]
    order = np.argsort(p80, kind="mergesort")
    return {"candidate": candidate, "spearman": correlations, "min_spearman": min(correlations.values()),
            "rank_movement_by_track": {records[index]["content_id"]: float(movements[index]) for index in range(len(records))},
            "median_rank_movement": float(np.median(movements)), "max_rank_movement": float(np.max(movements)),
            "p80_bottom_content_id": records[int(order[0])]["content_id"], "p80_top_content_id": records[int(order[-1])]["content_id"]}


def p80_ranking(records: list[dict], candidate: str) -> list[dict]:
    ordered = sorted(records, key=lambda row: (float(row[candidate]["p80"]), row["content_id"]))
    ranks = average_ranks([row[candidate]["p80"] for row in ordered])
    count = len(ordered)
    result = []
    for row, rank in zip(ordered, ranks):
        result.append({**row, "p80_rank": float(rank), "p80_percentile": 100 * (rank - 1) / (count - 1) if count > 1 else 0.0})
    return result


def pairwise_candidates(records: list[dict], candidate: str) -> list[dict]:
    ordered = p80_ranking(records, candidate)
    pairs = []
    for phase, positions in (("discovery", ((0, -1), (1, -2), (2, -3))),
                             ("validation", ((5, 15), (6, 16), (7, 17)))):
        for number, (left, right) in enumerate(positions, 1):
            a, b = ordered[left], ordered[right]
            pairs.append({"candidate": candidate, "phase": phase, "pair": number,
                          "track_A": {key: a[key] for key in ("content_id", "artist", "title", "folder_path")},
                          "track_B": {key: b[key] for key in ("content_id", "artist", "title", "folder_path")},
                          "value_A": a[candidate]["p80"], "value_B": b[candidate]["p80"],
                          "rank_A": a["p80_rank"], "rank_B": b["p80_rank"],
                          "percentile_A": a["p80_percentile"], "percentile_B": b["p80_percentile"],
                          "difference": abs(a[candidate]["p80"] - b[candidate]["p80"]),
                          "question": "¿Cuál se siente más energético? A / B / Similar"})
    return pairs
