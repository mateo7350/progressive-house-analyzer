"""Raw HPSS harmonic-energy validation on the frozen Rezident lattice."""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "harmonic_mvp_validation_v1"
ARTIFACT = ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json"
MASTER = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
N_FFT, HOP = 2048, 512


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def cosine_lag(matrix: np.ndarray, lag: int) -> np.ndarray:
    matrix = matrix / (np.linalg.norm(matrix, axis=0, keepdims=True) + 1e-12)
    out = np.full(matrix.shape[1], np.nan, dtype=np.float32)
    out[lag:] = np.sum(matrix[:, lag:] * matrix[:, :-lag], axis=0)
    return out


def decimate(values: np.ndarray, factor: int = 8) -> list[float | None]:
    result = []
    for start in range(0, len(values), factor):
        chunk = values[start:start + factor]
        value = float(np.nanmean(chunk))
        result.append(value if np.isfinite(value) else None)
    return result


def main() -> None:
    started = time.perf_counter()
    OUT.mkdir(parents=True, exist_ok=True)
    artifact = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    timing = artifact["timing"]
    if timing.get("axis") != "Frozen LF Clock V1 + Anchor V2":
        raise RuntimeError("UNEXPECTED_TIMING_ARTIFACT")
    beats = np.asarray(timing["beat_times_seconds"], dtype=np.float64)
    if int(timing["beat_count"]) != len(beats):
        raise RuntimeError("INVALID_BEAT_TIMES")
    quadrature_starts = beats[::32]
    full_quadratures = [(i + 1, 32 * i, float(start), float(beats[32 * (i + 1)]))
                        for i, start in enumerate(quadrature_starts[:-1])]
    # A 32-beat block must have all its beats inside lattice coverage.
    full_quadratures = [item for item in full_quadratures if item[1] + 31 < len(beats)]

    audio, sr = librosa.load(MASTER, sr=None, mono=True)
    stft = librosa.stft(audio, n_fft=N_FFT, hop_length=HOP)
    harmonic, percussive = librosa.decompose.hpss(stft)
    hmag, mmag = np.abs(harmonic), np.abs(stft)
    harmonic_rms = librosa.feature.rms(S=hmag, frame_length=N_FFT, hop_length=HOP)[0]
    mixture_rms = librosa.feature.rms(S=mmag, frame_length=N_FFT, hop_length=HOP)[0]
    harmonic_dbfs = 20 * np.log10(harmonic_rms + 1e-12)
    harmonic_ratio = harmonic_rms / (mixture_rms + 1e-12)
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    low_mask, high_mask = freqs < 150, freqs >= 150
    # Parseval-scaled one-sided spectral-band RMS proxies. They are diagnostic
    # only; no band is used to change the full-band main HPSS signal.
    low_rms = np.sqrt(np.sum(hmag[low_mask] ** 2, axis=0)) / N_FFT
    high_rms = np.sqrt(np.sum(hmag[high_mask] ** 2, axis=0)) / N_FFT
    low_dbfs = 20 * np.log10(low_rms + 1e-12)
    high_dbfs = 20 * np.log10(high_rms + 1e-12)
    chroma = librosa.feature.chroma_stft(S=hmag, sr=sr, n_fft=N_FFT, hop_length=HOP)
    chroma_persistence = cosine_lag(chroma, max(1, round(0.5 * sr / HOP)))
    sustain = cosine_lag(hmag, max(1, round(0.1 * sr / HOP)))
    times = librosa.frames_to_time(np.arange(hmag.shape[1]), sr=sr, hop_length=HOP)
    harmonic_audio = librosa.istft(harmonic, hop_length=HOP, length=len(audio))
    percussive_audio = librosa.istft(percussive, hop_length=HOP, length=len(audio))
    sf.write(OUT / "HARMONIC_SOLO.wav", harmonic_audio, sr, subtype="PCM_16")
    sf.write(OUT / "PERCUSSIVE_SOLO.wav", percussive_audio, sr, subtype="PCM_16")

    summaries = []
    for number, beat_index, start, end in full_quadratures:
        values = harmonic_dbfs[(times >= start) & (times < end)]
        summaries.append({
            "quadrature": number, "beat_index": beat_index, "start_seconds": start, "end_seconds": end,
            "harmonic_energy_dbfs_mean": float(np.mean(values)),
            "harmonic_energy_dbfs_median": float(np.median(values)),
            "harmonic_energy_dbfs_p90": float(np.percentile(values, 90)),
            "harmonic_energy_dbfs_max": float(np.max(values)),
            "harmonic_low_lt150_dbfs_mean": float(np.mean(low_dbfs[(times >= start) & (times < end)])),
            "harmonic_ge150_dbfs_mean": float(np.mean(high_dbfs[(times >= start) & (times < end)])),
        })
    np.savez_compressed(
        OUT / "harmonic_raw.npz", times=times.astype(np.float32), harmonic_rms=harmonic_rms.astype(np.float32),
        harmonic_energy_dbfs=harmonic_dbfs.astype(np.float32), harmonic_to_master_rms_ratio=harmonic_ratio.astype(np.float32),
        harmonic_low_lt150_dbfs=low_dbfs.astype(np.float32), harmonic_ge150_dbfs=high_dbfs.astype(np.float32),
        chroma_persistence_500ms=chroma_persistence.astype(np.float32), harmonic_sustain_100ms=sustain.astype(np.float32),
    )
    waveform = librosa.feature.rms(y=audio, frame_length=N_FFT, hop_length=HOP, center=True)[0]
    visual = {
        "master": "../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav",
        "harmonic": "HARMONIC_SOLO.wav", "percussive": "PERCUSSIVE_SOLO.wav", "duration_seconds": float(len(audio) / sr),
        "decimated_step_seconds": float(HOP * 8 / sr),
        "series": {
            "waveform_rms": decimate(waveform), "harmonic_energy_dbfs": decimate(harmonic_dbfs),
            "harmonic_to_master_rms_ratio": decimate(harmonic_ratio), "harmonic_low_lt150_dbfs": decimate(low_dbfs),
            "harmonic_ge150_dbfs": decimate(high_dbfs), "chroma_persistence_500ms": decimate(chroma_persistence),
            "harmonic_sustain_100ms": decimate(sustain),
        },
        "beats": beats.tolist(),
        "quadratures": summaries,
    }
    (OUT / "audit_data.json").write_text(json.dumps(visual, ensure_ascii=False), encoding="utf-8")
    data_inline = json.dumps(visual, ensure_ascii=False).replace("</", "<\\/")
    html = f'''<!doctype html><meta charset="utf-8"><title>Harmonic MVP — Raw HPSS audit</title>
<style>body{{margin:20px;background:#10141c;color:#e7edf7;font:14px system-ui;max-width:1500px}}button{{margin:3px;padding:7px 10px}}audio{{width:100%;margin:8px 0}}#scroll{{overflow-x:auto;border:1px solid #39465b;background:#151c28}}#content{{position:relative;min-width:100%;height:420px}}.lane{{position:relative;height:70px;border-bottom:1px solid #2e3a4b}}canvas{{position:absolute;inset:0;width:100%;height:100%}}.grid{{position:absolute;top:0;bottom:0;width:1px;background:#4d5970;opacity:.25}}.quad{{background:#f3c969;width:2px;opacity:.9}}#play{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:5}}#header{{height:70px;position:relative;border-bottom:1px solid #2e3a4b}}.q{{position:absolute;top:2px;font-size:11px;color:#f3c969;background:transparent;border:0;cursor:pointer}}small,.muted{{color:#a9b5c8}}table{{border-collapse:collapse;width:100%;margin-top:16px}}td,th{{padding:5px;border-bottom:1px solid #2e3a4b;text-align:right}}th:first-child,td:first-child{{text-align:left}}</style>
<h1>Harmonic MVP — RAW HPSS</h1><p>Raw master HPSS harmonic energy; no high-pass, threshold, score or ON/OFF decision.</p>
<div><button id="master">MASTER</button><button id="harm">HARMONIC SOLO</button><button id="perc">PERCUSSIVE SOLO</button><button id="minus">ZOOM −</button><button id="plus">ZOOM +</button><button id="reset">RESET</button><span id="now" class="muted"></span></div><audio id="audio" controls></audio>
<div id="scroll"><div id="content"><div id="header"></div><div class="lane" id="wave"></div><div class="lane" id="energy"></div><div class="lane" id="bands"></div><div class="lane" id="diag"></div><i id="play"></i></div></div>
<p class="muted">Waveform RMS · Harmonic energy (dBFS) · diagnostic harmonic &lt;150 Hz / ≥150 Hz · ratio/chroma/sustain. Curves are visual-scaled only; raw values are in harmonic_raw.npz.</p>
<table><thead><tr><th>Quadrature</th><th>Start–end</th><th>Mean dBFS</th><th>Median</th><th>P90</th><th>Max</th><th>&lt;150 mean</th><th>≥150 mean</th></tr></thead><tbody id="rows"></tbody></table>
<script>const D={data_inline},A=document.querySelector('#audio'),S=document.querySelector('#scroll'),C=document.querySelector('#content'),P=document.querySelector('#play');let zoom=1,raf=0;A.src=D.master;const f=t=>Math.floor(t/60)+':'+(t%60).toFixed(2).padStart(5,'0'),rel=t=>t/D.duration_seconds;function canvas(id,label,keys,colors){{let el=document.querySelector(id),c=document.createElement('canvas'),ctx=c.getContext('2d');el.append(c);let title=document.createElement('small');title.textContent=label;title.style.position='absolute';title.style.left='5px';title.style.top='3px';title.style.zIndex=3;el.append(title);function draw(){{let r=el.getBoundingClientRect(),w=Math.max(1,Math.round(r.width)),h=Math.max(1,Math.round(r.height));c.width=w;c.height=h;ctx.clearRect(0,0,w,h);keys.forEach((k,n)=>{{let v=D.series[k],a=v.filter(x=>x!==null),lo=Math.min(...a),hi=Math.max(...a),den=hi-lo||1;ctx.strokeStyle=colors[n];ctx.lineWidth=1.4;ctx.beginPath();v.forEach((x,i)=>{{if(x===null)return;let X=i/(v.length-1)*w,Y=h-5-(x-lo)/den*(h-14);i?ctx.lineTo(X,Y):ctx.moveTo(X,Y)}});ctx.stroke()}})}}draw();new ResizeObserver(draw).observe(el)}}function grid(el){{D.beats.forEach((b,i)=>{{let x=document.createElement('i');x.className='grid';x.style.left=(rel(b)*100)+'%';if(i%32===0)x.classList.add('quad');el.append(x)}})}}function build(){{grid(document.querySelector('#header'));['wave','energy','bands','diag'].forEach(x=>grid(document.querySelector('#'+x)));D.quadratures.forEach(q=>{{let b=document.createElement('button');b.className='q';b.textContent='Q'+String(q.quadrature).padStart(2,'0');b.style.left=(rel(q.start_seconds)*100)+'%';b.onclick=()=>{{A.currentTime=q.start_seconds;update(false)}};document.querySelector('#header').append(b);document.querySelector('#rows').insertAdjacentHTML('beforeend',`<tr><td>Q${{String(q.quadrature).padStart(2,'0')}}</td><td>${{f(q.start_seconds)}}–${{f(q.end_seconds)}}</td><td>${{q.harmonic_energy_dbfs_mean.toFixed(2)}}</td><td>${{q.harmonic_energy_dbfs_median.toFixed(2)}}</td><td>${{q.harmonic_energy_dbfs_p90.toFixed(2)}}</td><td>${{q.harmonic_energy_dbfs_max.toFixed(2)}}</td><td>${{q.harmonic_low_lt150_dbfs_mean.toFixed(2)}}</td><td>${{q.harmonic_ge150_dbfs_mean.toFixed(2)}}</td></tr>`)}});canvas('#wave','WAVEFORM RMS',['waveform_rms'],['#94a3b8']);canvas('#energy','RAW HPSS HARMONIC ENERGY dBFS',['harmonic_energy_dbfs'],['#f3c969']);canvas('#bands','DIAGNOSTIC HARMONIC BANDS: <150 Hz / ≥150 Hz',['harmonic_low_lt150_dbfs','harmonic_ge150_dbfs'],['#ef7b5d','#65d6c9']);canvas('#diag','DIAGNOSTIC RATIO / CHROMA / SUSTAIN',['harmonic_to_master_rms_ratio','chroma_persistence_500ms','harmonic_sustain_100ms'],['#a78bfa','#60a5fa','#34d399'])}}function update(loop=true){{P.style.left=(rel(A.currentTime)*100)+'%';document.querySelector('#now').textContent=f(A.currentTime);if(loop&&!A.paused)raf=requestAnimationFrame(update)}}function setSrc(x){{let t=A.currentTime;A.src=x;A.currentTime=t;A.play()}}document.querySelector('#master').onclick=()=>setSrc(D.master);document.querySelector('#harm').onclick=()=>setSrc(D.harmonic);document.querySelector('#perc').onclick=()=>setSrc(D.percussive);function apply(){{C.style.width=(100*zoom)+'%'}}document.querySelector('#plus').onclick=()=>{{zoom=Math.min(8,zoom*2);apply()}};document.querySelector('#minus').onclick=()=>{{zoom=Math.max(1,zoom/2);apply()}};document.querySelector('#reset').onclick=()=>{{zoom=1;apply()}};S.onclick=e=>{{if(e.target.tagName==='BUTTON')return;let r=C.getBoundingClientRect();A.currentTime=Math.max(0,Math.min(D.duration_seconds,(e.clientX-r.left)/r.width*D.duration_seconds));update(false)}};A.onplay=()=>{{cancelAnimationFrame(raf);update()}};A.onpause=()=>update(false);A.onseeked=()=>update(false);build();update(false);</script>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")
    global_stats = {"min": float(np.min(harmonic_dbfs)), "median": float(np.median(harmonic_dbfs)), "max": float(np.max(harmonic_dbfs))}
    top = sorted(summaries, key=lambda r: r["harmonic_energy_dbfs_mean"], reverse=True)[:3]
    low = sorted(summaries, key=lambda r: r["harmonic_energy_dbfs_mean"])[:3]
    corr = float(np.corrcoef(low_dbfs, high_dbfs)[0, 1])
    report = f'''# Harmonic MVP — raw HPSS validation V1

- Master: `{MASTER}`; SHA256 `{sha256(MASTER)}`.
- Grid reused unchanged from `{ARTIFACT}`: Frozen LF Clock V1 + Anchor V2; 749 beats; 23 complete 32-beat quadratures.
- HPSS: `librosa.stft(n_fft=2048, hop_length=512)` then `librosa.decompose.hpss` defaults. Main signal: full-band harmonic-component RMS expressed in dBFS. No high-pass, threshold, classifier, score, or state was created.
- Raw frame resolution: {HOP / sr:.6f} s. Values are raw physical/amplitude values; dBFS is logarithmic amplitude, not per-track normalized.
- Global harmonic-energy dBFS: min {global_stats['min']:.2f}, median {global_stats['median']:.2f}, max {global_stats['max']:.2f}.
- Diagnostics only: harmonic/master RMS ratio, chroma persistence at 500 ms, sustain-like spectral cosine at 100 ms, and Parseval-scaled harmonic spectral-band RMS proxies <150 Hz versus >=150 Hz. Low/high band dBFS frame correlation: {corr:.3f}. Chroma/sustain are undefined only for their initial lag support (0.5/0.1 s). These do not make a decision.

## Per-quadrature raw summaries

| Q | start–end s | mean dBFS | median | p90 | max | <150 mean | >=150 mean |
|---:|---:|---:|---:|---:|---:|---:|---:|
'''
    for row in summaries:
        report += f"| {row['quadrature']} | {row['start_seconds']:.3f}–{row['end_seconds']:.3f} | {row['harmonic_energy_dbfs_mean']:.2f} | {row['harmonic_energy_dbfs_median']:.2f} | {row['harmonic_energy_dbfs_p90']:.2f} | {row['harmonic_energy_dbfs_max']:.2f} | {row['harmonic_low_lt150_dbfs_mean']:.2f} | {row['harmonic_ge150_dbfs_mean']:.2f} |\n"
    report += "\n## Notable raw quadratures\n\n- Highest mean: " + ", ".join(f"Q{x['quadrature']} ({x['harmonic_energy_dbfs_mean']:.2f} dBFS)" for x in top) + ".\n- Lowest mean: " + ", ".join(f"Q{x['quadrature']} ({x['harmonic_energy_dbfs_mean']:.2f} dBFS)" for x in low) + ".\n\nHuman sanity check only: compare the raw curve with MASTER/HARMONIC SOLO/PERCUSSIVE SOLO; inspect whether high raw harmonic energy is driven by low-frequency sustained material. No product conclusion follows from this artifact.\n"
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"frames": len(times), "quadratures": len(summaries), "global": global_stats, "top": top, "low": low, "runtime_seconds": time.perf_counter() - started}, indent=2))


if __name__ == "__main__":
    main()
