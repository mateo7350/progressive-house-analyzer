"""Direct raw-activation sonification; no MIDI or note decoding."""
from __future__ import annotations

import json
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "basic_pitch_harmonic_poc_v1"
OUT = ROOT / "output" / "basic_pitch_sonification_validation_v1"
AUDIO = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
SYNTH_SR = 22050


def reduce_mean(values: np.ndarray, n: int = 3000) -> np.ndarray:
    edges = np.linspace(0, len(values), n + 1, dtype=int)
    return np.asarray([values[edges[i] : edges[i + 1]].mean() if edges[i] < edges[i + 1] else 0 for i in range(n)])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    raw = np.load(SOURCE / "basic_pitch_model_output_raw.npz")
    timing = json.loads((SOURCE / "audit_data.json").read_text(encoding="utf-8"))
    info = sf.info(AUDIO)
    duration = float(info.duration)
    note, midi, hz, frame_times = raw["model_note"], raw["note_midi"], raw["note_pitch_hz"], raw["frame_times_seconds"]
    selected = midi >= 48  # Fixed existing C3 diagnostic split.
    activation = note[:, selected].astype(np.float32, copy=True)
    # Per frame: retain exactly the three greatest C3–C8 raw activations.
    winners = np.argpartition(activation, -3, axis=1)[:, -3:]
    keep = np.zeros_like(activation, dtype=bool)
    keep[np.arange(activation.shape[0])[:, None], winners] = True
    activation[~keep] = 0.0

    # One neutral sine oscillator per Basic Pitch bin. Linear amplitude interpolation
    # across the model's original 86-fps timestamps removes frame-boundary clicks.
    n_samples = int(round(duration * SYNTH_SR))
    sample_times = np.arange(n_samples, dtype=np.float64) / SYNTH_SR
    y = np.zeros(n_samples, dtype=np.float32)
    for column, freq in enumerate(hz[selected]):
        envelope = np.interp(sample_times, frame_times, activation[:, column], left=0.0, right=0.0).astype(np.float32)
        if np.any(envelope):
            oscillator = np.sin(2.0 * np.pi * float(freq) * sample_times).astype(np.float32)
            y += envelope * oscillator
    peak = float(np.max(np.abs(y)))
    if peak > 0:
        y *= 0.8 / peak  # fixed output headroom, not a detection normalization.
    sf.write(OUT / "TOP3_SONIFICATION.wav", y, SYNTH_SR, subtype="PCM_16")

    # Optional listening mix only; master is never changed.
    master, master_sr = sf.read(AUDIO, always_2d=True, dtype="float32")
    sonif_at_master_sr = librosa.resample(y, orig_sr=SYNTH_SR, target_sr=master_sr).astype(np.float32)
    sonif_at_master_sr = sonif_at_master_sr[: len(master)]
    if len(sonif_at_master_sr) < len(master):
        sonif_at_master_sr = np.pad(sonif_at_master_sr, (0, len(master) - len(sonif_at_master_sr)))
    mixed = master + 0.25 * sonif_at_master_sr[:, None]
    mix_peak = float(np.max(np.abs(mixed)))
    if mix_peak > 0.99:
        mixed *= 0.99 / mix_peak
    sf.write(OUT / "MASTER_PLUS_TOP3.wav", mixed, master_sr, subtype="PCM_16")

    top3_curve = activation.sum(axis=1) / 3.0
    data = {
        "master_relative_path": "../../v1_poc_input/Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav",
        "sonification_relative_path": "TOP3_SONIFICATION.wav", "mix_relative_path": "MASTER_PLUS_TOP3.wav",
        "duration_seconds": duration, "waveform_abs_mean": timing["waveform_abs_mean"],
        "top3_overview": reduce_mean(top3_curve).tolist(),
        "quadrature_starts_seconds": timing["quadrature_starts_seconds"],
        "frame_rate_hz": 86, "pitch_range": "C3–C8", "voices_per_frame": 3,
    }
    (OUT / "audit_data.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    emb = json.dumps(data, separators=(",", ":"))
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Basic Pitch Top-3 sonification validation</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#10131a;color:#edf2fa;font:14px system-ui,sans-serif}}main{{max-width:1500px;margin:auto;padding:24px}}h1{{margin:0;font-size:21px}}p{{color:#abb7c8;max-width:940px}}button{{padding:8px 12px;border:1px solid #53637c;border-radius:5px;background:#27334a;color:#fff;cursor:pointer}}button.active{{background:#3e6c84}}#time{{margin-left:10px;font-variant-numeric:tabular-nums}}#scroll{{overflow-x:auto;border:1px solid #2e394b;background:#171d28;margin-top:16px}}#tl{{position:relative;height:338px;min-width:100%;cursor:crosshair}}canvas{{position:absolute;left:0;width:100%;pointer-events:none}}#wave{{top:40px;height:105px}}#top3{{top:197px;height:95px}}.label{{position:absolute;left:8px;z-index:4;background:#10131ad9;padding:3px 5px;font-size:12px;font-weight:bold}}#l1{{top:44px}}#l2{{top:201px;color:#74d4f0}}.q{{position:absolute;top:0;bottom:0;border-left:1px solid #77879d99;z-index:2;pointer-events:none}}.q b{{position:absolute;top:5px;left:4px;color:#ccd7e5;font-size:11px;white-space:nowrap}}#ph{{position:absolute;top:0;bottom:0;width:2px;background:white;z-index:10;pointer-events:none;box-shadow:0 0 5px white}}.question{{margin-top:16px;padding:12px;border-left:3px solid #74d4f0;background:#18212d;font-size:16px}}</style><body><main><h1>Basic Pitch — Top-3 raw sonification</h1><p>The synthetic sound is a neutral rendering of the three strongest C3–C8 raw pitch activations per frame. It is not MIDI, an instrument estimate, or a harmonic ON/OFF state.</p><div><button data-src="master_relative_path" class="active">MASTER</button><button data-src="sonification_relative_path">TOP-3 SONIFICATION</button><button data-src="mix_relative_path">MASTER + SONIFICATION</button><button id="reset">RESET ZOOM</button><span id="time">0:00.0</span></div><audio id="audio" controls preload="metadata" src="{data['master_relative_path']}"></audio><div id="scroll"><div id="tl"><canvas id="wave"></canvas><canvas id="top3"></canvas><div id="l1" class="label">WAVEFORM</div><div id="l2" class="label">MID/HIGH TOP-3 SALIENCE</div><div id="ph"></div></div></div><div class="question">¿Los cambios del sonido sintetizado parecen corresponder temporalmente con sonidos afinados que efectivamente escuchás en el master?</div></main><script>const D={emb},a=document.querySelector('#audio'),s=document.querySelector('#scroll'),tl=document.querySelector('#tl'),ph=document.querySelector('#ph'),te=document.querySelector('#time');let z=1;const fmt=t=>Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0');function cw(){{return Math.max(s.clientWidth,Math.round(s.clientWidth*z))}}function draw(id,v,c){{let q=document.querySelector('#'+id),r=q.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.round(r.width*d),h=Math.round(r.height*d),x=q.getContext('2d'),m=Math.max(...v,1e-12);q.width=w;q.height=h;x.beginPath();v.forEach((n,i)=>{{let X=i/(v.length-1)*w,Y=h-4-n/m*(h-8);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.lineTo(w,h);x.lineTo(0,h);x.closePath();x.fillStyle=c+'44';x.fill();x.beginPath();v.forEach((n,i)=>{{let X=i/(v.length-1)*w,Y=h-4-n/m*(h-8);i?x.lineTo(X,Y):x.moveTo(X,Y)}});x.strokeStyle=c;x.lineWidth=1.5*d;x.stroke()}}function upd(){{ph.style.left=(Math.min(a.currentTime||0,D.duration_seconds)/D.duration_seconds*100)+'%';te.textContent=fmt(a.currentTime||0)}}function render(){{tl.style.width=cw()+'px';document.querySelectorAll('.q').forEach(x=>x.remove());D.quadrature_starts_seconds.forEach((t,i)=>{{let e=document.createElement('div');e.className='q';e.style.left=t/D.duration_seconds*100+'%';e.innerHTML='<b>Q'+String(i+1).padStart(2,'0')+'</b>';tl.append(e)}});draw('wave',D.waveform_abs_mean,'#9daabc');draw('top3',D.top3_overview,'#74d4f0');upd()}}a.onloadedmetadata=a.ontimeupdate=a.onseeked=upd;tl.onclick=e=>{{let r=tl.getBoundingClientRect();a.currentTime=Math.max(0,Math.min(D.duration_seconds,(e.clientX-r.left)/r.width*D.duration_seconds));upd()}};document.querySelectorAll('[data-src]').forEach(b=>b.onclick=()=>{{let t=a.currentTime,was=!a.paused;a.src=D[b.dataset.src];a.currentTime=t;b.parentElement.querySelectorAll('[data-src]').forEach(x=>x.classList.remove('active'));b.classList.add('active');if(was)a.play()}});s.addEventListener('wheel',e=>{{if(e.shiftKey){{s.scrollLeft+=e.deltaY;e.preventDefault();return}}e.preventDefault();let p=(s.scrollLeft+e.clientX-s.getBoundingClientRect().left)/tl.clientWidth;z=Math.max(1,Math.min(8,z*(e.deltaY<0?1.22:1/1.22)));render();s.scrollLeft=p*tl.clientWidth-(e.clientX-s.getBoundingClientRect().left)}},{{passive:false}});document.querySelector('#reset').onclick=()=>{{z=1;render();s.scrollLeft=0}};new ResizeObserver(render).observe(s);render();</script></body></html>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")
    report = """# Basic Pitch Top-3 Sonification Validation V1

The source is the existing Basic Pitch raw `model_note` matrix. Basic Pitch was not re-run.

For each 86-fps frame, the three largest C3–C8 raw `note` activations were retained and all other C3–C8 bins were set to zero. Each retained bin drives a phase-continuous sine oscillator at its official pitch-bin frequency. The raw activation is linearly interpolated between frames to prevent clicks. No threshold, MIDI conversion, onset, contour, note event, or additional model is used.

`MASTER_PLUS_TOP3.wav` is a listening-only mix: original master plus the synthetic layer at fixed 0.25 gain, with peak safety scaling. The source master remains unchanged.

The audit asks only whether changes in this synthetic rendering temporally correspond to pitched sounds in the master. It does not ask for an instrument or musical-role label, and it does not make a product decision automatically.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
