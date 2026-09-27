"""Resumable orchestration of the already-frozen H/V/R Memory Cue pipeline.

HISTORICAL (2026-09-27): not run by the app. It produced the frozen
output/memory_cue_library_preparation_v1/full_frozen_hvr_v1/ that the app
reads (rekordbox_sync.OLD_LIBRARY, vocal_questions.LIBRARY), and it imports
from scripts/research_archive/. Kept unchanged only so that output stays
reproducible. Its COLORS table is NOT the product color mapping - see the
note next to it.

This is deliberately an orchestration artifact: it does not alter frozen
thresholds, projection policy, colors, beat timing, or Rekordbox data.
Run ``vocal`` with the SVAD environment and ``harmonic``/``integrate`` with
the base environment.  Each stage is SHA-addressed and therefore resumable.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "memory_cue_library_preparation_v1" / "full_frozen_hvr_v1"
RANKED = ROOT / "output" / "memory_cue_library_preparation_v1" / "rhythm" / "frozen_rhythm_v1" / "ranked_tracks.csv"
R_CACHE = ROOT / "output" / "memory_cue_library_preparation_v1" / "rhythm" / "cache"
# NOT the product mapping: this older table disagrees with the audited
# src.rekordbox_memorycue_colors.PRODUCT_STATE_COLOR_BY_BITS on 6 of 8 states.
# Kept only to reproduce the frozen output's "color" labels, which the app
# ignores: it recomputes every cue colour from state_bits with the official
# table before showing or writing it. Never copy or import this table.
COLORS = {"000": "GREEN", "001": "AQUAMARINE", "100": "BLUE", "101": "PINK", "010": "RED", "011": "PURPLE", "110": "YELLOW", "111": "ORANGE"}
H_DELTA_DB, R_THRESHOLD = -18.0, 3.31250


def dump(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def records() -> list[dict]:
    import csv
    with RANKED.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def r_artifact(record: dict) -> dict:
    path = R_CACHE / record["sha256"] / "993c13dc5cf6f809edbb78224a19cd9414a364d456143341304d2201e68ca146.json"
    return json.loads(path.read_text(encoding="utf-8"))


def h_path(record: dict) -> Path:
    return OUT / "harmonic" / f"{record['sha256']}.json"


def v_path(record: dict) -> Path:
    return OUT / "vocal" / f"{record['sha256']}.json"


def harmonic() -> None:
    import librosa
    import pyloudnorm as pyln
    from scipy.signal import butter, sosfiltfilt
    for index, record in enumerate(records(), 1):
        target = h_path(record)
        if target.is_file() and json.loads(target.read_text(encoding="utf-8")).get("audio_sha256") == record["sha256"]:
            print(f"[{index}] H cache hit {record['track']}", flush=True); continue
        audio, sr = librosa.load(record["path"], sr=None, mono=True)
        gain_db = -23.0 - float(pyln.Meter(sr).integrated_loudness(audio))
        normalized = audio * float(10 ** (gain_db / 20))
        stft = librosa.stft(normalized, n_fft=2048, hop_length=512)
        harmonic_spec, _ = librosa.decompose.hpss(stft)
        component = librosa.istft(harmonic_spec, hop_length=512, length=len(normalized)).astype(np.float32)
        component = sosfiltfilt(butter(4, 150.0, btype="highpass", fs=sr, output="sos"), component).astype(np.float32)
        rms = librosa.feature.rms(y=component, frame_length=2048, hop_length=512)[0]
        frames = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=512, n_fft=2048)
        quadratures = []
        for q in r_artifact(record)["quadratures"]:
            values = rms[(frames >= float(q["start_seconds"])) & (frames < float(q["end_seconds"]))]
            amp = float(np.median(values)) if len(values) else 0.0
            quadratures.append({"quadrature": q["quadrature"], "start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"], "amp_q": amp, "E_q_db": float(20 * np.log10(max(amp, np.finfo(float).eps)))})
        dump(target, {"audio_sha256": record["sha256"], "path": record["path"], "pipeline": "frozen HPSS harmonic -> high-pass 150 Hz -> RMS; LUFS -23 constant gain", "normalization_gain_db": gain_db, "quadratures": quadratures})
        print(f"[{index}] H done {record['track']}", flush=True)


def vocal() -> None:
    sys.path.insert(0, str(ROOT / "scripts" / "research_archive"))
    from run_vocal_specialist_keums import MODEL_NAME, WEIGHTS, build_model, features, predict_feature
    model = build_model()
    checkpoint = sha(WEIGHTS)
    for index, record in enumerate(records(), 1):
        target = v_path(record)
        if target.is_file():
            cached = json.loads(target.read_text(encoding="utf-8"))
            if cached.get("audio_sha256") == record["sha256"] and cached.get("checkpoint_sha256") == checkpoint:
                print(f"[{index}] V cache hit {record['track']}", flush=True); continue
        native = predict_feature(model, features(Path(record["path"])))
        dump(target, {"audio_sha256": record["sha256"], "path": record["path"], "model_name": MODEL_NAME, "checkpoint_sha256": checkpoint, "native": native})
        print(f"[{index}] V done {record['track']}", flush=True)


def runs(rows: list[dict]) -> list[dict]:
    result, i = [], 0
    while i < len(rows):
        j = i + 1
        while j < len(rows) and rows[j]["state_bits"] == rows[i]["state_bits"]: j += 1
        result.append({"run": len(result) + 1, "start_quadrature": rows[i]["quadrature"], "end_quadrature": rows[j - 1]["quadrature"], "start_seconds": rows[i]["start_seconds"], "end_seconds": rows[j - 1]["end_seconds"], "state_bits": rows[i]["state_bits"], "color": rows[i]["color"], "quadrature_count": j - i})
        i = j
    return result


def integrate(*, cached_hv_only: bool = False) -> None:
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "scripts" / "product"))
    from build_v1_integrated_vm_poc import GAP, MIN_DUR, THRESHOLD, post_vocal
    from src.memory_cue_projection import project_state_runs
    prepared, failures, manual = [], [], []
    source_records = records()
    if cached_hv_only:
        source_records = [record for record in source_records if h_path(record).is_file() and v_path(record).is_file()]
    for index, record in enumerate(source_records, 1):
        target = OUT / "timelines" / f"{record['sha256']}.json"
        if target.is_file():
            existing = json.loads(target.read_text(encoding="utf-8"))
            prepared.append(existing); continue
        try:
            h, v, r = json.loads(h_path(record).read_text(encoding="utf-8")), json.loads(v_path(record).read_text(encoding="utf-8")), r_artifact(record)
            regions, _ = post_vocal(v["native"])
            peak = max(float(q["E_q_db"]) for q in h["quadratures"])
            by_h = {q["quadrature"]: q for q in h["quadratures"]}
            rows = []
            for rq in r["quadratures"]:
                hq = by_h[rq["quadrature"]]
                vocal_bit = int(any(begin <= float(rq["start_seconds"]) < end for begin, end in regions))
                harmonic_bit = int(float(hq["E_q_db"]) - peak >= H_DELTA_DB)
                rhythm_bit = int(float(rq["rhythm_activity"]) >= R_THRESHOLD)
                state = f"{harmonic_bit}{vocal_bit}{rhythm_bit}"
                rows.append({"quadrature": rq["quadrature"], "start_seconds": rq["start_seconds"], "end_seconds": rq["end_seconds"], "harmonic": harmonic_bit, "vocal": vocal_bit, "rhythm_loaded": rhythm_bit, "state_bits": state, "color": COLORS[state], "harmonic_E_q_db": hq["E_q_db"], "harmonic_peak_db": peak, "harmonic_relative_db": float(hq["E_q_db"]) - peak, "rhythm_activity": rq["rhythm_activity"]})
            state_runs = runs(rows)
            removed, cues = project_state_runs(state_runs, protect_vocal_transitions=True)
            result = {"content_id": record["content_id"], "track": record["track"], "path": record["path"], "audio_sha256": record["sha256"], "frozen_rules": {"harmonic_relative_threshold_db": H_DELTA_DB, "vocal_threshold": THRESHOLD, "vocal_postprocess": {"max_gap_to_merge_seconds": GAP, "min_region_duration_seconds": MIN_DUR}, "rhythm_loaded_threshold_events_per_beat": R_THRESHOLD, "initial_state_implicit": True, "vocal_transitions_protected": True}, "quadratures": rows, "state_runs": state_runs, "omitted_excursions": removed, "projected_cues": cues, "final_memory_cues": len(cues), "needs_manual_review": len(cues) > 10}
            dump(target, result); prepared.append(result)
            if result["needs_manual_review"]: manual.append(result)
            print(f"[{index}] timeline done {record['track']} ({len(cues)} cues)", flush=True)
        except Exception as error:
            failures.append({"track": record["track"], "path": record["path"], "stage": "integration", "error": f"{type(error).__name__}: {error}"})
            print(f"[{index}] integration failed {record['track']}: {error}", flush=True)
    dump(OUT / "summary.json", {"schema_version": "full_frozen_hvr_preparation_v1", "rekordbox_db_written": False, "fully_prepared": len(prepared), "preparation_failed": len(failures), "needs_manual_review": len(manual), "estimated_cues_excluding_manual": sum(x["final_memory_cues"] for x in prepared if not x["needs_manual_review"]), "tracks": prepared, "failures": failures})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=("harmonic", "vocal", "integrate"))
    parser.add_argument("--cached-hv-only", action="store_true", help="integrate only records with existing H and V cache files")
    args = parser.parse_args()
    if args.cached_hv_only and args.stage != "integrate":
        parser.error("--cached-hv-only applies only to integrate")
    if args.stage == "integrate":
        integrate(cached_hv_only=args.cached_hv_only)
    else:
        {"harmonic": harmonic, "vocal": vocal}[args.stage]()
