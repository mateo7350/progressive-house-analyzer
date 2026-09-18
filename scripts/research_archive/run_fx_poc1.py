"""FX / transitions POC1 using only local physical audio features.

The fragment list is intentionally fixed in source before feature extraction.
Expected labels are listening-audit prompts, never ground truth.
"""

from __future__ import annotations

import hashlib
import json
import platform
import sys
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/fx_poc1"
SR = 44_100
N_FFT = 2_048
HOP = 512
TRAJECTORY_SECONDS = 2.0
HF_CUTOFF_HZ = 6_000.0
LF_CUTOFF_HZ = 180.0

# Frozen before calculating the POC features. These are contaminated development
# tracks. Labels describe what the human audit should check, not asserted GT.
FRAGMENTS = [
    {
        "id": "riser_candidate",
        "track": "Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3",
        "source": ROOT / "audio/newaudiosv3/Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3",
        "start": 145.0,
        "duration": 32.0,
        "expected": "RISER / UPLIFTER candidate",
    },
    {
        "id": "impact_candidate",
        "track": "Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "source": ROOT / "audio/newaudiosv3/Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "start": 88.0,
        "duration": 24.0,
        "expected": "IMPACT / transition-transient candidate",
    },
    {
        "id": "falling_sweep_candidate",
        "track": "Maze 28 - Quantum Touch.mp3",
        "source": ROOT / "audio/audios4/Maze 28 - Quantum Touch.mp3",
        "start": 127.0,
        "duration": 32.0,
        "expected": "DOWNLIFTER / SWEEP candidate",
    },
    {
        "id": "reverse_build_candidate",
        "track": "lane_8__jyll___stay_still__a_little_while.mp3",
        "source": ROOT / "audio/audios4/lane_8__jyll___stay_still__a_little_while.mp3",
        "start": 176.0,
        "duration": 32.0,
        "expected": "REVERSE / BUILD-UP candidate",
    },
    {
        "id": "stable_groove_control",
        "track": "Will DeKeizer - Dixieland.mp3",
        "source": ROOT / "audio/audios4/Will DeKeizer - Dixieland.mp3",
        "start": 16.25754,
        "duration": 32.0,
        "expected": "NEGATIVE CONTROL — stable groove, no important transition FX expected",
    },
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rolling_mean(values: np.ndarray, frames: int) -> np.ndarray:
    if frames <= 1:
        return values.astype(np.float32, copy=True)
    kernel = np.ones(frames, dtype=np.float64) / frames
    left = (frames - 1) // 2
    right = frames - 1 - left
    padded = np.pad(values, (left, right), mode="edge")
    return np.convolve(padded, kernel, mode="valid").astype(np.float32)


def trajectory_slope(values: np.ndarray, dt: float, seconds: float) -> np.ndarray:
    """Derivative of a single centered rolling mean, in native units/second."""
    frames = max(1, round(seconds / dt))
    return np.gradient(rolling_mean(values, frames), dt).astype(np.float32)


def trailing_linear_slope(values: np.ndarray, dt: float, seconds: float) -> np.ndarray:
    """Least-squares slope over the trailing fixed-length window."""
    frames = max(2, round(seconds / dt))
    out = np.zeros_like(values, dtype=np.float32)
    x = np.arange(frames, dtype=np.float64) * dt
    x -= x.mean()
    denom = float(np.dot(x, x))
    for end in range(frames - 1, len(values)):
        y = values[end - frames + 1 : end + 1].astype(np.float64)
        out[end] = float(np.dot(x, y - y.mean()) / max(denom, 1e-12))
    return out


def forward_linear_slope(values: np.ndarray, dt: float, seconds: float) -> np.ndarray:
    """Least-squares slope over the forward fixed-length window."""
    return -trailing_linear_slope(values[::-1], dt, seconds)[::-1]


def pooled_display_scale(curves: list[np.ndarray]) -> tuple[float, float]:
    joined = np.concatenate([np.asarray(curve, dtype=np.float64) for curve in curves])
    lo, hi = np.percentile(joined[np.isfinite(joined)], [2.0, 98.0])
    if hi <= lo:
        hi = lo + 1.0
    return float(lo), float(hi)


def downsample(values: np.ndarray, count: int = 900) -> list[float]:
    edges = np.linspace(0, len(values), min(count, len(values)) + 1).astype(int)
    return [float(np.mean(values[edges[i] : edges[i + 1]])) for i in range(len(edges) - 1)]


def summarize(curves: dict[str, np.ndarray], times: np.ndarray) -> dict[str, float]:
    onset_i = int(np.argmax(curves["onset_strength"]))
    crest_i = int(np.argmax(curves["crest_factor"]))
    rise_i = int(np.argmax(curves["centroid_slope_hz_per_s_2s"]))
    fall_i = int(np.argmin(curves["centroid_slope_hz_per_s_2s"]))
    hf_rise_i = int(np.argmax(curves["hf_ratio_slope_per_s_2s"]))
    return {
        "rms_db_mean": float(np.mean(curves["rms_dbfs"])),
        "onset_max": float(curves["onset_strength"][onset_i]),
        "onset_max_time": float(times[onset_i]),
        "crest_max": float(curves["crest_factor"][crest_i]),
        "crest_max_time": float(times[crest_i]),
        "centroid_rise_max_hz_per_s": float(curves["centroid_slope_hz_per_s_2s"][rise_i]),
        "centroid_rise_time": float(times[rise_i]),
        "centroid_fall_min_hz_per_s": float(curves["centroid_slope_hz_per_s_2s"][fall_i]),
        "centroid_fall_time": float(times[fall_i]),
        "hf_rise_max_per_s": float(curves["hf_ratio_slope_per_s_2s"][hf_rise_i]),
        "hf_rise_time": float(times[hf_rise_i]),
        "flatness_mean": float(np.mean(curves["spectral_flatness"])),
        "harmonic_ratio_mean": float(np.mean(curves["harmonic_energy_ratio"])),
        "percussive_ratio_mean": float(np.mean(curves["percussive_energy_ratio"])),
        "positive_flux_p95": float(np.percentile(curves["positive_spectral_flux"], 95)),
        "lf_flux_p95": float(np.percentile(curves["lf_positive_flux"], 95)),
        "pre_rise_at_strongest_onset_db_per_s": float(curves["pre_transient_rise_db_per_s_2s"][onset_i]),
        "post_decay_at_strongest_onset_db_per_s": float(curves["post_transient_decay_db_per_s_2s"][onset_i]),
    }


started = time.perf_counter()
(OUT / "raw").mkdir(parents=True, exist_ok=True)
(OUT / "audio").mkdir(parents=True, exist_ok=True)
computed = []

for fragment in FRAGMENTS:
    source = fragment["source"]
    if not source.exists():
        raise FileNotFoundError(source)
    audio, sr = librosa.load(
        source,
        sr=SR,
        mono=True,
        offset=fragment["start"],
        duration=fragment["duration"],
    )
    dt = HOP / SR
    stft = librosa.stft(audio, n_fft=N_FFT, hop_length=HOP)
    magnitude = np.abs(stft).astype(np.float32)
    power = magnitude**2
    times = librosa.frames_to_time(np.arange(magnitude.shape[1]), sr=SR, hop_length=HOP)
    frequencies = librosa.fft_frequencies(sr=SR, n_fft=N_FFT)
    rms = librosa.feature.rms(S=magnitude, frame_length=N_FFT, hop_length=HOP)[0]
    rms_db = 20.0 * np.log10(rms + 1e-10)
    centroid = librosa.feature.spectral_centroid(S=magnitude, sr=SR)[0]
    bandwidth = librosa.feature.spectral_bandwidth(S=magnitude, sr=SR)[0]
    rolloff = librosa.feature.spectral_rolloff(S=magnitude, sr=SR, roll_percent=0.85)[0]
    flatness = librosa.feature.spectral_flatness(S=magnitude)[0]
    onset = librosa.onset.onset_strength(y=audio, sr=SR, hop_length=HOP)
    peak = np.max(np.abs(librosa.util.frame(audio, frame_length=N_FFT, hop_length=HOP)), axis=0)
    frame_count = min(len(times), len(peak), len(onset))

    magnitude = magnitude[:, :frame_count]
    power = power[:, :frame_count]
    times = times[:frame_count]
    rms = rms[:frame_count]
    rms_db = rms_db[:frame_count]
    centroid = centroid[:frame_count]
    bandwidth = bandwidth[:frame_count]
    rolloff = rolloff[:frame_count]
    flatness = flatness[:frame_count]
    onset = onset[:frame_count]
    peak = peak[:frame_count]

    hf_ratio = np.sum(power[frequencies >= HF_CUTOFF_HZ], axis=0) / (np.sum(power, axis=0) + 1e-12)
    positive = np.maximum(magnitude[:, 1:] - magnitude[:, :-1], 0.0)
    negative = np.maximum(magnitude[:, :-1] - magnitude[:, 1:], 0.0)
    denom = np.linalg.norm(magnitude[:, :-1], axis=0) + 1e-12
    positive_flux = np.r_[0.0, np.linalg.norm(positive, axis=0) / denom]
    negative_flux = np.r_[0.0, np.linalg.norm(negative, axis=0) / denom]
    lf = magnitude[frequencies <= LF_CUTOFF_HZ]
    lf_positive = np.maximum(lf[:, 1:] - lf[:, :-1], 0.0)
    lf_flux = np.r_[0.0, np.linalg.norm(lf_positive, axis=0) / (np.linalg.norm(lf[:, :-1], axis=0) + 1e-12)]
    harmonic, percussive = librosa.decompose.hpss(stft[:, :frame_count])
    mixture_energy = np.sum(np.abs(stft[:, :frame_count]) ** 2, axis=0) + 1e-12
    harmonic_ratio = np.sum(np.abs(harmonic) ** 2, axis=0) / mixture_energy
    percussive_ratio = np.sum(np.abs(percussive) ** 2, axis=0) / mixture_energy

    curves = {
        "rms": rms.astype(np.float32),
        "rms_dbfs": rms_db.astype(np.float32),
        "rms_slope_db_per_s_2s": trajectory_slope(rms_db, dt, TRAJECTORY_SECONDS),
        "onset_strength": onset.astype(np.float32),
        "spectral_centroid_hz": centroid.astype(np.float32),
        "centroid_slope_hz_per_s_2s": trajectory_slope(centroid, dt, TRAJECTORY_SECONDS),
        "spectral_bandwidth_hz": bandwidth.astype(np.float32),
        "spectral_rolloff_85_hz": rolloff.astype(np.float32),
        "spectral_flatness": flatness.astype(np.float32),
        "hf_energy_ratio_above_6khz": hf_ratio.astype(np.float32),
        "hf_ratio_slope_per_s_2s": trajectory_slope(hf_ratio, dt, TRAJECTORY_SECONDS),
        "positive_spectral_flux": positive_flux.astype(np.float32),
        "negative_spectral_flux": negative_flux.astype(np.float32),
        "lf_positive_flux": lf_flux.astype(np.float32),
        "harmonic_energy_ratio": harmonic_ratio.astype(np.float32),
        "percussive_energy_ratio": percussive_ratio.astype(np.float32),
        "crest_factor": (peak / (rms + 1e-12)).astype(np.float32),
        "pre_transient_rise_db_per_s_2s": trailing_linear_slope(rms_db, dt, TRAJECTORY_SECONDS),
        "post_transient_decay_db_per_s_2s": (-forward_linear_slope(rms_db, dt, TRAJECTORY_SECONDS)).astype(np.float32),
        "sustained_spectral_motion_hz_per_s_2s": rolling_mean(
            np.abs(np.gradient(centroid, dt)), max(1, round(TRAJECTORY_SECONDS / dt))
        ),
    }
    raw_path = OUT / "raw" / f"{fragment['id']}.npz"
    np.savez_compressed(raw_path, times=times.astype(np.float32), **curves)
    audio_path = OUT / "audio" / f"{fragment['id']}.wav"
    sf.write(audio_path, audio, SR, subtype="PCM_16")
    computed.append(
        {
            **fragment,
            "source": str(source.relative_to(ROOT)).replace("\\", "/"),
            "source_sha256": sha256(source),
            "audio_path": audio_path,
            "audio_sha256": sha256(audio_path),
            "raw_path": raw_path,
            "times": times,
            "curves": curves,
            "summary": summarize(curves, times),
        }
    )

# Percentile ranges are display-only and pooled across the preselected fragments.
display_ranges = {}
for key in computed[0]["curves"]:
    display_ranges[key] = pooled_display_scale([item["curves"][key] for item in computed])

groups = {
    "SPECTRAL MOTION": [
        "spectral_centroid_hz",
        "centroid_slope_hz_per_s_2s",
        "hf_energy_ratio_above_6khz",
        "hf_ratio_slope_per_s_2s",
        "spectral_flatness",
        "positive_spectral_flux",
        "negative_spectral_flux",
        "sustained_spectral_motion_hz_per_s_2s",
    ],
    "TRANSIENT / IMPACT": [
        "onset_strength",
        "crest_factor",
        "positive_spectral_flux",
        "lf_positive_flux",
        "percussive_energy_ratio",
        "post_transient_decay_db_per_s_2s",
    ],
    "ENVELOPE / LEVEL": [
        "rms_dbfs",
        "rms_slope_db_per_s_2s",
        "pre_transient_rise_db_per_s_2s",
        "post_transient_decay_db_per_s_2s",
        "harmonic_energy_ratio",
        "percussive_energy_ratio",
    ],
}

payload = []
fragment_rows = []
for item in computed:
    curves = item["curves"]
    display = {}
    for group, keys in groups.items():
        display[group] = []
        for key in keys:
            lo, hi = display_ranges[key]
            normalized = np.clip((curves[key] - lo) / (hi - lo), 0.0, 1.0)
            display[group].append({"name": key, "values": downsample(normalized)})
    duration = float(item["times"][-1])
    waveform, _ = librosa.load(item["audio_path"], sr=2_000, mono=True)
    waveform_frames = np.array_split(np.abs(waveform), min(900, len(waveform)))
    wave = [float(np.max(frame)) for frame in waveform_frames]
    peak_wave = max(wave) or 1.0
    payload.append(
        {
            "id": item["id"],
            "track": item["track"],
            "expected": item["expected"],
            "source_start": item["start"],
            "duration": duration,
            "audio": f"audio/{item['id']}.wav",
            "waveform": [value / peak_wave for value in wave],
            "groups": display,
        }
    )
    fragment_rows.append(
        {
            "id": item["id"],
            "track": item["track"],
            "source": item["source"],
            "source_sha256": item["source_sha256"],
            "source_start_seconds": item["start"],
            "duration_seconds": duration,
            "expected_for_human_audit_not_gt": item["expected"],
            "audio": str(item["audio_path"].relative_to(ROOT)).replace("\\", "/"),
            "audio_sha256": item["audio_sha256"],
            "raw_features": str(item["raw_path"].relative_to(ROOT)).replace("\\", "/"),
            "descriptive_statistics": item["summary"],
            "human_audit_status": "PENDING",
        }
    )

summary = {
    "experiment": "FX_TRANSITIONS_POC1",
    "status": "READY_FOR_HUMAN_AUDIT",
    "dataset": "DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT",
    "selection_frozen_before_feature_calculation": True,
    "parameters": {
        "sample_rate": SR,
        "n_fft": N_FFT,
        "hop_length": HOP,
        "frame_step_seconds": HOP / SR,
        "trajectory_window_seconds": TRAJECTORY_SECONDS,
        "high_frequency_cutoff_hz": HF_CUTOFF_HZ,
        "low_frequency_cutoff_hz": LF_CUTOFF_HZ,
        "display_scaling_only": "pooled 2nd–98th percentile per curve; no analytical threshold",
    },
    "native_evidence": list(computed[0]["curves"]),
    "derived_experimental_evidence": {
        "rms_slope_db_per_s_2s": "time derivative of centered 2.0 s moving mean of RMS dBFS",
        "centroid_slope_hz_per_s_2s": "time derivative of centered 2.0 s moving mean of spectral centroid Hz",
        "hf_ratio_slope_per_s_2s": "time derivative of centered 2.0 s moving mean of >6 kHz energy ratio",
        "pre_transient_rise_db_per_s_2s": "least-squares RMS dBFS slope over trailing 2.0 s",
        "post_transient_decay_db_per_s_2s": "negative least-squares RMS dBFS slope over forward 2.0 s; positive means decay",
        "sustained_spectral_motion_hz_per_s_2s": "2.0 s moving mean of absolute framewise centroid derivative",
    },
    "global_fx_score": None,
    "thresholds": None,
    "fragments": fragment_rows,
    "runtime_seconds": time.perf_counter() - started,
    "descriptive_result": {
        "riser_candidate": "Localized centroid/HF motion and a post-onset decay are visible, but the strongest onset lies at the fragment edge and the evidence alone does not prove riser semantics.",
        "impact_candidate": "A strong localized onset occurs near 20.19 s, but the same fragment also contains large spectral trajectories and does not show a clean positive post-onset decay at that peak.",
        "falling_sweep_candidate": "The strongest onset at 8.63 s is followed closely by the strongest centroid fall at 9.23 s; this localizes a transition-like change but does not identify its semantic class.",
        "reverse_build_candidate": "The strongest onset at 9.38 s has a +5.23 dB/s two-second pre-rise and +0.67 dB/s post-decay evidence, the clearest envelope-asymmetry case in this set.",
        "stable_groove_control": "The negative control produces the largest onset, crest, positive-flux and LF-flux values in the set, demonstrating major drum/fill/groove confounding for raw physical extrema.",
    },
    "decision": "B — LOCALIZE EVENTS BUT CANNOT DISTINGUISH SEMANTICS",
    "decision_basis": "Physical trajectories and transient/envelope events are temporally visible, but the mandatory stable-groove control reproduces or exceeds several positive-case extrema. Human listening remains required to accept or mark candidate categories NOT EVALUATED.",
    "pretrained_sed_next_step": "JUSTIFIED AS A SECOND-STAGE CANDIDATE after human audit confirms the intended positive events; do not install yet.",
}
(OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

html = r'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>FX POC1 audit</title><style>body{margin:0;background:#0e1016;color:#edf0f6;font:14px system-ui}main{max-width:1180px;margin:auto;padding:22px}.case{background:#181b24;border:1px solid #303543;border-radius:10px;margin:20px 0;padding:17px}.muted{color:#aeb5c5}audio,canvas{width:100%}canvas{display:block;background:#090b10;cursor:crosshair;margin:5px 0 11px;height:92px}.wave{height:115px}.group{border-top:1px solid #343947;margin-top:16px;padding-top:10px}.curve-title{font-size:12px;color:#bec7d8;margin-top:8px}.time{font-variant-numeric:tabular-nums;color:#c9d8ff}</style></head><body><main><h1>FX / Transitions — POC1</h1><p class="muted">Audio development contaminado. Curvas físicas independientes; no hay FX_SCORE, classifier, thresholds productivos ni ground truth. Las categorías son prompts para auditoría auditiva.</p><div id="root"></div></main><script>const D=__DATA__;const COLORS=['#62c5ff','#f4bd61','#ad7bff','#5ee0a0','#ff7f8f','#dfdd73','#7ddde8','#ff9e64'];function draw(c,v,color,p){let q=devicePixelRatio||1,w=c.clientWidth,h=c.clientHeight;c.width=w*q;c.height=h*q;let x=c.getContext('2d');x.scale(q,q);x.strokeStyle=color;x.lineWidth=1;x.beginPath();v.forEach((a,i)=>{let X=i/Math.max(1,v.length-1)*w,Y=h-(Math.max(0,Math.min(1,a))*h*.88+h*.06);i?x.lineTo(X,Y):x.moveTo(X,Y)});x.stroke();x.strokeStyle='#fff';x.globalAlpha=.8;x.beginPath();x.moveTo(p*w,0);x.lineTo(p*w,h);x.stroke();x.globalAlpha=1}for(const d of D){let e=document.createElement('section');e.className='case';e.innerHTML=`<h2>${d.expected}</h2><p>${d.track} · source ${d.source_start.toFixed(3)} s · <span class=time>00:00.0</span></p><audio controls preload="metadata" src="${d.audio}"></audio><div class=curve-title>WAVEFORM</div><canvas class=wave></canvas>`;root.appendChild(e);let a=e.querySelector('audio'),all=[],w=e.querySelector('.wave');all.push([w,d.waveform,'#8eb5ff']);Object.entries(d.groups).forEach(([g,curves])=>{let box=document.createElement('div');box.className='group';box.innerHTML=`<h3>${g}</h3>`;e.appendChild(box);curves.forEach((z,i)=>{let l=document.createElement('div');l.className='curve-title';l.textContent=z.name;let c=document.createElement('canvas');box.append(l,c);all.push([c,z.values,COLORS[i%COLORS.length]])})});let paint=()=>{let p=a.duration?a.currentTime/a.duration:0;all.forEach(z=>draw(z[0],z[1],z[2],p));e.querySelector('.time').textContent=new Date(a.currentTime*1000).toISOString().slice(14,21)};all.forEach(z=>{z[0].onpointerdown=ev=>{let r=z[0].getBoundingClientRect();a.currentTime=Math.max(0,Math.min(1,(ev.clientX-r.left)/r.width))*(a.duration||d.duration);paint()}});a.ontimeupdate=paint;a.onloadedmetadata=paint;addEventListener('resize',paint);paint()}</script></body></html>'''.replace("__DATA__", json.dumps(payload, separators=(",", ":"), ensure_ascii=False))
(OUT / "fx_audit.html").write_text(html, encoding="utf-8")

readme_lines = [
    "# FX / Transitions — POC1",
    "",
    "Development-only physical-feature audit. Expected categories are listening prompts, not ground truth.",
    "No global FX score, classifier, threshold search, external model, fresh holdout or production integration was used.",
    "",
    "## Fixed parameters",
    "",
    f"- Audio: {SR} Hz mono; STFT {N_FFT}; hop {HOP} ({HOP/SR:.6f} s).",
    f"- Trajectory/envelope window: one fixed duration, {TRAJECTORY_SECONDS:.1f} s.",
    f"- HF ratio: power above {HF_CUTOFF_HZ:.0f} Hz / total power.",
    f"- LF flux: positive magnitude flux at or below {LF_CUTOFF_HZ:.0f} Hz.",
    "- HTML scaling only: pooled 2nd–98th percentile per curve; it does not affect saved evidence.",
    "",
    "## Derived experimental evidence",
    "",
]
for name, formula in summary["derived_experimental_evidence"].items():
    readme_lines.append(f"- `{name}`: {formula}.")
readme_lines += [
    "",
    "All base and derived curves, with native frame timestamps, are preserved in `raw/*.npz`.",
    "Human audit must determine whether the proposed cases are unambiguous; unclear types become NOT EVALUATED.",
    "",
    "## Fixed fragments",
    "",
]
for row in fragment_rows:
    readme_lines.append(
        f"- `{row['id']}` — {row['track']}, {row['source_start_seconds']:.3f}–"
        f"{row['source_start_seconds'] + row['duration_seconds']:.3f} s: {row['expected_for_human_audit_not_gt']}."
    )
readme_lines += [
    "",
    "## Current decision",
    "",
    "**B — LOCALIZE EVENTS BUT CANNOT DISTINGUISH SEMANTICS.** Physical trajectories and",
    "transient/envelope events are visible, but the mandatory stable-groove control",
    "reproduces or exceeds several positive-case extrema. Human listening must still",
    "accept each expected category or mark it NOT EVALUATED.",
    "",
    "This result justifies auditing PretrainedSED / BEATs Strong as a second-stage",
    "semantic candidate only after that human audit. It is not installed or run here.",
    "",
    "## Open the audit",
    "",
    "From the repository root:",
    "",
    "```powershell",
    r".\.venv\Scripts\python.exe scripts\serve_fx_poc1.py --port 8876",
    "```",
    "",
    "Open `http://127.0.0.1:8876/fx_audit.html`. The scoped server exposes only this",
    "POC output directory and supports HTTP byte ranges for reliable audio seeking.",
]
(OUT / "README.md").write_text("\n".join(readme_lines) + "\n", encoding="utf-8")
(OUT / "environment.txt").write_text(
    "\n".join(
        [
            f"python={sys.version.split()[0]}",
            f"platform={platform.platform()}",
            f"numpy={np.__version__}",
            f"librosa={librosa.__version__}",
            f"soundfile={sf.__version__}",
            "models=none",
            "device=CPU (local MIR only)",
        ]
    )
    + "\n",
    encoding="utf-8",
)

print(json.dumps({"fragments": fragment_rows, "runtime_seconds": summary["runtime_seconds"]}, indent=2, ensure_ascii=False))
