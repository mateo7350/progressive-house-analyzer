"""DESIGN/SIMULATION ONLY (2026-10-16) - "Sistema A" v2, with the 3 corrections from the v1 diagnostic:
  a. Energy-weighted chroma aggregation: chroma_cqt(norm=None) (raw per-frame energy, not per-frame-normalized),
     each frame weighted by its own total energy when averaged over a quadrature - so silent gaps between notes
     (real rests, or quiet passages) don't dilute real sounding moments the way an unweighted mean of
     already-per-frame-normalized chroma does.
  b. Rescaled score: s' = (s - 1/12) / (1/7 - 1/12), mapping the theoretical floor (perfectly flat chroma, no
     tonal concentration at all) to 0 and the theoretical ceiling (all energy on exactly the 7 in-scale pitch
     classes) to 1 - replaces v1's uncalibrated absolute-score floor (0.12), which a synthetic ground-truth
     C-major melody test showed was higher than even a clean, known-correct signal ever reaches (see
     docs/harmonic_compat_color_v1_v2_diagnostic... the real diagnostic is this script + the synthetic WAV test,
     not reproduced as its own doc file - this IS the record).
  c. Confidence measured per ARC (2 circle-of-fifths-adjacent positions), not per individual root: a near-tie
     between circle-ADJACENT roots (e.g. C and G, which share 6 of 7 scale notes) is expected and not a sign of
     real ambiguity; the real ambiguity signal is a near-tie between NON-adjacent roots (different arcs).

Still never wired into the real pipeline - read-only, writes only to this script's own output dir.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import librosa

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
from post_vocal_v2 import post_vocal_v2  # noqa: E402

ROOT = Path(r"C:\progressive-house-analyzer")
ANALYSIS_DIR = ROOT / "data" / "new_library_analysis"
OUT_DIR = ROOT / "output" / "harmonic_compat_color_sim_v2"

N_FFT, HOP = 2048, 512
LOW_BAND_HZ = (50.0, 200.0)
MIDHIGH_BAND_HZ = (200.0, 2000.0)
EMPTY_RMS_FLOOR = 0.002

FLOOR_SCORE = 1 / 12  # perfectly flat chroma - no tonal concentration
CEIL_SCORE = 1 / 7  # all energy on exactly the 7 in-scale pitch classes

# Arc-level confidence (correction c): near-tie fraction/threshold now apply to the 6 ARC scores, not 12 root
# scores. Starts permissive (near_ties<=1 = totally unambiguous winner arc); the real-data run reports the full
# histogram so this can be recalibrated honestly, same as v1's own near-tie histogram was used to show 0.12 was
# miscalibrated.
NEAR_TIE_FRACTION = 0.95
MAX_NEAR_TIES_FOR_HIGH_CONFIDENCE = 1
MIN_RESCALED_SCORE_FOR_HIGH_CONFIDENCE = 0.05  # on the NEW 0..1 scale, a low floor - the real-data histogram below
# is what actually calibrates this, not a reused guess from v1.

NOTE_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MAJOR_SCALE_INTERVALS = {0, 2, 4, 5, 7, 9, 11}

CIRCLE_OF_FIFTHS_PC_ORDER = [(0 + 7 * i) % 12 for i in range(12)]
PC_TO_CIRCLE_POS = {pc: i for i, pc in enumerate(CIRCLE_OF_FIFTHS_PC_ORDER)}
# Phase B (the better-balanced option found in the v1 real-data check): arcs = (G,D),(A,E),(B,F#),(Db,Ab),(Eb,Bb),(F,C)
ARCS = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 0)]
ARC_NAMES = ["Naranja(G/D)", "Amarillo(A/E)", "Celeste(B/F#)", "Azul(Db/Ab)", "Morado(Eb/Bb)", "Rojo(F/C)"]


def diatonic_templates() -> np.ndarray:
    t = np.zeros((12, 12))
    for root in range(12):
        for pc in range(12):
            if (pc - root) % 12 in MAJOR_SCALE_INTERVALS:
                t[root, pc] = 1.0 / 7.0
    return t


TEMPLATES = diatonic_templates()


def band_filtered_waveform(harm_stft: np.ndarray, sr: float, lo_hz: float, hi_hz: float) -> np.ndarray:
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    mask = (freqs >= lo_hz) & (freqs < hi_hz)
    filtered = harm_stft * mask[:, None]
    return librosa.istft(filtered, hop_length=HOP)


def rescale(score: float) -> float:
    return (score - FLOOR_SCORE) / (CEIL_SCORE - FLOOR_SCORE)


def fit_arcs(root_scores_rescaled: np.ndarray) -> dict:
    """root_scores_rescaled: 12 rescaled per-root scores, indexed by PITCH CLASS (0=C,1=Db,...,matching
    NOTE_NAMES/TEMPLATES). ARCS is indexed by CIRCLE-OF-FIFTHS POSITION (0=C,1=G,2=D,...) - a real bug here
    (indexing root_scores_rescaled directly by circle position, treating the two index spaces as interchangeable)
    was caught via a real example where the reported winner root (by pitch class) did not belong to the reported
    winner arc. CIRCLE_OF_FIFTHS_PC_ORDER[pos] converts a circle position to its pitch class before indexing."""
    arc_scores = np.array([max(root_scores_rescaled[CIRCLE_OF_FIFTHS_PC_ORDER[a]], root_scores_rescaled[CIRCLE_OF_FIFTHS_PC_ORDER[b]]) for a, b in ARCS])
    order = np.argsort(-arc_scores)
    best_arc = int(order[0])
    best_score = float(arc_scores[best_arc])
    if best_score <= 0:
        return {"best_arc": None, "best_score": round(best_score, 4), "near_ties": 6, "confident": False, "arc_scores": [round(float(s), 4) for s in arc_scores]}
    near_ties = int(np.sum(arc_scores >= best_score * NEAR_TIE_FRACTION))
    confident = near_ties <= MAX_NEAR_TIES_FOR_HIGH_CONFIDENCE and best_score >= MIN_RESCALED_SCORE_FOR_HIGH_CONFIDENCE
    return {"best_arc": best_arc, "best_score": round(best_score, 4), "near_ties": near_ties, "confident": confident,
            "arc_scores": [round(float(s), 4) for s in arc_scores]}


def band_fit(mean_chroma_energy_weighted: np.ndarray) -> dict:
    """mean_chroma_energy_weighted: 12-bin RAW (unnormalized) energy-weighted mean chroma for one quadrature/band."""
    total = mean_chroma_energy_weighted.sum()
    if total <= 1e-9:
        root_scores = np.zeros(12)
    else:
        norm_chroma = mean_chroma_energy_weighted / total
        root_scores = TEMPLATES @ norm_chroma
    rescaled = np.array([rescale(s) for s in root_scores])
    best_root = int(np.argmax(root_scores)) if total > 1e-9 else None
    result = fit_arcs(rescaled)
    result["best_root"] = best_root
    result["best_root_name"] = NOTE_NAMES[best_root] if best_root is not None else None
    result["raw_root_scores"] = [round(float(s), 4) for s in root_scores]
    result["rescaled_root_scores"] = [round(float(s), 4) for s in rescaled]
    return result


def process_track(track_id: str, audio_path: str) -> dict:
    quad_payload = json.loads((ANALYSIS_DIR / track_id / "quadratures.json").read_text(encoding="utf-8"))
    quadratures = quad_payload["quadratures"]

    native_path = ANALYSIS_DIR / track_id / "vocal_native.json"
    native = json.loads(native_path.read_text(encoding="utf-8")).get("native", []) if native_path.is_file() else []
    v_bits, _ = post_vocal_v2(native, quadratures) if native else ([0] * len(quadratures), [])

    y, sr = librosa.load(audio_path, sr=None, mono=True)
    stft = librosa.stft(y, n_fft=N_FFT, hop_length=HOP)
    harm, _perc = librosa.decompose.hpss(stft)

    band_results = {}
    for band_name, (lo, hi) in (("low", LOW_BAND_HZ), ("midhigh", MIDHIGH_BAND_HZ)):
        y_band = band_filtered_waveform(harm, sr, lo, hi)
        tuning = float(librosa.estimate_tuning(y=y_band, sr=sr))
        chroma = librosa.feature.chroma_cqt(y=y_band, sr=sr, hop_length=HOP, tuning=tuning, norm=None)  # correction (a): raw energy, not per-frame-normalized
        frame_times = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=HOP)
        frame_energy = chroma.sum(axis=0)  # per-frame total energy, used as the aggregation weight
        band_results[band_name] = {"chroma": chroma, "frame_times": frame_times, "frame_energy": frame_energy, "tuning": round(tuning, 4)}

    per_quadrature = []
    for i, q in enumerate(quadratures):
        qs, qe = float(q["start_seconds"]), float(q["end_seconds"])
        entry = {"quadrature": q.get("quadrature", i + 1), "start_seconds": round(qs, 2), "end_seconds": round(qe, 2), "vocal": v_bits[i]}
        band_fits = {}
        for band_name in ("low", "midhigh"):
            br = band_results[band_name]
            idx = (br["frame_times"] >= qs) & (br["frame_times"] < qe)
            if not np.any(idx):
                band_fits[band_name] = {"empty": True, "fit": band_fit(np.zeros(12))}
                continue
            weights = br["frame_energy"][idx]
            weight_sum = weights.sum()
            if weight_sum <= 1e-9:
                mean_chroma = np.zeros(12)
            else:
                mean_chroma = (br["chroma"][:, idx] * weights).sum(axis=1) / weight_sum  # correction (a): energy-weighted mean
            band_fits[band_name] = {"empty": bool(weight_sum <= 1e-9), "fit": band_fit(mean_chroma)}
        entry["bands"] = band_fits

        mid = band_fits["midhigh"]
        low = band_fits["low"]
        if mid["fit"]["confident"]:
            winner_arc, reason = mid["fit"]["best_arc"], "midhigh_confident"
        elif mid["empty"] and low["fit"]["confident"]:
            winner_arc, reason = low["fit"]["best_arc"], "midhigh_empty_low_confident"
        else:
            winner_arc, reason = None, "neutral_ambiguous_or_contradicting"
        entry["winner_arc"] = winner_arc
        entry["winner_arc_name"] = ARC_NAMES[winner_arc] if winner_arc is not None else None
        entry["reason"] = reason
        per_quadrature.append(entry)

    return {"track_id": track_id, "audio_path": audio_path, "duration_seconds": round(len(y) / sr, 1), "per_quadrature": per_quadrature}


def main():
    tracks = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_results = []
    for t in tracks:
        print(f"processing {t['track_id']} ({t['audio_path']}) ...", flush=True)
        result = process_track(t["track_id"], t["audio_path"])
        all_results.append(result)
        (OUT_DIR / f"{t['track_id']}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        n_q = len(result["per_quadrature"])
        n_voice = sum(1 for q in result["per_quadrature"] if q["vocal"])
        n_neutral = sum(1 for q in result["per_quadrature"] if not q["vocal"] and q["winner_arc"] is None)
        n_colored = n_q - n_voice - n_neutral
        print(f"  {n_q} quadratures: voice={n_voice} neutral={n_neutral} colored={n_colored}")

    (OUT_DIR / "_all_results.json").write_text(json.dumps(all_results), encoding="utf-8")
    print("\nsaved to", OUT_DIR)


if __name__ == "__main__":
    main()
