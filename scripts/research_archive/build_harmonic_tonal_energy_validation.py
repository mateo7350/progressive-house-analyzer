"""MID/HIGH HPSS tonal-energy signal audit. No product state is created."""
from __future__ import annotations

import json
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfiltfilt

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "harmonic_mvp_validation_v1"
OUT = ROOT / "output" / "harmonic_tonal_energy_validation_v1"
MASTER = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
TIMING = ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json"
N_FFT, HOP, CUTOFF = 2048, 512, 150.0


def reduce_mean(values: np.ndarray, n: int = 3000) -> np.ndarray:
    edges = np.linspace(0, len(values), n + 1, dtype=int)
    return np.asarray([values[edges[i] : edges[i + 1]].mean() if edges[i] < edges[i + 1] else 0.0 for i in range(n)])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    harmonic, sr = sf.read(SOURCE / "HARMONIC_SOLO.wav", dtype="float32")
    sos = butter(4, CUTOFF, btype="highpass", fs=sr, output="sos")
    mid_high = sosfiltfilt(sos, harmonic).astype(np.float32)
    sf.write(OUT / "MID_HIGH_HARMONIC_SOLO.wav", mid_high, sr, subtype="PCM_16")

    rms = librosa.feature.rms(y=mid_high, frame_length=N_FFT, hop_length=HOP, center=True)[0]
    flatness = librosa.feature.spectral_flatness(y=mid_high, n_fft=N_FFT, hop_length=HOP, center=True, power=2.0)[0]
    tonalness = 1.0 - flatness
    diagnostic = rms * tonalness
    times = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=HOP, n_fft=N_FFT)

    beats = np.asarray(json.loads(TIMING.read_text(encoding="utf-8"))["timing"]["beat_times_seconds"], dtype=float)
    starts = beats[np.arange(0, len(beats) - 31, 32)]
    summaries = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else beats[i * 32 + 31]
        values = diagnostic[(times >= start) & (times < end)]
        summaries.append({"quadrature": i + 1, "start_seconds": float(start), "end_seconds": float(end),
                          "diagnostic_mean": float(np.mean(values)), "diagnostic_median": float(np.median(values)),
                          "diagnostic_p90": float(np.percentile(values, 90))})

    old = json.loads((SOURCE / "audit_data.json").read_text(encoding="utf-8"))
    metrics = {"timestamps_seconds": times, "mid_high_harmonic_rms": rms, "spectral_flatness": flatness,
               "tonalness": tonalness, "mid_high_harmonic_energy_x_tonalness": diagnostic}
    np.savez_compressed(OUT / "metrics.npz", **metrics)
    data = {
        "master_relative_path": "../../v1_poc_input/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav",
        "solo_relative_path": "MID_HIGH_HARMONIC_SOLO.wav", "duration_seconds": float(sf.info(MASTER).duration),
        "waveform_rms": old["series"]["waveform_rms"], "energy": reduce_mean(rms).tolist(),
        "tonalness": reduce_mean(tonalness).tolist(), "diagnostic": reduce_mean(diagnostic).tolist(),
        "quadrature_starts_seconds": starts.tolist(), "quadrature_summaries": summaries,
        "signal": {"hpss_source": str(SOURCE / "HARMONIC_SOLO.wav"), "hpss_params": "existing librosa STFT n_fft=2048, hop=512; hpss defaults",
                   "highpass": "4th-order zero-phase Butterworth, cutoff 150 Hz", "flatness": "librosa.feature.spectral_flatness(power=2, n_fft=2048, hop=512)",
                   "tonalness": "1 - spectral_flatness", "formula": "mid_high_harmonic_rms * (1 - spectral_flatness)"},
    }
    (OUT / "metrics.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    emb = json.dumps(data, separators=(",", ":"))
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Harmonic tonal energy validation</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#10131a;color:#edf2fa;font:14px system-ui,sans-serif}}main{{max-width:1500px;margin:auto;padding:24px}}h1{{margin:0;font-size:21px}}p{{color:#abb7c8}}button{{padding:8px 12px;border:1px solid #53637c;border-radius:5px;background:#27334a;color:#fff;cursor:pointer}}button.active{{background:#3e6c84}}#time{{margin-left:10px;font-variant-numeric:tabular-nums}}#scroll{{overflow-x:auto;border:1px solid #2e394b;background:#171d28;margin-top:16px}}#tl{{position:relative;height:555px;min-width:100%;cursor:crosshair}}canvas{{position:absolute;left:0;width:100%;pointer-events:none}}#wave{{top:38px;height:85px}}#energy{{top:158px;height:85px}}#tonal{{top:278px;height:85px}}#final{{top:398px;height:85px}}.label{{position:absolute;left:8px;z-index:4;background:#10131ad9;padding:3px 5px;font-size:12px;font-weight:bold}}#l1{{top:42px}}#l2{{top:162px;color:#f5bb64}}#l3{{top:282px;color:#a4dc88}}#l4{{top:402px;color:#75d4f0}}.q{{position:absolute;top:0;bottom:0;border-left:1px solid #77879d99;z-index:2;pointer-events:none}}.q b{{position:absolute;top:5px;left:4px;color:#ccd7e5;font-size:11px;white-space:nowrap}}#ph{{position:absolute;top:0;bottom:0;width:2px;background:white;z-index:10;pointer-events:none;box-shadow:0 0 5px white}}.question{{margin-top:16px;padding:12px;border-left:3px solid #75d4f0;background:#18212d;font-size:16px}}</style><body><main><h1>Harmonic — MID/HIGH tonal sustained energy</h1><p>Signal validation only. No threshold, ON/OFF state, or product decision.</p><div><button data-src="master_relative_path" class="active">MASTER</button><button data-src="solo_relative_path">MID/HIGH HARMONIC SOLO</button><button id="reset">RESET ZOOM</button><span id="time">0:00.0</span></div><audio id="audio" controls preload="metadata" src="{data['master_relative_path']}"></audio><div id="scroll"><div id="tl"><canvas id="wave"></canvas><canvas id="energy"></canvas><canvas id="tonal"></canvas><canvas id="final"></canvas><div class="label" id="l1">WAVEFORM</div><div class="label" id="l2">MID/HIGH HPSS HARMONIC ENERGY</div><div class="label" id="l3">TONALNESS = 1 − SPECTRAL FLATNESS</div><div class="label" id="l4">ENERGY × TONALNESS</div><div id="ph"></div></div></div><div class="question">Cuando el MID/HIGH HARMONIC SOLO tiene claramente más o menos contenido audible, ¿la curva final sube y baja de forma coherente?</div></main><script>const D={emb},a=document.querySelector('#audio'),s=document.querySelector('#scroll'),tl=document.querySelector('#tl'),ph=document.querySelector('#ph'),te=document.querySelector('#time');let z=1;const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0');function cw(){{return Math.max(s.clientWidth,Math.round(s.clientWidth*z))}}function draw(id,v,c){{let q=document.querySelector('#'+id),r=q.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.round(r.width*d),h=Math.round(r.height*d),x=q.getContext('2d'),m=Math.max(...v,1e-12);q.width=w;q.height=h;x.beginPath();v.forEach((n,i)=>{{let X=i/(v.length-1)*w,Y=h-4-n/m*(h-8);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.lineTo(w,h);x.lineTo(0,h);x.closePath();x.fillStyle=c+'44';x.fill();x.beginPath();v.forEach((n,i)=>{{let X=i/(v.length-1)*w,Y=h-4-n/m*(h-8);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.strokeStyle=c;x.lineWidth=1.5*d;x.stroke()}}function upd(){{ph.style.left=(Math.min(a.currentTime||0,D.duration_seconds)/D.duration_seconds*100)+'%';te.textContent=fmt(a.currentTime||0)}}function render(){{tl.style.width=cw()+'px';document.querySelectorAll('.q').forEach(x=>x.remove());D.quadrature_starts_seconds.forEach((t,i)=>{{let e=document.createElement('div');e.className='q';e.style.left=t/D.duration_seconds*100+'%';e.innerHTML='<b>Q'+String(i+1).padStart(2,'0')+'</b>';tl.append(e)}});draw('wave',D.waveform_rms,'#9daabc');draw('energy',D.energy,'#f5bb64');draw('tonal',D.tonalness,'#a4dc88');draw('final',D.diagnostic,'#75d4f0');upd()}}a.onloadedmetadata=a.ontimeupdate=a.onseeked=upd;tl.onclick=e=>{{let r=tl.getBoundingClientRect();a.currentTime=Math.max(0,Math.min(D.duration_seconds,(e.clientX-r.left)/r.width*D.duration_seconds));upd()}};document.querySelectorAll('[data-src]').forEach(b=>b.onclick=()=>{{let t=a.currentTime,was=!a.paused;a.src=D[b.dataset.src];a.addEventListener('loadedmetadata',()=>{{a.currentTime=t;if(was)a.play();upd()}},{{once:true}});a.load();b.parentElement.querySelectorAll('[data-src]').forEach(x=>x.classList.remove('active'));b.classList.add('active')}});s.addEventListener('wheel',e=>{{if(e.shiftKey){{s.scrollLeft+=e.deltaY;e.preventDefault();return}}e.preventDefault();let p=(s.scrollLeft+e.clientX-s.getBoundingClientRect().left)/tl.clientWidth;z=Math.max(1,Math.min(8,z*(e.deltaY<0?1.22:1/1.22)));render();s.scrollLeft=p*tl.clientWidth-(e.clientX-s.getBoundingClientRect().left)}},{{passive:false}});document.querySelector('#reset').onclick=()=>{{z=1;render();s.scrollLeft=0}};new ResizeObserver(render).observe(s);render();</script></body></html>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")
    vals = np.asarray([q["diagnostic_mean"] for q in summaries])
    report = f"""# Harmonic tonal sustained energy POC V1

## Scope

This is a signal audit only. It creates no threshold, state, classifier, schema update, or product decision.

## Reuse and processing

- Reused existing HPSS harmonic component: `{SOURCE / 'HARMONIC_SOLO.wav'}`.
- Applied only a 150 Hz fourth-order zero-phase Butterworth high-pass.
- Frame grid: n_fft=2048, hop=512. Energy is raw RMS of the filtered harmonic component.
- Spectral flatness is computed on that same filtered component using `librosa.feature.spectral_flatness(power=2)`.
- Tonalness is exactly `1 - flatness`; final diagnostic is exactly `mid_high_harmonic_rms * tonalness`.
- Timing is reused directly from frozen LF Clock V1 + Anchor V2: 23 starts at `beat_times[32*n]`; no timing calculation was performed.

## Quadrature final-diagnostic means

- min {vals.min():.8f}; median {np.median(vals):.8f}; max {vals.max():.8f}.
- Per-quadrature mean, median and p90 are preserved in `metrics.json`.

## Human check

Compare MASTER and MID/HIGH HARMONIC SOLO, particularly Q03–Q04 and Q11–Q14. The only question is whether rises/falls in the final curve follow clearly audible rises/falls in the isolated audio. This does not require identifying any instrument or musical role.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
