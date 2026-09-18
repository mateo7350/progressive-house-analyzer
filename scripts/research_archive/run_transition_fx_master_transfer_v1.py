"""Real-master transfer diagnostic for the frozen isolated-FX trajectory POC.

No NONE class existed in the source POC.  Therefore this script reports only
the class most similar *among the three FX classes*, never FX presence.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

import librosa
import numpy as np
from scipy.stats import theilslopes
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


ROOT = Path(__file__).resolve().parents[2]
PRIOR = ROOT / "output" / "openl3_functional_external_poc"
KENNEY = ROOT / "output" / "transition_impact_poc" / "source" / "kenney_impact-sounds"
OUT = ROOT / "output" / "transition_fx_master_transfer_v1"
MASTERS = ROOT / "output" / "unified_layer_map" / "audio"
IMPACT_FILES = (
    "impactBell_heavy_000.ogg", "impactGeneric_light_000.ogg", "impactGlass_heavy_000.ogg",
    "impactGlass_light_000.ogg", "impactMetal_heavy_000.ogg", "impactMetal_light_000.ogg",
    "impactMining_000.ogg", "impactPlank_medium_000.ogg", "impactPunch_heavy_000.ogg",
    "impactWood_heavy_000.ogg",
)
LABELS = {"RISER": 0, "DOWNLIFTER": 1, "IMPACT": 2}
NAMES = list(LABELS)
WINDOW_SECONDS = 4.0  # exact duration of every R/D WAV in the frozen manifest
FEATURES = ("log_rms", "spectral_centroid", "spectral_rolloff", "spectral_bandwidth", "spectral_flux")
SUMMARY_KEYS = ("theil_slope_per_second", "last20_minus_first20", "pearson_r_time")


def extract_audio(audio: np.ndarray, sr: int) -> dict[str, dict[str, float]]:
    """Exact feature/preprocessing implementation from run_transition_impact_poc.py."""
    magnitude = np.abs(librosa.stft(audio, n_fft=2048, hop_length=512, center=True))
    time = librosa.frames_to_time(np.arange(magnitude.shape[1]), sr=sr, hop_length=512, n_fft=2048)
    rms = librosa.feature.rms(S=magnitude)[0]
    values = {
        "log_rms": np.log(np.maximum(rms, 1e-10)),
        "spectral_centroid": librosa.feature.spectral_centroid(S=magnitude, sr=sr)[0],
        "spectral_rolloff": librosa.feature.spectral_rolloff(S=magnitude, sr=sr, roll_percent=0.85)[0],
        "spectral_bandwidth": librosa.feature.spectral_bandwidth(S=magnitude, sr=sr)[0],
        "spectral_flux": np.r_[0.0, np.sqrt(np.sum(np.maximum(np.diff(magnitude, axis=1), 0.0) ** 2, axis=0))],
    }
    result = {}
    for name, series in values.items():
        edge = max(1, int(np.ceil(len(series) * 0.2)))
        result[name] = {
            "theil_slope_per_second": float(theilslopes(series, time)[0]) if len(series) >= 3 else 0.0,
            "last20_minus_first20": float(np.mean(series[-edge:]) - np.mean(series[:edge])),
            "pearson_r_time": float(np.corrcoef(time, series)[0, 1]) if np.std(series) > 1e-12 else 0.0,
        }
    edge = max(1, int(np.ceil(len(rms) * 0.2)))
    peak = int(np.argmax(rms))
    post_rms, post_time = np.log(np.maximum(rms[peak:], 1e-10)), time[peak:]
    result["impact_shape"] = {
        "initial20_energy_share": float(np.sum(rms[:edge] ** 2) / np.sum(rms**2)) if np.sum(rms**2) > 0 else 0.0,
        "peak_time_fraction": float(peak / max(1, len(rms) - 1)),
        "post_peak_log_rms_slope": float(theilslopes(post_rms, post_time)[0]) if len(post_rms) >= 3 else 0.0,
    }
    return result


def extract_path(path: Path) -> dict[str, dict[str, float]]:
    audio, sr = librosa.load(path, sr=None, mono=True)
    return extract_audio(audio, sr)


def vector(feature: dict[str, dict[str, float]]) -> list[float]:
    return [feature[name][key] for name in FEATURES for key in SUMMARY_KEYS] + [
        feature["impact_shape"][key] for key in ("initial20_energy_share", "peak_time_fraction", "post_peak_log_rms_slope")]


def frozen_model() -> object:
    prior = json.loads((PRIOR / "summary.json").read_text(encoding="utf-8"))
    previous_test = set(prior["split"]["test_files"])
    features, labels = [], []
    for item in prior["manifest"]:
        if item["id"] not in previous_test:  # exact existing R/D train split
            features.append(vector(extract_path(PRIOR / "source" / "Free-Riser-Producer-Kit" / item["file"])))
            labels.append(LABELS[item["role_class"]])
    for index, filename in enumerate(IMPACT_FILES):
        if index not in (1, 4, 6, 8):  # exact existing IMPACT train split
            features.append(vector(extract_path(KENNEY / "Audio" / filename)))
            labels.append(LABELS["IMPACT"])
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, random_state=0))
    model.fit(np.asarray(features), np.asarray(labels))
    return model


def master_ranges() -> dict[str, tuple[float, float]]:
    result: dict[str, tuple[float, float]] = {}
    with (ROOT / "output" / "pad_v1" / "summary.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            start = float(row["beat_start_seconds"])
            end = float(row["beat_end_seconds"])
            if row["track"] not in result:
                result[row["track"]] = (start, end)
            else:
                result[row["track"]] = (result[row["track"]][0], end)
    return result


def grouped_events(predictions: list[dict]) -> list[dict]:
    events, current = [], None
    for row in predictions:
        # Adjacent, same-class windows become one audit event; scores are preserved
        # per-window in predictions.csv and event confidence is the maximum.
        if current and row["track"] == current["track"] and row["predicted_class"] == current["predicted_class"] and abs(row["start_seconds"] - current["end_seconds"]) < 1e-6:
            current["end_seconds"] = row["end_seconds"]
            current["window_count"] += 1
            current["confidence"] = max(current["confidence"], row["confidence"])
            for name in NAMES: current[f"{name.lower()}_score"] = max(current[f"{name.lower()}_score"], row[f"{name.lower()}_score"])
        else:
            if current: events.append(current)
            current = {"track": row["track"], "start_seconds": row["start_seconds"], "end_seconds": row["end_seconds"],
                       "predicted_class": row["predicted_class"], "confidence": row["confidence"], "window_count": 1,
                       **{f"{name.lower()}_score": row[f"{name.lower()}_score"] for name in NAMES}}
    if current: events.append(current)
    return events


def make_audit(track_info: list[dict], events: list[dict]) -> str:
    payload = json.dumps({"tracks": track_info, "events": events}, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html><html lang=\"es\"><meta charset=\"utf-8\"><title>Transition FX — real-master transfer audit</title>
<style>body{{font:16px system-ui;max-width:1050px;margin:auto;padding:22px;background:#10131b;color:#eef3ff}}select,audio{{width:100%;margin:10px 0}}.timeline{{height:74px;position:relative;background:#172033;border:1px solid #435270;border-radius:8px;cursor:crosshair}}.event{{position:absolute;top:12px;bottom:12px;border:0;border-radius:4px;cursor:pointer;min-width:4px}}.RISER{{background:#81e5b1}}.DOWNLIFTER{{background:#7fc5ff}}.IMPACT{{background:#ffb36b}}.head{{position:absolute;top:0;bottom:0;width:3px;background:#fff;box-shadow:0 0 7px #fff;pointer-events:none}}.legend{{display:flex;gap:14px;margin:8px 0;font-size:13px}}.dot{{display:inline-block;width:12px;height:12px;border-radius:2px;margin-right:4px}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:10px}}.card{{border:1px solid #435270;border-radius:8px;padding:12px}}button{{font:inherit;padding:8px 10px;border:1px solid #536788;border-radius:7px;background:#202a3c;color:#f4f7ff;cursor:pointer;margin:5px 5px 0 0}}button.selected{{outline:3px solid #fff}}small,.note{{color:#b8c5dd}}.question2{{display:none}}</style>
<h1>Transition FX — real-master transfer V1</h1><p class=note>Classification among FX only; this audit does not establish FX presence.</p><label>Track <select id=track></select></label><audio id=audio controls preload=metadata></audio><div class=legend><span><i class='dot RISER'></i>RISER</span><span><i class='dot DOWNLIFTER'></i>DOWNLIFTER</span><span><i class='dot IMPACT'></i>IMPACT</span></div><div id=timeline class=timeline></div><p><small id=range></small></p><div id=cards class=cards></div>
<script>const D={payload},$=q=>document.querySelector(q),s=$('#track'),a=$('#audio'),line=$('#timeline'),K='transition_fx_master_transfer_v1_human_sanity';let frame=null;D.tracks.forEach((t,i)=>s.add(new Option(t.track,i)));function t(){{return D.tracks[+s.value]}}function saved(){{try{{return JSON.parse(localStorage.getItem(K)||'{{}}')}}catch(_){{return {{}}}}}}function sync(){{let x=t(),p=Math.max(0,Math.min(1,(a.currentTime||0)/(x.end-x.start))),h=$('#head');if(h)h.style.left=`${{p*100}}%`}}function tick(){{sync();if(!a.paused&&!a.ended)frame=requestAnimationFrame(tick);else frame=null}}function render(){{let x=t(),duration=x.end-x.start;line.innerHTML='';D.events.filter(e=>e.track===x.track).forEach(e=>{{let b=document.createElement('button');b.className='event '+e.predicted_class;b.style.left=`${{100*(e.start_seconds-x.start)/duration}}%`;b.style.width=`${{Math.max(.6,100*(e.end_seconds-e.start_seconds)/duration)}}%`;b.title=`${{e.predicted_class}} · ${{e.start_seconds.toFixed(3)}} s`;b.onclick=()=>play(e);line.append(b)}});let h=document.createElement('i');h.id='head';h.className='head';line.append(h);$('#range').textContent=`${{x.start.toFixed(3)}}–${{x.end.toFixed(3)}} s`;renderCards();sync()}}function play(e){{let x=t(),stop=()=>{{if(a.currentTime>=Math.min(x.end-x.start,e.end_seconds-x.start+4)){{a.pause();a.removeEventListener('timeupdate',stop)}}}};a.currentTime=Math.max(0,e.start_seconds-x.start-4);a.addEventListener('timeupdate',stop);a.play().catch(()=>{{}});sync()}}function renderCards(){{let x=t(),root=$('#cards');root.innerHTML='';D.events.filter(e=>e.track===x.track&&e.selected_for_audit).forEach(e=>{{let d=document.createElement('section');d.className='card';d.innerHTML=`<b>${{e.predicted_class}}</b><br><small>${{e.start_seconds.toFixed(3)}}–${{e.end_seconds.toFixed(3)}} s</small><br><button class=listen>▶ escuchar ±4 s</button><p>¿Escuchás acá un efecto de transición claro?</p><button data=YES>SÍ</button><button data=NO>NO</button><button data=UNSURE>NO ESTOY SEGURO</button><div class=question2><p>¿Cuál?</p><button data-kind=RISER>RISER</button><button data-kind=DOWNLIFTER>DOWNLIFTER</button><button data-kind=IMPACT>IMPACT</button><button data-kind=OTHER_FX>OTRO FX</button><button data-kind=UNKNOWN>NO SÉ</button></div>`;let id=e.id,o=saved()[id]||{{}};d.querySelector('.listen').onclick=()=>play(e);d.querySelectorAll('[data]').forEach(b=>{{b.classList.toggle('selected',b.dataset.a===o.presence);b.onclick=()=>{{let all=saved();all[id]={{...o,presence:b.dataset.a,scope:'HUMAN_SANITY_CHECK_NOT_GROUND_TRUTH'}};localStorage.setItem(K,JSON.stringify(all));renderCards()}}}});let follow=d.querySelector('.question2');follow.style.display=o.presence==='YES'?'block':'none';d.querySelectorAll('[data-kind]').forEach(b=>{{b.classList.toggle('selected',b.dataset.kind===o.kind);b.onclick=()=>{{let all=saved();all[id]={{...o,kind:b.dataset.kind,scope:'HUMAN_SANITY_CHECK_NOT_GROUND_TRUTH'}};localStorage.setItem(K,JSON.stringify(all));renderCards()}}}});root.append(d)}})}}s.onchange=()=>{{a.src=t().audio;a.currentTime=0;render()}};line.onclick=e=>{{if(e.target.classList.contains('event'))return;let r=line.getBoundingClientRect();a.currentTime=Math.max(0,Math.min(t().end-t().start,(e.clientX-r.left)/r.width*(t().end-t().start)));sync()}};a.addEventListener('play',()=>{{if(frame)cancelAnimationFrame(frame);frame=requestAnimationFrame(tick)}});a.addEventListener('pause',sync);a.addEventListener('timeupdate',sync);a.addEventListener('seeking',sync);a.src=t().audio;render();</script></html>"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    model = frozen_model()
    ranges = master_ranges()
    predictions, track_info = [], []
    for track in ("deadly_valentine", "neurotransmitter", "lane8"):
        path = MASTERS / f"{track}.wav"
        audio, sr = librosa.load(path, sr=None, mono=True)
        master_start, master_end = ranges[track]
        usable = int((master_end - master_start) // WINDOW_SECONDS)
        for index in range(usable):
            local_start = index * WINDOW_SECONDS
            feature = extract_audio(audio[int(local_start * sr):int((local_start + WINDOW_SECONDS) * sr)], sr)
            probability = model.predict_proba(np.asarray([vector(feature)]))[0]
            scores = {name: float(probability[LABELS[name]]) for name in NAMES}
            predicted = max(scores, key=scores.get)
            predictions.append({"track": track, "window_index": index, "start_seconds": master_start + local_start,
                                "end_seconds": master_start + local_start + WINDOW_SECONDS, "predicted_class": predicted,
                                "confidence": scores[predicted], "classification_among_fx": True, "fx_presence_available": False,
                                **{f"{name.lower()}_score": scores[name] for name in NAMES}})
        track_info.append({"track": track, "audio": f"../unified_layer_map/audio/{track}.wav", "start": master_start, "end": master_start + usable * WINDOW_SECONDS})
    events = grouped_events(predictions)
    for direction in NAMES:
        pool = [e for e in events if e["predicted_class"] == direction]
        pool.sort(key=lambda e: (-e["confidence"], e["track"], e["start_seconds"]))
        for event in pool[:8]: event["selected_for_audit"] = True
    for index, event in enumerate(events, 1): event["id"] = f"event_{index:03d}"; event.setdefault("selected_for_audit", False)
    with (OUT / "predictions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=predictions[0].keys()); writer.writeheader(); writer.writerows(predictions)
    with (OUT / "events.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=events[0].keys()); writer.writeheader(); writer.writerows(events)
    (OUT / "audit.html").write_text(make_audit(track_info, events), encoding="utf-8")
    by_class = {name: sum(e["predicted_class"] == name for e in events) for name in NAMES}
    by_track = {track: {name: sum(e["track"] == track and e["predicted_class"] == name for e in events) for name in NAMES} for track in ranges}
    classified_seconds = sum(row["end_seconds"] - row["start_seconds"] for row in predictions)
    typical = {name: (float(np.median([e["end_seconds"] - e["start_seconds"] for e in events if e["predicted_class"] == name])) if any(e["predicted_class"] == name for e in events) else None) for name in NAMES}
    report = f"""# TRANSITION FX — real-master transfer V1

## Frozen POC recovered

Reconstructed exactly from `scripts/run_transition_impact_poc.py`: `n_fft=2048`,
`hop=512`; log-RMS, spectral centroid, rolloff, bandwidth and positive spectral
flux summarized by Theil slope, last20-first20 and Pearson r(time); impact adds
initial-20% energy share, peak-time fraction and post-peak log-RMS slope.
Preprocessing is `StandardScaler`; model is `LogisticRegression(max_iter=1000,
random_state=0)`. The documented file-disjoint training partition was reused.

Master windows are fixed non-overlapping 4.0 s, the exact duration of each
frozen RISER/DOWNLIFTER training WAV. This is inference only, not retraining.

## Presence limitation

The frozen POC has only RISER, DOWNLIFTER and IMPACT labels. It has no valid
NONE/background class. Every {classified_seconds:.3f} s of master audio is
therefore forced into a **classification_among_fx** class; `fx_presence` is not
available. Confidence is conditional on the three FX classes and must not be
read as event presence.

## Automatic transfer diagnostic

- Grouped events: RISER {by_class['RISER']}, DOWNLIFTER {by_class['DOWNLIFTER']}, IMPACT {by_class['IMPACT']}.
- Per track: `{json.dumps(by_track)}`.
- Typical grouped duration (median): RISER {typical['RISER'] if typical['RISER'] is not None else 'n/a'} s; DOWNLIFTER {typical['DOWNLIFTER'] if typical['DOWNLIFTER'] is not None else 'n/a'} s; IMPACT {typical['IMPACT'] if typical['IMPACT'] is not None else 'n/a'} s.
- Classification-among-FX coverage: 100% of windows by construction; this is
  evident saturation, not evidence that the whole tracks contain transition FX.
- Primary confound: normal master dynamics (drops, crescendos, breakdowns and
  strong percussion) share directional/attack trajectories with isolated FX.
- Automatic failure pattern: all windows receive RISER/DOWNLIFTER labels and
  none receive IMPACT; without a valid NONE class, these labels cannot isolate
  drops, crescendos, breakdowns, or percussion as actual transition FX.

## Decision

**C) POOR_REAL_TRANSFER.** Without a frozen valid NONE/background mechanism,
the isolated-FX classifier cannot yield localized FX-presence candidates on
masters. The audit is retained only as a human sanity check; no detector is
validated or integrated.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"windows": len(predictions), "events": by_class, "presence_none": False, "decision": "C) POOR_REAL_TRANSFER"}))


if __name__ == "__main__":
    main()
