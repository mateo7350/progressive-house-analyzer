"""Prepare frozen-signal DEV/HOLDOUT audible calibration; never derives theta."""
from __future__ import annotations

import argparse
import html
import json
import os
from importlib.metadata import version
from pathlib import Path

import librosa
import numpy as np
import pyloudnorm as pyln
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "harmonic_multitrack_validation_v1"
OUT = ROOT / "output" / "harmonic_global_threshold_poc_v1"
TARGET_LUFS = -23.0
PYLOUDNORM_VERSION = version("pyloudnorm")
N_FFT, HOP, CUTOFF = 2048, 512, 150.0
TRACKS = [
    {"id": "rezident", "name": "Rezident — It's All On You", "audio": ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav", "lattice": ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json", "timing_key": "beat_times_seconds", "split": "dev"},
    {"id": "mos", "name": "M.O.S. & Michael Simon — Without You (Quivver Extended Remix)", "audio": ROOT / "audio" / "audios4" / "M.O.S. & Michael Simon - Without You (Quivver Extended Remix).wav", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "M.O.S. & Michael Simon - Without You (Quivver Extended Remix).json", "timing_key": "beat_times", "split": "dev"},
    {"id": "yashar", "name": "Yashar — One Step Closer", "audio": ROOT / "audio" / "audios4" / "Yashar - One Step Closer.wav", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "Yashar - One Step Closer.json", "timing_key": "beat_times", "split": "dev"},
    {"id": "lane8", "name": "Lane 8 & Jyll — Stay Still / A Little While", "audio": ROOT / "audio" / "audios4" / "lane_8__jyll___stay_still__a_little_while.mp3", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "lane_8__jyll___stay_still__a_little_while.json", "timing_key": "beat_times", "split": "holdout"},
    {"id": "dixieland", "name": "Will DeKeizer — Dixieland", "audio": ROOT / "audio" / "audios4" / "Will DeKeizer - Dixieland.mp3", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "Will DeKeizer - Dixieland.json", "timing_key": "beat_times", "split": "holdout"},
]


def beats_for(track: dict) -> np.ndarray:
    doc = json.loads(track["lattice"].read_text(encoding="utf-8"))
    return np.asarray(doc["timing"][track["timing_key"]] if "timing" in doc else doc[track["timing_key"]], dtype=float)


def process(track: dict) -> None:
    out = OUT / "tracks" / track["id"]
    out.mkdir(parents=True, exist_ok=True)
    master, sr = librosa.load(track["audio"], sr=None, mono=True)
    meter = pyln.Meter(sr)
    integrated_lufs = float(meter.integrated_loudness(master))
    gain_db = TARGET_LUFS - integrated_lufs
    gain_linear = float(10 ** (gain_db / 20))
    # Reuse validated HPSS+150 Hz solo: uniform pre-HPSS gain is propagated unchanged.
    source_solo = SOURCE / track["id"] / "MID_HIGH_HARMONIC_SOLO.wav"
    solo, solo_sr = sf.read(source_solo, dtype="float32")
    if solo_sr != sr:
        raise ValueError(f"Sample-rate mismatch for {track['id']}: {sr} vs {solo_sr}")
    normalized_solo = solo * gain_linear
    sf.write(out / "MID_HIGH_HARMONIC_SOLO_LUFS23.wav", normalized_solo, sr, subtype="FLOAT")
    rms = librosa.feature.rms(y=normalized_solo, frame_length=N_FFT, hop_length=HOP)[0]
    frames = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=HOP, n_fft=N_FFT)
    beats = beats_for(track)
    starts = beats[np.arange(0, len(beats) - 31, 32)]
    evidence = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else beats[i * 32 + 31]
        values = rms[(frames >= start) & (frames < end)]
        amp = float(np.median(values))
        evidence.append({"track_id": track["id"], "track": track["name"], "split": track["split"], "quadrature": i + 1,
                         "start_seconds": float(start), "end_seconds": float(end), "amp_q": amp,
                         "E_q_db": float(20 * np.log10(max(amp, np.finfo(float).eps)))} )
    result = {"track": track["name"], "split": track["split"], "audio": str(track["audio"]), "grid": str(track["lattice"]),
              "normalization": {"implementation": "pyloudnorm.Meter.integrated_loudness; constant linear gain", "package_version": PYLOUDNORM_VERSION, "target_lufs": TARGET_LUFS, "input_integrated_lufs": integrated_lufs, "gain_db": gain_db, "gain_linear": gain_linear},
              "signal": {"source": str(source_solo), "pipeline": "validated HPSS harmonic -> high-pass 150 Hz -> framewise RMS", "n_fft": N_FFT, "hop_length": HOP},
              "quadratures": evidence}
    (out / "evidence.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    np.savez_compressed(out / "evidence.npz", frame_times_seconds=frames, h=rms, E_q_db=np.asarray([x["E_q_db"] for x in evidence]))


def select_distributed(rows: list[dict], count: int) -> list[dict]:
    ordered = sorted(rows, key=lambda r: (r["E_q_db"], r["track_id"], r["quadrature"]))
    indices = np.rint(np.linspace(0, len(ordered) - 1, count)).astype(int)
    selected = []
    for rank, index in enumerate(indices, 1):
        item = dict(ordered[int(index)])
        item["global_rank_ascending"] = int(index + 1)
        item["selection_order"] = rank
        selected.append(item)
    return selected


def relative(source: Path, target: Path) -> str:
    return Path(os.path.relpath(target, source)).as_posix()


def audit_page(split: str, samples: list[dict]) -> str:
    payload = []
    for s in samples:
        source = OUT / "tracks" / s["track_id"] / "MID_HIGH_HARMONIC_SOLO_LUFS23.wav"
        payload.append({**s, "audio": relative(OUT, source)})
    data = json.dumps(payload, separators=(",", ":"))
    title = "DEV — human calibration" if split == "dev" else "HOLDOUT — frozen-threshold validation preparation"
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Harmonic {title}</title><style>body{{font:16px system-ui;max-width:800px;margin:32px;background:#10131a;color:#eef3fb}}button{{padding:9px 14px;margin:4px;border:1px solid #50617b;border-radius:5px;background:#26334b;color:#fff;cursor:pointer}}button.sel{{background:#287153}}#meta{{color:#b4c2d4;margin:14px 0}}#question{{font-size:20px;padding:16px;background:#192434;border-left:3px solid #77d4ef;margin:14px 0}}#status{{color:#b8c8da}}audio{{width:100%}}</style><body><h1>{title}</h1><p>Escuchá sólo el audio aislado. No identifiques instrumentos, acordes, pads ni melodías.</p><div id="meta"></div><audio id="audio" controls></audio><div id="question">¿Se escucha contenido sostenido claro?</div><button id="yes">SÍ</button><button id="no">NO</button><button id="prev">◀ Anterior</button><button id="next">Siguiente ▶</button><button id="export">EXPORTAR RESPUESTAS JSON</button><div id="status"></div><script>const S={data}, key='pha_harmonic_threshold_{split}_v1';let a=document.querySelector('#audio'),i=0,answers=JSON.parse(localStorage.getItem(key)||'{{}}'),timer;function render(){{let x=S[i];document.querySelector('#meta').textContent='Muestra '+(i+1)+' / '+S.length+' — '+x.track+' — Q'+String(x.quadrature).padStart(2,'0')+' — '+x.start_seconds.toFixed(1)+'–'+x.end_seconds.toFixed(1);a.src=x.audio;a.onloadedmetadata=()=>{{a.currentTime=x.start_seconds}};['yes','no'].forEach(id=>document.querySelector('#'+id).classList.toggle('sel',answers[x.selection_order]===id));document.querySelector('#status').textContent=answers[x.selection_order]?'Respuesta guardada localmente.':'Sin respuesta.'}}function answer(v){{answers[S[i].selection_order]=v;localStorage.setItem(key,JSON.stringify(answers));render()}}document.querySelector('#yes').onclick=()=>answer('yes');document.querySelector('#no').onclick=()=>answer('no');document.querySelector('#prev').onclick=()=>{{i=(i+S.length-1)%S.length;render()}};document.querySelector('#next').onclick=()=>{{i=(i+1)%S.length;render()}};a.ontimeupdate=()=>{{if(a.currentTime>=S[i].end_seconds){{a.pause();a.currentTime=S[i].end_seconds}}}};document.querySelector('#export').onclick=()=>{{let result=S.map(x=>({{...x,human_answer:answers[x.selection_order]||null}}));let u=URL.createObjectURL(new Blob([JSON.stringify(result,null,2)],{{type:'application/json'}}));let l=document.createElement('a');l.href=u;l.download='harmonic_{split}_responses.json';l.click();URL.revokeObjectURL(u)}};render();</script></body></html>'''


def finalize() -> None:
    all_rows = []
    norm = []
    for track in TRACKS:
        path = OUT / "tracks" / track["id"] / "evidence.json"
        if not path.is_file():
            raise FileNotFoundError(f"Track has not been prepared: {track['id']}")
        doc = json.loads(path.read_text(encoding="utf-8"))
        all_rows += doc["quadratures"]
        norm.append({"track": doc["track"], "split": doc["split"], **doc["normalization"]})
    dev = select_distributed([r for r in all_rows if r["split"] == "dev"], 12)
    holdout = select_distributed([r for r in all_rows if r["split"] == "holdout"], 8)
    metadata = {"status": "AWAITING_DEV_HUMAN_LABELS", "theta_global": None, "normalization": {"target_lufs": TARGET_LUFS, "gain_only": True, "package": "pyloudnorm", "version": PYLOUDNORM_VERSION}, "track_normalization": norm, "dev_samples": dev, "holdout_samples": holdout}
    (OUT / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    (OUT / "dev.html").write_text(audit_page("dev", dev), encoding="utf-8")
    (OUT / "holdout.html").write_text(audit_page("holdout", holdout), encoding="utf-8")
    report = "# Harmonic global threshold POC V1 — preparation\n\nStatus: awaiting DEV human labels. Theta has not been computed.\n\nPipeline is frozen: integrated LUFS gain to -23 LUFS, validated HPSS harmonic + 150 Hz high-pass, framewise RMS; E_q is 20log10(median RMS per product quadrature). No threshold, state, spectral flatness, or per-track quantile normalization exists in this preparation.\n\nDEV and HOLDOUT sample selection is mechanical global rank spacing by E_q, saved in metadata.json.\n"
    (OUT / "report.md").write_text(report, encoding="utf-8")


def apply_dev_responses(path: Path) -> None:
    metadata_path = OUT / "metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    original = {x["selection_order"]: x for x in metadata["dev_samples"]}
    answers = json.loads(path.read_text(encoding="utf-8"))
    if len(answers) != len(original):
        raise ValueError("Response count does not match the 12 frozen DEV samples")
    rows = []
    for answer in answers:
        key = answer.get("selection_order")
        sample = original.get(key)
        if sample is None or any(answer.get(field) != sample.get(field) for field in ("track_id", "quadrature", "E_q_db")):
            raise ValueError(f"Response does not match frozen DEV evidence at selection_order={key}")
        label = str(answer.get("human_answer", "")).lower()
        if label not in {"yes", "no"}:
            raise ValueError(f"Missing or invalid DEV answer at selection_order={key}")
        rows.append({**sample, "human_label": label})
    rows.sort(key=lambda x: x["E_q_db"])
    yes = [x for x in rows if x["human_label"] == "yes"]
    no = [x for x in rows if x["human_label"] == "no"]
    result = {"source_response_file": str(path), "ordered_dev": rows, "yes_count": len(yes), "no_count": len(no), "largest_NO": None, "smallest_YES": None, "gap_db": None, "theta_global": None, "status": None}
    if not no:
        result["status"] = "CALIBRATION_INCOMPLETE_NO_NO_RESPONSES"
    elif not yes:
        result["status"] = "CALIBRATION_INCOMPLETE_NO_YES_RESPONSES"
    else:
        largest_no = max(x["E_q_db"] for x in no)
        smallest_yes = min(x["E_q_db"] for x in yes)
        result.update({"largest_NO": largest_no, "smallest_YES": smallest_yes, "gap_db": smallest_yes - largest_no})
        if largest_no < smallest_yes:
            result.update({"status": "CLEAN_SEPARATION", "theta_global": (largest_no + smallest_yes) / 2})
        else:
            result["status"] = "CALIBRATION_OVERLAP"
    metadata["status"] = result["status"]
    metadata["theta_global"] = result["theta_global"]
    metadata["dev_threshold_result"] = result
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    (OUT / "dev_threshold_result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    lines = ["# Harmonic global threshold POC V1 — DEV result", "", f"Status: `{result['status']}`.", "", "| Rank | Track | Q | E_q dB | Human |", "|---:|---|---:|---:|---|"]
    lines += [f"| {x['global_rank_ascending']} | {x['track']} | {x['quadrature']} | {x['E_q_db']:.6f} | {x['human_label'].upper()} |" for x in rows]
    lines += ["", "No threshold was calculated unless both response classes exist and are strictly separated."]
    (OUT / "dev_threshold_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--track", choices=[t["id"] for t in TRACKS])
    parser.add_argument("--finalize", action="store_true")
    parser.add_argument("--apply-dev-responses", type=Path)
    args = parser.parse_args()
    if args.apply_dev_responses:
        apply_dev_responses(args.apply_dev_responses)
    elif args.finalize:
        finalize()
    elif args.track:
        process(next(t for t in TRACKS if t["id"] == args.track))
    else:
        parser.error("use --track or --finalize")


if __name__ == "__main__":
    main()
