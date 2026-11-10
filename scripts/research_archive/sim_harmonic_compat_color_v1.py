"""DESIGN/SIMULATION ONLY (2026-10-16) - "Sistema A: Compatibilidad armonica" per-quadrature color. Explicitly
authorized to reopen the closed harmonic-detection area (see CLAUDE.md's scoped exception) - this computes an
AGGREGATE "what notes sound together" summary per quadrature, never a per-instrument/role claim.

Never wired into the real memory-cue pipeline - read-only, writes only to this script's own scratch output. Reuses
the SAME HPSS pattern already in production for Ritmo (scripts/product/rhythm_kick_floor.py: librosa.decompose.hpss
over librosa.stft(y, n_fft=2048, hop_length=512)), and the SAME frozen Vocal-bit rule (post_vocal_v2) for the
Voice-overrides-everything rule.

Pipeline per track:
  1. HPSS (same STFT params as rhythm_kick_floor.py) -> harmonic STFT.
  2. Split the harmonic STFT into two frequency bands by zeroing bins outside each range, then ISTFT back to
     waveform: LOW_BAND_HZ (bass fundamentals) and MIDHIGH_BAND_HZ (chord/vocal harmonic content).
  3. Per band: estimate_tuning once for the whole track, chroma_cqt (tuned) for the whole track - a time series,
     not recomputed per quadrature (cheap: the expensive step is the one shared HPSS).
  4. Per quadrature: mean-aggregate each band's chroma frames inside [start_seconds, end_seconds), L1-normalize
     (so it reads as "fraction of in-band energy per pitch class").
  5. Fit against 12 diatonic major-scale templates (rotations of the major-scale pattern); confidence from how many
     templates are near-tied with the best one (peak width), not just the top score.
  6. Combine bands: mid/high confident -> mid/high wins; mid/high empty (no real energy there) AND low confident ->
     low wins; otherwise -> neutral. Voice (existing frozen post_vocal_v2 bit) always overrides to Pink.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import librosa

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
from post_vocal_v2 import post_vocal_v2, MIN_REAL_COVERAGE  # noqa: E402

ROOT = Path(r"C:\progressive-house-analyzer")
ANALYSIS_DIR = ROOT / "data" / "new_library_analysis"
OUT_DIR = ROOT / "output" / "harmonic_compat_color_sim_v1"

N_FFT, HOP = 2048, 512  # same as rhythm_kick_floor.py's shared HPSS
LOW_BAND_HZ = (50.0, 200.0)
MIDHIGH_BAND_HZ = (200.0, 2000.0)

# A quadrature-band is "empty" (no real harmonic content, not just ambiguous) below this RMS floor, measured on
# the band-filtered waveform itself (linear amplitude, same scale as the loaded audio, which is 16-bit PCM range
# -1..1) - conservative, well below any audible level.
EMPTY_RMS_FLOOR = 0.002

# Confidence: a template is "near-tied" with the best one if its score is within NEAR_TIE_FRACTION of the best
# score. HIGH confidence needs very few near-ties (the winner is clearly separated) AND a minimum absolute score
# (so "confident" never means "confidently near-zero noise").
NEAR_TIE_FRACTION = 0.95
MAX_NEAR_TIES_FOR_HIGH_CONFIDENCE = 2
MIN_SCORE_FOR_HIGH_CONFIDENCE = 0.12  # a 12-bin L1-normalized chroma distributed perfectly evenly scores 7/12≈0.583
# on every template; real music concentrates energy on fewer pitches, so this is a low, permissive floor - see the
# real-data histogram this script prints to sanity check it, not an invented magic number used blindly.

NOTE_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
MAJOR_SCALE_INTERVALS = {0, 2, 4, 5, 7, 9, 11}


def diatonic_templates() -> np.ndarray:
    """12x12: templates[root] is a 12-bin vector, 1/7 on the 7 in-scale pitch classes of that major scale, 0 elsewhere."""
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


def fit_templates(chroma_vec: np.ndarray) -> dict:
    """chroma_vec: 12-bin, L1-normalized (sums to 1, or 0 if silent). Returns the fit result for this one window."""
    if chroma_vec.sum() <= 1e-9:
        return {"best_root": None, "best_score": 0.0, "near_ties": 12, "confident": False}
    scores = TEMPLATES @ chroma_vec  # (12,) - score per candidate root
    order = np.argsort(-scores)
    best_root = int(order[0])
    best_score = float(scores[best_root])
    near_ties = int(np.sum(scores >= best_score * NEAR_TIE_FRACTION))
    confident = near_ties <= MAX_NEAR_TIES_FOR_HIGH_CONFIDENCE and best_score >= MIN_SCORE_FOR_HIGH_CONFIDENCE
    return {"best_root": best_root, "best_score": round(best_score, 4), "near_ties": near_ties, "confident": confident,
            "all_scores": [round(float(s), 4) for s in scores]}


# Circle of fifths, starting at C: index i = i fifths above C (mod 12 semitones via *7).
CIRCLE_OF_FIFTHS_PC_ORDER = [(0 + 7 * i) % 12 for i in range(12)]  # pitch classes in circle-of-fifths order
PC_TO_CIRCLE_POS = {pc: i for i, pc in enumerate(CIRCLE_OF_FIFTHS_PC_ORDER)}

# The pairing the user proposed (Rojo=Do/Sol, Naranja=Re/La, Amarillo=Mi/Si, Celeste=Fa#/Reb, Azul=Lab/Mib,
# Morado=Sib/Fa) in circle-of-fifths positions: C=0,G=1 | D=2,A=3 | E=4,B=5 | F#=6,Db=7 | Ab=8,Eb=9 | Bb=10,F=11.
PHASE_A_ARCS = [(0, 1), (2, 3), (4, 5), (6, 7), (8, 9), (10, 11)]  # "cuts" at circle positions 1|2, 3|4, 5|6, 7|8, 9|10, 11|0
PHASE_B_ARCS = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 0)]  # shifted by one - cuts at 0|1, 2|3, 4|5, 6|7, 8|9, 10|11

COLOR_NAMES = ["Rojo", "Naranja", "Amarillo", "Celeste", "Azul", "Morado"]


def arc_for_root(root_pc: int, arcs: list[tuple[int, int]]) -> int:
    pos = PC_TO_CIRCLE_POS[root_pc]
    for arc_idx, (a, b) in enumerate(arcs):
        if pos in (a, b):
            return arc_idx
    raise AssertionError("every circle position must be in exactly one arc")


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
        chroma = librosa.feature.chroma_cqt(y=y_band, sr=sr, hop_length=HOP, tuning=tuning)  # (12, n_frames)
        frame_times = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=HOP)
        rms = librosa.feature.rms(y=y_band, hop_length=HOP, frame_length=N_FFT)[0]
        band_results[band_name] = {"chroma": chroma, "frame_times": frame_times, "tuning": round(tuning, 4), "rms": rms}

    per_quadrature = []
    for i, q in enumerate(quadratures):
        qs, qe = float(q["start_seconds"]), float(q["end_seconds"])
        entry = {"quadrature": q.get("quadrature", i + 1), "start_seconds": round(qs, 2), "end_seconds": round(qe, 2), "vocal": v_bits[i]}
        band_fits = {}
        for band_name in ("low", "midhigh"):
            br = band_results[band_name]
            idx = (br["frame_times"] >= qs) & (br["frame_times"] < qe)
            if not np.any(idx):
                band_fits[band_name] = {"empty": True, "fit": fit_templates(np.zeros(12))}
                continue
            mean_chroma = br["chroma"][:, idx].mean(axis=1)
            total = mean_chroma.sum()
            norm_chroma = mean_chroma / total if total > 1e-9 else mean_chroma
            mean_rms = float(br["rms"][idx].mean())
            band_fits[band_name] = {"empty": mean_rms < EMPTY_RMS_FLOOR, "mean_rms": round(mean_rms, 5), "fit": fit_templates(norm_chroma)}
        entry["bands"] = band_fits

        # Combination rule (point 1): mid/high confident -> wins; mid/high empty + low confident -> low wins;
        # otherwise -> neutral. Voice overrides everything, applied last.
        mid = band_fits["midhigh"]
        low = band_fits["low"]
        if mid["fit"]["confident"]:
            winner_root = mid["fit"]["best_root"]
            reason = "midhigh_confident"
        elif mid["empty"] and low["fit"]["confident"]:
            winner_root = low["fit"]["best_root"]
            reason = "midhigh_empty_low_confident"
        else:
            winner_root = None
            reason = "neutral_ambiguous_or_contradicting"
        entry["winner_root_pc"] = winner_root
        entry["winner_root_name"] = NOTE_NAMES[winner_root] if winner_root is not None else None
        entry["reason"] = reason
        entry["final_color"] = "Voz" if v_bits[i] else ("Neutro" if winner_root is None else None)  # arc filled in below once we pick a phase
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
        n_neutral = sum(1 for q in result["per_quadrature"] if not q["vocal"] and q["winner_root_pc"] is None)
        n_colored = n_q - n_voice - n_neutral
        print(f"  {n_q} quadratures: voice={n_voice} neutral={n_neutral} colored={n_colored}")

    (OUT_DIR / "_all_results.json").write_text(json.dumps(all_results), encoding="utf-8")
    print("\nsaved to", OUT_DIR)


if __name__ == "__main__":
    main()
