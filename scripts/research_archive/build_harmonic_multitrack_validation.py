"""Small multi-track validation of one fixed HPSS tonal-energy signal."""
from __future__ import annotations

import html
import json
import argparse
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfiltfilt

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "harmonic_multitrack_validation_v1"
N_FFT, HOP, CUTOFF = 2048, 512, 150.0
TRACKS = [
    {"id": "rezident", "name": "Rezident — It's All On You", "audio": ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav", "lattice": ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json", "timing_key": "beat_times_seconds", "reuse_harmonic": ROOT / "output" / "harmonic_mvp_validation_v1" / "HARMONIC_SOLO.wav"},
    {"id": "lane8", "name": "Lane 8 & Jyll — Stay Still / A Little While", "audio": ROOT / "audio" / "audios4" / "lane_8__jyll___stay_still__a_little_while.mp3", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "lane_8__jyll___stay_still__a_little_while.json", "timing_key": "beat_times"},
    {"id": "mos", "name": "M.O.S. & Michael Simon — Without You (Quivver Extended Remix)", "audio": ROOT / "audio" / "audios4" / "M.O.S. & Michael Simon - Without You (Quivver Extended Remix).wav", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "M.O.S. & Michael Simon - Without You (Quivver Extended Remix).json", "timing_key": "beat_times"},
    {"id": "yashar", "name": "Yashar — One Step Closer", "audio": ROOT / "audio" / "audios4" / "Yashar - One Step Closer.wav", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "Yashar - One Step Closer.json", "timing_key": "beat_times"},
    {"id": "dixieland", "name": "Will DeKeizer — Dixieland", "audio": ROOT / "audio" / "audios4" / "Will DeKeizer - Dixieland.mp3", "lattice": ROOT / "output" / "layer_vocal_exp1" / "lattices" / "Will DeKeizer - Dixieland.json", "timing_key": "beat_times"},
]


def reduce_mean(values: np.ndarray, n: int = 2600) -> np.ndarray:
    edges = np.linspace(0, len(values), n + 1, dtype=int)
    return np.asarray([values[edges[i] : edges[i + 1]].mean() if edges[i] < edges[i + 1] else 0.0 for i in range(n)])


def rel(from_dir: Path, target: Path) -> str:
    return Path(__import__("os").path.relpath(target, from_dir)).as_posix()


def track_audit(track: dict, data: dict, track_out: Path) -> None:
    emb = json.dumps(data, separators=(",", ":"))
    page = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>{html.escape(track['name'])} — harmonic validation</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#10131a;color:#edf2fa;font:14px system-ui,sans-serif}}main{{max-width:1500px;margin:auto;padding:24px}}h1{{font-size:21px;margin:0}}p{{color:#abb7c8}}button{{padding:8px 12px;border:1px solid #53637c;border-radius:5px;background:#27334a;color:#fff;cursor:pointer}}button.active{{background:#3e6c84}}#time{{margin-left:10px;font-variant-numeric:tabular-nums}}#scroll{{overflow-x:auto;border:1px solid #2e394b;background:#171d28;margin-top:16px}}#tl{{position:relative;height:555px;min-width:100%;cursor:crosshair}}canvas{{position:absolute;left:0;width:100%;pointer-events:none}}#wave{{top:38px;height:85px}}#energy{{top:158px;height:85px}}#tonal{{top:278px;height:85px}}#final{{top:398px;height:85px}}.label{{position:absolute;left:8px;z-index:4;background:#10131ad9;padding:3px 5px;font-size:12px;font-weight:bold}}#l1{{top:42px}}#l2{{top:162px;color:#f5bb64}}#l3{{top:282px;color:#a4dc88}}#l4{{top:402px;color:#75d4f0}}.q{{position:absolute;top:0;bottom:0;border-left:1px solid #77879d99;z-index:2;pointer-events:none}}.q b{{position:absolute;top:5px;left:4px;color:#ccd7e5;font-size:11px;white-space:nowrap}}#ph{{position:absolute;top:0;bottom:0;width:2px;background:white;z-index:10;pointer-events:none;box-shadow:0 0 5px white}}.question{{margin-top:16px;padding:12px;border-left:3px solid #75d4f0;background:#18212d;font-size:16px}}</style><body><main><h1>{html.escape(track['name'])}</h1><p>Signal validation only. No threshold, ON/OFF state, or product decision.</p><div><button data-src="master_relative_path" class="active">MASTER</button><button data-src="solo_relative_path">MID/HIGH HARMONIC SOLO</button><button id="reset">RESET ZOOM</button><span id="time">0:00.0</span></div><audio id="audio" controls preload="metadata" src="{data['master_relative_path']}"></audio><div id="scroll"><div id="tl"><canvas id="wave"></canvas><canvas id="energy"></canvas><canvas id="tonal"></canvas><canvas id="final"></canvas><div class="label" id="l1">WAVEFORM</div><div class="label" id="l2">MID/HIGH HARMONIC ENERGY</div><div class="label" id="l3">TONALNESS = 1 − SPECTRAL FLATNESS</div><div class="label" id="l4">ENERGY × TONALNESS</div><div id="ph"></div></div></div><div class="question">¿La curva MID/HIGH HARMONIC ENERGY acompaña razonablemente cuánto contenido escucho en MID/HIGH HARMONIC SOLO?</div></main><script>const D={emb},a=document.querySelector('#audio'),s=document.querySelector('#scroll'),tl=document.querySelector('#tl'),ph=document.querySelector('#ph'),te=document.querySelector('#time');let z=1;const fm=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0');function cw(){{return Math.max(s.clientWidth,Math.round(s.clientWidth*z))}}function draw(id,v,c){{let q=document.querySelector('#'+id),r=q.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.round(r.width*d),h=Math.round(r.height*d),x=q.getContext('2d'),m=Math.max(...v,1e-12);q.width=w;q.height=h;x.beginPath();v.forEach((n,i)=>{{let X=i/(v.length-1)*w,Y=h-4-n/m*(h-8);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.lineTo(w,h);x.lineTo(0,h);x.closePath();x.fillStyle=c+'44';x.fill();x.beginPath();v.forEach((n,i)=>{{let X=i/(v.length-1)*w,Y=h-4-n/m*(h-8);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.strokeStyle=c;x.lineWidth=1.5*d;x.stroke()}}function upd(){{ph.style.left=(Math.min(a.currentTime||0,D.duration_seconds)/D.duration_seconds*100)+'%';te.textContent=fm(a.currentTime||0)}}function render(){{tl.style.width=cw()+'px';document.querySelectorAll('.q').forEach(x=>x.remove());D.quadrature_starts_seconds.forEach((t,i)=>{{let e=document.createElement('div');e.className='q';e.style.left=t/D.duration_seconds*100+'%';e.innerHTML='<b>Q'+String(i+1).padStart(2,'0')+'</b>';tl.append(e)}});draw('wave',D.waveform,'#9daabc');draw('energy',D.energy,'#f5bb64');draw('tonal',D.tonalness,'#a4dc88');draw('final',D.weighted,'#75d4f0');upd()}}a.onloadedmetadata=a.ontimeupdate=a.onseeked=upd;tl.onclick=e=>{{let r=tl.getBoundingClientRect();a.currentTime=Math.max(0,Math.min(D.duration_seconds,(e.clientX-r.left)/r.width*D.duration_seconds));upd()}};document.querySelectorAll('[data-src]').forEach(b=>b.onclick=()=>{{let t=a.currentTime,was=!a.paused;a.src=D[b.dataset.src];a.addEventListener('loadedmetadata',()=>{{a.currentTime=t;if(was)a.play();upd()}},{{once:true}});a.load();b.parentElement.querySelectorAll('[data-src]').forEach(x=>x.classList.remove('active'));b.classList.add('active')}});s.addEventListener('wheel',e=>{{if(e.shiftKey){{s.scrollLeft+=e.deltaY;e.preventDefault();return}}e.preventDefault();let p=(s.scrollLeft+e.clientX-s.getBoundingClientRect().left)/tl.clientWidth;z=Math.max(1,Math.min(8,z*(e.deltaY<0?1.22:1/1.22)));render();s.scrollLeft=p*tl.clientWidth-(e.clientX-s.getBoundingClientRect().left)}},{{passive:false}});document.querySelector('#reset').onclick=()=>{{z=1;render();s.scrollLeft=0}};new ResizeObserver(render).observe(s);render();</script></body></html>'''
    (track_out / "audit.html").write_text(page, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--track", choices=[t["id"] for t in TRACKS])
    parser.add_argument("--index-only", action="store_true")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if args.index_only:
        rows = []
        for track in TRACKS:
            metrics_path = OUT / track["id"] / "metrics.json"
            if not metrics_path.is_file():
                raise FileNotFoundError(f"Missing completed track metrics: {metrics_path}")
            d = json.loads(metrics_path.read_text(encoding="utf-8"))
            rows.append({"id": track["id"], "name": track["name"], "audit": f"{track['id']}/audit.html", "tonalness_mean": d["metrics"]["tonalness_mean"], "tonalness_std": d["metrics"]["tonalness_std"], "energy_weighted_correlation": d["metrics"]["energy_weighted_correlation"], "quadratures": len(d["quadrature_starts_seconds"])})
        write_index_and_report(rows)
        return
    rows = []
    selected_tracks = [t for t in TRACKS if not args.track or t["id"] == args.track]
    for track in selected_tracks:
        track_out = OUT / track["id"]
        track_out.mkdir(exist_ok=True)
        beats_doc = json.loads(track["lattice"].read_text(encoding="utf-8"))
        timing = beats_doc["timing"][track["timing_key"]] if "timing" in beats_doc else beats_doc[track["timing_key"]]
        beats = np.asarray(timing, dtype=float)
        starts = beats[np.arange(0, len(beats) - 31, 32)]
        if track.get("reuse_harmonic"):
            harmonic, sr = sf.read(track["reuse_harmonic"], dtype="float32")
            master, _ = librosa.load(track["audio"], sr=sr, mono=True)
        else:
            master, sr = librosa.load(track["audio"], sr=None, mono=True)
            stft = librosa.stft(master, n_fft=N_FFT, hop_length=HOP)
            harmonic_spec, _ = librosa.decompose.hpss(stft)
            harmonic = librosa.istft(harmonic_spec, hop_length=HOP, length=len(master)).astype(np.float32)
        sos = butter(4, CUTOFF, btype="highpass", fs=sr, output="sos")
        mid_high = sosfiltfilt(sos, harmonic).astype(np.float32)
        sf.write(track_out / "MID_HIGH_HARMONIC_SOLO.wav", mid_high, sr, subtype="PCM_16")
        rms = librosa.feature.rms(y=mid_high, frame_length=N_FFT, hop_length=HOP)[0]
        flat = librosa.feature.spectral_flatness(y=mid_high, n_fft=N_FFT, hop_length=HOP, power=2)[0]
        tonal = 1 - flat
        weighted = rms * tonal
        corr = float(np.corrcoef(rms, weighted)[0, 1]) if np.std(rms) and np.std(weighted) else float("nan")
        data = {"master_relative_path": rel(track_out, track["audio"]), "solo_relative_path": "MID_HIGH_HARMONIC_SOLO.wav", "duration_seconds": len(master) / sr,
                "waveform": reduce_mean(np.abs(master)).tolist(), "energy": reduce_mean(rms).tolist(), "tonalness": reduce_mean(tonal).tolist(), "weighted": reduce_mean(weighted).tolist(),
                "quadrature_starts_seconds": starts.tolist(), "grid_source": str(track["lattice"]),
                "metrics": {"tonalness_mean": float(tonal.mean()), "tonalness_std": float(tonal.std()), "energy_weighted_correlation": corr}}
        (track_out / "metrics.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
        np.savez_compressed(track_out / "metrics.npz", energy=rms, spectral_flatness=flat, tonalness=tonal, weighted=weighted)
        track_audit(track, data, track_out)
        rows.append({"id": track["id"], "name": track["name"], "audit": f"{track['id']}/audit.html", "tonalness_mean": data["metrics"]["tonalness_mean"], "tonalness_std": data["metrics"]["tonalness_std"], "energy_weighted_correlation": corr, "quadratures": len(starts)})
    if args.track:
        return
    write_index_and_report(rows)


def write_index_and_report(rows: list[dict]) -> None:
    (OUT / "summary.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    cards = "".join(f"<li><a href='{r['audit']}'>{html.escape(r['name'])}</a> — tonalness mean {r['tonalness_mean']:.6f}, std {r['tonalness_std']:.6f}, energy×tonalness correlation {r['energy_weighted_correlation']:.6f}; {r['quadratures']} quadratures.</li>" for r in rows)
    (OUT / "index.html").write_text(f"<!doctype html><meta charset='utf-8'><title>Harmonic multitrack validation</title><style>body{{font:16px system-ui;margin:36px;max-width:900px;background:#10131a;color:#edf2fa}}a{{color:#75d4f0}}li{{margin:16px 0;color:#b6c2d3}}</style><h1>Harmonic multitrack validation</h1><p>Open each audit. The only human question: does MID/HIGH HARMONIC ENERGY reasonably follow audible content in the isolated solo?</p><ul>{cards}</ul>", encoding="utf-8")
    report = "# Harmonic multi-track validation V1\n\nFixed processing for every track: librosa HPSS (n_fft=2048, hop=512, defaults) → harmonic component → 150 Hz fourth-order zero-phase high-pass → RMS energy; flatness with same frame parameters; tonalness = 1-flatness; weighted = energy × tonalness. No threshold, per-track tuning, alternate cutoff, state, model, or timing calculation.\n\n| Track | Quadratures | Tonalness mean | std | Energy vs weighted correlation |\n|---|---:|---:|---:|---:|\n" + "\n".join(f"| {r['name']} | {r['quadratures']} | {r['tonalness_mean']:.6f} | {r['tonalness_std']:.6f} | {r['energy_weighted_correlation']:.6f} |" for r in rows) + "\n\nMetrics are diagnostic only and do not decide semantic validity.\n"
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
