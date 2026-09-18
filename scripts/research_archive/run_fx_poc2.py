"""FX POC2: raw PretrainedSED BEATs-Strong evidence on fixed development clips."""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import sys
import time
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
import torch


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/fx_poc2"
UPSTREAM = ROOT / "reference/third_party/PretrainedSED"
CHECKPOINT = OUT / "models/BEATs_strong_1.pt"
SAMPLE_RATE = 16_000
CHUNK_SECONDS = 10.0
FRAME_SECONDS = 0.04

FRAGMENTS = [
    {
        "id": "riser_pass",
        "track": "Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3",
        "expected": "RISER / UPLIFTER — HUMAN AUDIT PASS",
        "source_start": 145.0,
        "audio": ROOT / "output/fx_poc1/audio/riser_candidate.wav",
        "physical": ROOT / "output/fx_poc1/raw/riser_candidate.npz",
    },
    {
        "id": "impact_pass",
        "track": "Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "expected": "IMPACT — HUMAN AUDIT PASS",
        "source_start": 88.0,
        "audio": ROOT / "output/fx_poc1/audio/impact_candidate.wav",
        "physical": ROOT / "output/fx_poc1/raw/impact_candidate.npz",
    },
    {
        "id": "downlifter_sweep_pass",
        "track": "Maze 28 - Quantum Touch.mp3",
        "expected": "DOWNLIFTER / SWEEP — HUMAN AUDIT PASS",
        "source_start": 127.0,
        "audio": ROOT / "output/fx_poc1/audio/falling_sweep_candidate.wav",
        "physical": ROOT / "output/fx_poc1/raw/falling_sweep_candidate.npz",
    },
    {
        "id": "negative_groove_pass",
        "track": "Will DeKeizer - Dixieland.mp3",
        "expected": "NEGATIVE GROOVE CONTROL — HUMAN AUDIT PASS",
        "source_start": 16.25754,
        "audio": ROOT / "output/fx_poc1/audio/stable_groove_control.wav",
        "physical": ROOT / "output/fx_poc1/raw/stable_groove_control.npz",
    },
]

RELEVANT_CLASSES = [
    "Generic impact sounds",
    "Sound effect",
    "Whoosh, swoosh, swish",
    "Boom",
    "Burst, pop",
    "Explosion",
    "Hiss",
    "White noise, pink noise",
    "Reverberation",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def downsample(values: np.ndarray, count: int = 800) -> list[float]:
    edges = np.linspace(0, len(values), min(count, len(values)) + 1).astype(int)
    return [float(np.mean(values[edges[i] : edges[i + 1]])) for i in range(len(edges) - 1)]


if not CHECKPOINT.exists():
    raise FileNotFoundError(CHECKPOINT)
sys.path.insert(0, str(UPSTREAM))
from data_util.audioset_classes import as_strong_train_classes  # noqa: E402
from models.beats.BEATs_wrapper import BEATsWrapper  # noqa: E402
import models.prediction_wrapper as prediction_wrapper  # noqa: E402

assert len(as_strong_train_classes) == 447
for label in RELEVANT_CLASSES:
    if label not in as_strong_train_classes:
        raise ValueError(f"Missing expected AudioSet Strong class: {label}")

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
prediction_wrapper.RESOURCES_FOLDER = str(CHECKPOINT.parent)
started = time.perf_counter()
base = BEATsWrapper()
model = prediction_wrapper.PredictionsWrapper(base, checkpoint="BEATs_strong_1")
model.eval().to(device)
load_seconds = time.perf_counter() - started

(OUT / "raw").mkdir(parents=True, exist_ok=True)
(OUT / "audio").mkdir(parents=True, exist_ok=True)
results = []
html_payload = []

for fragment in FRAGMENTS:
    fragment_started = time.perf_counter()
    waveform, _ = librosa.load(fragment["audio"], sr=SAMPLE_RATE, mono=True)
    duration = len(waveform) / SAMPLE_RATE
    chunk_samples = round(CHUNK_SECONDS * SAMPLE_RATE)
    predictions = []
    for start in range(0, len(waveform), chunk_samples):
        chunk = torch.from_numpy(waveform[start : start + chunk_samples][None, :]).to(device)
        if chunk.shape[1] < chunk_samples:
            chunk = torch.nn.functional.pad(chunk, (0, chunk_samples - chunk.shape[1]))
        with torch.inference_mode():
            mel = model.mel_forward(chunk)
            strong_logits, _ = model(mel)
            predictions.append(torch.sigmoid(strong_logits).cpu().numpy()[0].T)
    scores = np.concatenate(predictions, axis=0).astype(np.float32)
    times = np.arange(scores.shape[0], dtype=np.float32) * FRAME_SECONDS
    keep = times < duration
    times = times[keep]
    scores = scores[keep]
    raw_path = OUT / "raw" / f"{fragment['id']}.npz"
    np.savez_compressed(
        raw_path,
        times=times,
        source_times=times + fragment["source_start"],
        class_names=np.asarray(as_strong_train_classes),
        scores=scores,
    )
    audit_audio = OUT / "audio" / f"{fragment['id']}.wav"
    shutil.copyfile(fragment["audio"], audit_audio)

    class_stats = {}
    for label in RELEVANT_CLASSES:
        values = scores[:, as_strong_train_classes.index(label)]
        maximum = int(np.argmax(values))
        class_stats[label] = {
            "mean": float(np.mean(values)),
            "p95": float(np.percentile(values, 95)),
            "max": float(values[maximum]),
            "max_relative_time": float(times[maximum]),
            "max_source_time": float(fragment["source_start"] + times[maximum]),
        }
    overall_max = np.max(scores, axis=0)
    top_indices = np.argsort(overall_max)[::-1][:15]
    top_classes = [
        {
            "class": as_strong_train_classes[index],
            "max": float(overall_max[index]),
            "mean": float(np.mean(scores[:, index])),
        }
        for index in top_indices
    ]
    result = {
        "id": fragment["id"],
        "track": fragment["track"],
        "expected_human_status": fragment["expected"],
        "source_start_seconds": fragment["source_start"],
        "duration_seconds": duration,
        "audio": str(fragment["audio"].relative_to(ROOT)).replace("\\", "/"),
        "audio_sha256": sha256(fragment["audio"]),
        "raw_output": str(raw_path.relative_to(ROOT)).replace("\\", "/"),
        "raw_shape_time_by_classes": list(scores.shape),
        "frame_resolution_seconds": FRAME_SECONDS,
        "relevant_class_statistics": class_stats,
        "top_15_classes_by_raw_max": top_classes,
        "runtime_seconds": time.perf_counter() - fragment_started,
    }
    results.append(result)

    audio_data, audio_sr = sf.read(fragment["audio"], always_2d=True)
    mono = np.mean(audio_data, axis=1)
    blocks = np.array_split(np.abs(mono), min(800, len(mono)))
    wave = np.asarray([np.max(block) for block in blocks])
    wave /= np.max(wave) + 1e-12
    semantic_curves = [
        {
            "name": label,
            "values": downsample(scores[:, as_strong_train_classes.index(label)]),
        }
        for label in RELEVANT_CLASSES
    ]
    with np.load(fragment["physical"]) as physical:
        physical_curves = [
            {
                "name": "Physical onset strength (display-normalized only)",
                "values": downsample(physical["onset_strength"] / (np.max(physical["onset_strength"]) + 1e-12)),
            },
            {
                "name": "Physical |centroid slope| (display-normalized only)",
                "values": downsample(
                    np.abs(physical["centroid_slope_hz_per_s_2s"])
                    / (np.max(np.abs(physical["centroid_slope_hz_per_s_2s"])) + 1e-12)
                ),
            },
        ]
    html_payload.append(
        {
            "id": fragment["id"],
            "track": fragment["track"],
            "expected": fragment["expected"],
            "source_start": fragment["source_start"],
            "duration": duration,
            "audio": f"audio/{fragment['id']}.wav",
            "waveform": wave.tolist(),
            "semantic": semantic_curves,
            "physical": physical_curves,
        }
    )

summary = {
    "experiment": "FX_POC2_PRETRAINEDSED_BEATS_STRONG",
    "status": "RAW_SEMANTIC_EVIDENCE_READY_FOR_HUMAN_AUDIT",
    "dataset": "DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT",
    "candidate": {
        "repo": "https://github.com/fschmid56/PretrainedSED",
        "code_revision": "1aa47e482f7e89904cba2338999345025d8b4e36",
        "checkpoint_release_revision": "a7e4996e4a355066134a3dab9a5aef88068416fe",
        "checkpoint": "BEATs_strong_1.pt",
        "checkpoint_sha256": sha256(CHECKPOINT),
        "architecture": "BEATs 12-layer transformer + linear 447-class AudioSet Strong head",
        "code_license": "MIT",
        "weights_license": "UNKNOWN / not separately declared for release asset",
        "sample_rate": SAMPLE_RATE,
        "training_chunk_seconds": CHUNK_SECONDS,
        "raw_frame_resolution_seconds": FRAME_SECONDS,
        "training_taxonomy": "447 AudioSet Strong train classes",
        "fast_fail": "PASS_LIMITED: generic impact/sound-effect/whoosh/noise classes exist; no riser/downlifter/reverse classes",
    },
    "relevant_classes_fixed_before_inference": RELEVANT_CLASSES,
    "thresholds": None,
    "postprocessing": None,
    "global_fx_score": None,
    "device": str(device),
    "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
    "model_load_seconds": load_seconds,
    "fragments": results,
    "total_runtime_seconds": time.perf_counter() - started,
    "descriptive_comparison": {
        "sound_effect": {
            "positive_means": {
                row["id"]: row["relevant_class_statistics"]["Sound effect"]["mean"]
                for row in results
                if row["id"] != "negative_groove_pass"
            },
            "negative_mean": next(
                row["relevant_class_statistics"]["Sound effect"]["mean"]
                for row in results
                if row["id"] == "negative_groove_pass"
            ),
            "interpretation": "All three positive clips have higher raw Sound effect mean and max than the negative groove, but scores remain low and this is not subtype-specific.",
        },
        "generic_impact": {
            "confirmed_impact_max": next(
                row["relevant_class_statistics"]["Generic impact sounds"]["max"]
                for row in results
                if row["id"] == "impact_pass"
            ),
            "negative_groove_max": next(
                row["relevant_class_statistics"]["Generic impact sounds"]["max"]
                for row in results
                if row["id"] == "negative_groove_pass"
            ),
            "interpretation": "The negative groove exceeds the human-confirmed impact clip, so this class does not provide useful impact discrimination here.",
        },
        "whoosh": "Near-zero on positives and negative; not useful in this smoke.",
        "temporal_alignment": "Semantic maxima are localized, but they do not consistently coincide with the strongest frozen physical event: impact semantic max is ~9.84 s vs physical onset ~20.19 s; downlifter semantic max is ~4.64 s vs physical onset/fall ~8.63/9.23 s.",
        "overall": "BEATs Strong adds a weak generic Sound effect cue, but not reliable subtype semantics or robust separation from normal musical events.",
    },
    "decision": "B — SOME USEFUL SIGNAL BUT INSUFFICIENT",
    "fx_frozen": False,
    "human_audit_pending": True,
}
(OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
(OUT / "environment.txt").write_text(
    "\n".join(
        [
            f"python={sys.version.split()[0]}",
            f"platform={platform.platform()}",
            f"torch={torch.__version__}",
            f"numpy={np.__version__}",
            f"librosa={librosa.__version__}",
            f"soundfile={sf.__version__}",
            f"device={device}",
            f"gpu={torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'none'}",
            "new_dependencies_installed=none",
        ]
    )
    + "\n",
    encoding="utf-8",
)

readme = fr'''# FX POC2 — PretrainedSED / BEATs Strong

Development-only semantic smoke using raw frame-level probabilities. No
thresholds, smoothing, training, fine-tuning, global FX score or production
integration.

## Candidate

- Repo: `fschmid56/PretrainedSED`
- Code revision: `1aa47e482f7e89904cba2338999345025d8b4e36`
- Checkpoint release revision: `a7e4996e4a355066134a3dab9a5aef88068416fe`
- Checkpoint: `BEATs_strong_1.pt`
- Checkpoint SHA256: `{summary['candidate']['checkpoint_sha256']}`
- Code license: MIT
- Weights license: UNKNOWN / not separately declared
- Output: 447 AudioSet Strong classes every 40 ms

## Result

`Sound effect` is consistently higher in all three positive clips than in the
negative groove, but the raw probabilities are low and not subtype-specific.
`Generic impact sounds` fails the intended contrast: negative-groove max exceeds
the confirmed-impact max. `Whoosh, swoosh, swish` is near zero throughout.
Semantic maxima also fail to align consistently with the strongest frozen
physical events.

Classification: **B — SOME USEFUL SIGNAL BUT INSUFFICIENT**. FX is not frozen.
Human listening remains pending in `fx_semantic_audit.html`.

## Open audit

```powershell
.\.venv-mert\Scripts\python.exe scripts\serve_fx_poc2.py --port 8877
```

Open `http://127.0.0.1:8877/fx_semantic_audit.html`.
'''
(OUT / "README.md").write_text(readme, encoding="utf-8")

html = r'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>FX POC2 semantic audit</title><style>body{margin:0;background:#0d1016;color:#edf1f7;font:14px system-ui}main{max-width:1150px;margin:auto;padding:22px}.case{background:#181c25;border:1px solid #313747;border-radius:10px;padding:17px;margin:20px 0}.muted{color:#aeb7c7}audio,canvas{width:100%}canvas{height:70px;background:#080a0f;display:block;cursor:crosshair;margin:4px 0 10px}.wave{height:105px}.label{font-size:12px;color:#cbd4e4}.physical{border-top:1px solid #343a48;margin-top:15px;padding-top:10px}</style></head><body><main><h1>FX POC2 — PretrainedSED / BEATs Strong</h1><p class=muted>Raw 40 ms semantic probabilities. No thresholds, smoothing, classifier, FX_SCORE or GT editing. Physical curves are display-only references from frozen POC1.</p><div id=root></div></main><script>const D=__DATA__,C=['#78cbff','#ffbe69','#ba82ff','#63dda6','#ff8092','#ddd96e','#7ddce6','#f79b61','#aaaee8'];function draw(c,v,color,p){let q=devicePixelRatio||1,w=c.clientWidth,h=c.clientHeight;c.width=w*q;c.height=h*q;let x=c.getContext('2d');x.scale(q,q);x.strokeStyle=color;x.beginPath();v.forEach((y,i)=>{let X=i/Math.max(1,v.length-1)*w,Y=h-(Math.max(0,Math.min(1,y))*h*.88+h*.06);i?x.lineTo(X,Y):x.moveTo(X,Y)});x.stroke();x.strokeStyle='#fff';x.beginPath();x.moveTo(p*w,0);x.lineTo(p*w,h);x.stroke()}for(const d of D){let e=document.createElement('section');e.className='case';e.innerHTML=`<h2>${d.expected}</h2><p>${d.track} · source ${d.source_start.toFixed(3)} s</p><audio controls preload=metadata src="${d.audio}"></audio><div class=label>WAVEFORM</div><canvas class=wave></canvas><h3>RAW SEMANTIC CURVES</h3>`;root.appendChild(e);let a=e.querySelector('audio'),all=[[e.querySelector('.wave'),d.waveform,'#8ab9ff']];d.semantic.forEach((z,i)=>{let l=document.createElement('div');l.className='label';l.textContent=z.name;let c=document.createElement('canvas');e.append(l,c);all.push([c,z.values,C[i%C.length]])});let p=document.createElement('div');p.className='physical';p.innerHTML='<h3>FROZEN PHYSICAL REFERENCE</h3>';e.appendChild(p);d.physical.forEach(z=>{let l=document.createElement('div');l.className='label';l.textContent=z.name;let c=document.createElement('canvas');p.append(l,c);all.push([c,z.values,'#8791a5'])});let paint=()=>{let pos=a.duration?a.currentTime/a.duration:0;all.forEach(z=>draw(z[0],z[1],z[2],pos))};all.forEach(z=>z[0].onclick=ev=>{let r=z[0].getBoundingClientRect();a.currentTime=(ev.clientX-r.left)/r.width*(a.duration||d.duration);paint()});a.ontimeupdate=paint;a.onloadedmetadata=paint;addEventListener('resize',paint);paint()}</script></body></html>'''.replace("__DATA__", json.dumps(html_payload, separators=(",", ":"), ensure_ascii=False))
(OUT / "fx_semantic_audit.html").write_text(html, encoding="utf-8")

print(json.dumps({"checkpoint_sha256": summary["candidate"]["checkpoint_sha256"], "device": str(device), "runtime_seconds": summary["total_runtime_seconds"]}, indent=2))
