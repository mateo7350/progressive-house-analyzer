"""Raw diagnostic integration of the three frozen MVP bits on five existing tracks.

HISTORICAL (2026-09-27): not run by the app; it builds the frozen evidence in
output/three_bit_timeline_v1/ and imports from scripts/research_archive/.
Kept unchanged so that evidence stays reproducible. Its COLORS table is NOT
the product color mapping - see the note next to it.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "research_archive"))

from build_v1_integrated_vm_poc import GAP, MIN_DUR, THRESHOLD, post_vocal  # noqa: E402
OUT = ROOT / "output" / "three_bit_timeline_v1"
H_ROOT = ROOT / "output" / "harmonic_global_threshold_poc_v1"
R_ROOT = ROOT / "output" / "rhythm_loaded_poc_v2"
V_CANDIDATE = ROOT / "output" / "vocal_specialist_bakeoff1" / "candidate_a_results.json"
V_REZIDENT = ROOT / "output" / "v1_integrated_vm_poc" / "raw" / "vocal.json"

TRACKS = {
    "rezident": {"name": "Rezident — It's All On You", "lattice": ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json", "lattice_key": "beat_times_seconds", "vocal": "rezident"},
    "lane8": {"name": "Lane 8 & Jyll — Stay Still / A Little While", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "lane_8__jyll___stay_still__a_little_while.json", "lattice_key": "beat_times", "vocal": "lane_8__jyll___stay_still__a_little_while.mp3"},
    "mos": {"name": "M.O.S. & Michael Simon — Without You", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "M.O.S. & Michael Simon - Without You (Quivver Extended Remix).json", "lattice_key": "beat_times", "vocal": None},
    "yashar": {"name": "Yashar — One Step Closer", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "Yashar - One Step Closer.json", "lattice_key": "beat_times", "vocal": None},
    "dixieland": {"name": "Will DeKeizer — Dixieland", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "Will DeKeizer - Dixieland.json", "lattice_key": "beat_times", "vocal": "Will DeKeizer - Dixieland.mp3"},
}

# NOT the product mapping: this older table disagrees with the audited
# src.rekordbox_memorycue_colors.PRODUCT_STATE_COLOR_BY_BITS on 6 of 8 states.
# Kept only to reproduce the frozen evidence (and the colour labels it passed
# on to output/memory_cue_projection_v1/, which the app ignores: it recomputes
# every cue colour from state_bits with the official table). Never copy or
# import this table.
COLORS = {"000": "GREEN", "001": "AQUAMARINE", "100": "BLUE", "101": "PINK", "010": "RED", "011": "PURPLE", "110": "YELLOW", "111": "ORANGE"}
CSS_COLORS = {"GREEN": "#31b65b", "AQUAMARINE": "#25cdb4", "BLUE": "#3777dd", "PINK": "#e86eae", "RED": "#e64b4b", "PURPLE": "#9b59c8", "YELLOW": "#e2bc2d", "ORANGE": "#e88635"}


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dump(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def candidate_vocals() -> dict[str, list[dict]]:
    data = json.loads(V_CANDIDATE.read_text(encoding="utf-8"))
    return {row["track"]: row["native"] for row in data["tracks"]}


def infer_missing_vocals(track_id: str, audio: Path) -> list[dict]:
    """One necessary reuse of the frozen SingingVoiceDetection checkpoint per missing track."""
    target = OUT / "raw_vocal" / track_id / "vocal.json"
    if target.is_file():
        data = json.loads(target.read_text(encoding="utf-8"))
        if data.get("audio_sha256") == sha(audio):
            return data["native"]
    from run_vocal_specialist_keums import (CONTEXT, HOP, MEAN, MODEL_NAME, N_FFT, N_MELS, SAMPLE_RATE, STD, STRIDE, WEIGHTS, build_model, features, predict_feature)
    # This routine is called only twice; caller retains a model instance by closure.
    raise RuntimeError("internal model injection not configured")


def make_index(summary: list[dict]) -> None:
    cards = "".join(f"<li><a href='{row['id']}/timeline.html'>{html.escape(row['track'])}</a> — {row['quadratures']} quadratures; {row['state_runs']} state runs; {'≤10 PASS' if row['fits_10_memory_cues'] else '>10 FAIL'}.</li>" for row in summary)
    page = f'''<!doctype html><meta charset="utf-8"><title>3-bit Product Timeline V1</title><style>body{{font:16px system-ui;margin:36px;max-width:1000px;background:#10131a;color:#eef3fa}}a{{color:#67e8f9}}li{{margin:15px 0}}code{{color:#e2e8f0}}</style><h1>3-bit Product Timeline V1 — raw integration diagnostic</h1><p>Frozen bits only: <code>H | V | R</code>. A state run is consecutive quadratures with identical bits. No smoothing, hysteresis, merging, top-10 selection, cues, or DB write occurred.</p><ul>{cards}</ul>'''
    (OUT / "index.html").write_text(page, encoding="utf-8")


def make_track_timeline(track: dict, rows: list[dict], folder: Path) -> None:
    payload = json.dumps({"track": track["name"], "quadratures": rows, "colors": CSS_COLORS}, ensure_ascii=False, separators=(",", ":"))
    page = f'''<!doctype html><meta charset="utf-8"><title>{html.escape(track['name'])} — 3-bit timeline</title><style>body{{font:14px system-ui;margin:28px;max-width:1500px;background:#10131a;color:#eef3fa}}#timeline{{display:flex;min-height:130px;border:1px solid #46556c}}.q{{position:relative;min-width:32px;flex:1;border-right:1px solid #10131a;cursor:default}}.q span{{position:absolute;bottom:5px;left:3px;font-size:11px;color:#07111b;font-weight:700}}.q i{{position:absolute;top:4px;left:3px;font-style:normal;font-size:10px;color:#07111b}}#detail{{margin-top:14px;padding:12px;background:#192330;font-variant-numeric:tabular-nums}}.legend span{{display:inline-block;margin:4px 10px 4px 0;padding:4px 7px;color:#07111b;font-weight:700}}</style><h1>{html.escape(track['name'])}</h1><p>Raw frozen state per 32-beat quadrature: HARMONIC | VOCAL | RHYTHM_LOADED.</p><div id="timeline"></div><div id="detail">Hover a quadrature for its frozen values.</div><div class="legend" id="legend"></div><script>const D={payload},t=document.querySelector('#timeline'),d=document.querySelector('#detail');D.quadratures.forEach(q=>{{let e=document.createElement('div');e.className='q';e.style.background=D.colors[q.color];e.innerHTML='<i>Q'+String(q.quadrature).padStart(2,'0')+'</i><span>'+q.state_bits+'</span>';e.onmouseenter=()=>d.textContent='Q'+String(q.quadrature).padStart(2,'0')+' · '+q.start_seconds.toFixed(3)+'–'+q.end_seconds.toFixed(3)+' s · H='+q.harmonic+' V='+q.vocal+' R='+q.rhythm_loaded+' · '+q.state_bits+' '+q.color;t.append(e)}});Object.entries(D.colors).forEach(([name,color])=>{{let e=document.createElement('span');e.style.background=color;e.textContent=name;document.querySelector('#legend').append(e)}});</script>'''
    (folder / "timeline.html").write_text(page, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    h_final = json.loads((H_ROOT / "harmonic_final_calibration.json").read_text(encoding="utf-8"))
    r_final = json.loads((R_ROOT / "binary" / "rhythm_loaded_final_calibration.json").read_text(encoding="utf-8"))
    assert h_final["final_rule"]["delta_db"] == -18
    assert r_final["final_rule"]["threshold"] == 3.3125
    existing_vocal = candidate_vocals()
    rezident_vocal = json.loads(V_REZIDENT.read_text(encoding="utf-8"))["native"]

    # Initialize the frozen vocal model only if the two missing full-track outputs need it.
    missing = [track_id for track_id, cfg in TRACKS.items() if cfg["vocal"] is None and not (OUT / "raw_vocal" / track_id / "vocal.json").is_file()]
    model = None
    vocal_adapter = None
    if missing:
        from run_vocal_specialist_keums import (CONTEXT, HOP, MEAN, MODEL_NAME, N_FFT, N_MELS, SAMPLE_RATE, STD, STRIDE, WEIGHTS, build_model, features, predict_feature)
        model = build_model()
        vocal_adapter = {"MODEL_NAME": MODEL_NAME, "WEIGHTS": WEIGHTS, "SAMPLE_RATE": SAMPLE_RATE, "N_FFT": N_FFT, "HOP": HOP, "N_MELS": N_MELS, "CONTEXT": CONTEXT, "STRIDE": STRIDE, "MEAN": MEAN, "STD": STD, "features": features, "predict_feature": predict_feature}

    summary = []
    for track_id, cfg in TRACKS.items():
        r_evidence = json.loads((R_ROOT / track_id / "evidence.json").read_text(encoding="utf-8"))
        h_evidence = json.loads((H_ROOT / "tracks" / track_id / "evidence.json").read_text(encoding="utf-8"))
        r_by_q = {q["quadrature"]: q for q in r_evidence["quadratures"]}
        h_by_q = {q["quadrature"]: q for q in h_evidence["quadratures"]}
        if set(r_by_q) != set(h_by_q):
            raise RuntimeError(f"quadrature mismatch: {track_id}")
        lattice = json.loads(cfg["lattice"].read_text(encoding="utf-8"))
        beats = np.asarray(lattice["timing"][cfg["lattice_key"]] if "timing" in lattice else lattice[cfg["lattice_key"]], dtype=float)
        if cfg["vocal"] == "rezident":
            native, vocal_source = rezident_vocal, str(V_REZIDENT.relative_to(ROOT)).replace("\\", "/")
        elif cfg["vocal"]:
            native, vocal_source = existing_vocal[cfg["vocal"]], str(V_CANDIDATE.relative_to(ROOT)).replace("\\", "/")
        else:
            target = OUT / "raw_vocal" / track_id / "vocal.json"
            audio = (R_ROOT / track_id / r_evidence["master_relative_path"]).resolve()
            if target.is_file() and json.loads(target.read_text(encoding="utf-8")).get("audio_sha256") == sha(audio):
                native = json.loads(target.read_text(encoding="utf-8"))["native"]
            else:
                native = vocal_adapter["predict_feature"](model, vocal_adapter["features"](audio))
                dump(target, {"audio_sha256": sha(audio), "model_name": vocal_adapter["MODEL_NAME"], "checkpoint_sha256": sha(vocal_adapter["WEIGHTS"]), "config": {k: vocal_adapter[k] for k in ("SAMPLE_RATE", "N_FFT", "HOP", "N_MELS", "CONTEXT", "STRIDE")}, "native": native})
            vocal_source = str(target.relative_to(ROOT)).replace("\\", "/")
        regions, vmeta = post_vocal(native)
        h_peak = max(float(q["E_q_db"]) for q in h_evidence["quadratures"])
        rows = []
        for q_num in sorted(r_by_q):
            rq, hq = r_by_q[q_num], h_by_q[q_num]
            beat_slice = beats[(q_num - 1) * 32 : q_num * 32]
            if len(beat_slice) != 32:
                raise RuntimeError(f"incomplete quadrature beat slice: {track_id} Q{q_num}")
            v = int(any(begin <= beat < end for beat in beat_slice for begin, end in regions))
            h = int(float(hq["E_q_db"]) - h_peak >= -18.0)
            r = int(float(rq["rhythm_activity"]) >= 3.31250)
            state = f"{h}{v}{r}"
            rows.append({"quadrature": q_num, "start_seconds": rq["start_seconds"], "end_seconds": rq["end_seconds"], "harmonic": h, "vocal": v, "rhythm_loaded": r, "state_bits": state, "color": COLORS[state], "harmonic_E_q_db": hq["E_q_db"], "harmonic_peak_db": h_peak, "harmonic_relative_db": float(hq["E_q_db"]) - h_peak, "rhythm_activity": rq["rhythm_activity"]})
        runs, i = [], 0
        while i < len(rows):
            j = i + 1
            while j < len(rows) and rows[j]["state_bits"] == rows[i]["state_bits"]:
                j += 1
            runs.append({"run": len(runs) + 1, "start_quadrature": rows[i]["quadrature"], "end_quadrature": rows[j - 1]["quadrature"], "start_seconds": rows[i]["start_seconds"], "end_seconds": rows[j - 1]["end_seconds"], "state_bits": rows[i]["state_bits"], "color": rows[i]["color"], "quadrature_count": j - i})
            i = j
        folder = OUT / track_id
        dump(folder / "timeline.json", {"track_id": track_id, "track": cfg["name"], "provenance": {"harmonic": str((H_ROOT / "tracks" / track_id / "evidence.json").relative_to(ROOT)).replace("\\", "/"), "rhythm": str((R_ROOT / track_id / "evidence.json").relative_to(ROOT)).replace("\\", "/"), "vocal": vocal_source}, "frozen_rules": {"harmonic_relative_threshold_db": -18.0, "vocal_threshold": THRESHOLD, "vocal_postprocess": {"max_gap_to_merge_seconds": GAP, "min_region_duration_seconds": MIN_DUR, "quadrature_mapping": "any existing beat timestamp inside stable vocal region"}, "rhythm_loaded_threshold_events_per_beat": 3.31250}, "quadratures": rows, "state_runs": runs})
        make_track_timeline(cfg, rows, folder)
        summary.append({"id": track_id, "track": cfg["name"], "quadratures": len(rows), "state_changes": len(runs) - 1, "state_runs": len(runs), "longest_run": max(run["quadrature_count"] for run in runs), "unique_states": sorted({row["state_bits"] for row in rows}), "fits_10_memory_cues": len(runs) <= 10})
    dump(OUT / "summary.json", {"status": "THREE_BIT_RAW_INTEGRATION_DIAGNOSTIC", "mapping": COLORS, "tracks": summary, "rules": {"harmonic": "relative_db_q >= -18.0 dB", "vocal": {"threshold": THRESHOLD, "postprocess": "existing stable product logic"}, "rhythm_loaded": "events_per_beat >= 3.31250"}, "memory_cue_projection": "one cue at start of every raw state run; no cues written"})
    make_index(summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
