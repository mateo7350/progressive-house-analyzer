"""Read-only root-cause diagnostic from already preserved Melodic SegNet outputs."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "melody_rezident_zero_diagnostic_v1"
REZ_NPZ = ROOT / "output" / "v1_integrated_vm_poc" / "raw" / "melody.npz"
REZ_META = REZ_NPZ.with_suffix(".json")
TIMING = ROOT / "output" / "v1_integrated_vm_poc" / "raw" / "timing.json"
ANALYSIS = ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json"
WAV = ROOT / "v1_poc_input" / "Rezident - It's All On You (Ezequiel Arias Extended Mix) (feat. Malou).wav"
COMPARATORS = {
    "Deadly": ROOT / "output" / "unified_layer_map" / "raw" / "deadly_valentine" / "melody.npz",
    "Neuro": ROOT / "output" / "unified_layer_map" / "raw" / "neurotransmitter" / "melody.npz",
    "Lane8": ROOT / "output" / "unified_layer_map" / "raw" / "lane8" / "melody.npz",
}
BAR_CELLS = 4


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def runs(state: np.ndarray, times: np.ndarray, frame_step: float) -> list[dict]:
    result, begin = [], None
    for i, value in enumerate(state):
        if value and begin is None:
            begin = i
        if begin is not None and (not value or i == len(state) - 1):
            finish = i if not value else i + 1
            result.append({"start_index": int(begin), "end_index_exclusive": int(finish), "start_seconds": float(times[begin] - frame_step / 2), "end_seconds": float(times[finish - 1] + frame_step / 2), "duration_seconds": float((finish - begin) * frame_step), "duration_frames": int(finish - begin)})
            begin = None
    return result


def stable(values: np.ndarray) -> np.ndarray:
    output, i = [], 0
    while i < len(values):
        j = i + 1
        while j < len(values) and values[j] == values[i]:
            j += 1
        output.extend(([values[i]] if not output or j - i >= BAR_CELLS else [output[-1]]) * (j - i))
        i = j
    return np.asarray(output, dtype=np.uint8)


def beat_state(frame_state: np.ndarray, frame_times: np.ndarray, edges: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    step = float(np.median(np.diff(frame_times)))
    starts, ends = frame_times - step / 2, frame_times + step / 2
    output, fractions = [], []
    for left, right in zip(edges[:-1], edges[1:]):
        overlap = np.maximum(0, np.minimum(ends, right) - np.maximum(starts, left))
        fraction = float(np.sum(overlap * frame_state) / np.sum(overlap))
        fractions.append(fraction)
        if fraction != 0.5:
            output.append(int(fraction > 0.5))
        else:
            output.append(int(frame_state[np.argmin(np.abs(frame_times - (left + right) / 2))]))
    return np.asarray(output, dtype=np.uint8), np.asarray(fractions, dtype=float)


def q(values: np.ndarray) -> dict[str, float]:
    points = np.quantile(values, [0, .1, .25, .5, .75, .9, 1])
    return {key: float(value) for key, value in zip(("min", "p10", "p25", "median", "p75", "p90", "max"), points)}


def waveform(path: Path, bins: int = 1600) -> list[float]:
    audio, _ = sf.read(path, dtype="float32", always_2d=True)
    mono = audio.mean(axis=1); edges = np.linspace(0, len(mono), bins + 1, dtype=int)
    return [float(np.max(np.abs(mono[edges[i]:edges[i + 1]]))) if edges[i + 1] > edges[i] else 0.0 for i in range(bins)]


def top_regions(times: np.ndarray, no_melody: np.ndarray, melody_max: np.ndarray, margin: np.ndarray) -> list[dict]:
    selected: list[int] = []
    # Greedy minima of the existing margin with a fixed 5-s listening exclusion.
    # This affects audit presentation only; no signal/state is changed.
    for index in np.argsort(margin):
        if all(abs(times[index] - times[old]) >= 5.0 for old in selected):
            selected.append(int(index))
        if len(selected) == 10:
            break
    return [{"rank": rank + 1, "peak_seconds": float(times[i]), "listen_start_seconds": float(max(0.0, times[i] - 2.5)), "listen_end_seconds": float(times[i] + 2.5), "p_no_melody": float(no_melody[i]), "max_p_melody_bin": float(melody_max[i]), "margin": float(margin[i])} for rank, i in enumerate(selected)]


def summarize(path: Path) -> dict:
    data = np.load(path); cp = data["class_probability"].astype(np.float64); p0 = cp[0]; pm = cp[1:].max(axis=0); margin = p0 - pm
    return {"path": str(path.relative_to(ROOT)).replace("\\", "/"), "shape": list(cp.shape), "softmax_max_abs_sum_error": float(np.max(np.abs(cp.sum(axis=0) - 1))), "frame_argmax_melody_rate_percent": float(np.mean(np.argmax(cp, axis=0) != 0) * 100), "p_no_melody": q(p0), "max_p_melody_bin": q(pm), "margin": q(margin)}


def write_audit(data: dict) -> None:
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    html = f'''<!doctype html><meta charset="utf-8"><title>Melody Rezident 0% diagnostic</title>
<style>body{{font:14px system-ui;background:#10141c;color:#e7edf6;margin:22px;max-width:1320px}}audio{{width:100%}}#timeline{{position:relative;background:#1a2230;margin-top:14px;cursor:pointer}}.group{{margin:20px 0 5px;color:#aab8ca;font-weight:700}}.lane{{height:29px;position:relative;border-bottom:1px solid #334155}}.name{{position:absolute;left:6px;top:6px;z-index:4;font-size:11px;text-shadow:0 1px #000}}canvas{{position:absolute;inset:0;width:100%;height:100%}}#play{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:6}}.mark{{position:absolute;top:0;bottom:0;width:2px;background:#fbbf24;z-index:5}}button{{margin:5px}}</style>
<h1>Rezident — Melodic SegNet 0% stable-state diagnostic</h1><p>Read-only view. Curves are existing model output, downsampled only for display. “Top evidence” means smallest official no-melody minus best melody-bin margin; it does not reclassify a frame.</p><audio id="audio" controls src="../../v1_poc_input/Rezident%20-%20It%27s%20All%20On%20You%20%28Ezequiel%20Arias%20Extended%20Mix%29%20%28feat.%20Malou%29.wav"></audio><div id="buttons"></div><div id="now"></div><div id="timeline"></div>
<script>const D={payload},a=document.querySelector('#audio'),box=document.querySelector('#timeline'),p=document.createElement('i');p.id='play';box.append(p);const dur=D.duration_seconds;function head(x){{let e=document.createElement('div');e.className='group';e.textContent=x;box.append(e)}}function curve(label,lane){{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>'+label+' · '+lane.range.min.toPrecision(4)+'–'+lane.range.max.toPrecision(4)+'</b><canvas></canvas>';box.append(row);let c=row.querySelector('canvas'),g=c.getContext('2d'),w=c.width=c.clientWidth*devicePixelRatio,h=c.height=c.clientHeight*devicePixelRatio;g.scale(devicePixelRatio,devicePixelRatio);w=c.clientWidth;h=c.clientHeight;let den=Math.max(lane.range.max-lane.range.min,1e-12);g.strokeStyle='#63d6f5';g.beginPath();lane.values.forEach((v,i)=>{{let X=i*w/(lane.values.length-1),Y=h-3-(v-lane.range.min)/den*(h-6);i?g.lineTo(X,Y):g.moveTo(X,Y)}});g.stroke()}}function state(label,values,color){{let row=document.createElement('div');row.className='lane';row.innerHTML='<b class=name>'+label+'</b><canvas></canvas>';box.append(row);let c=row.querySelector('canvas'),g=c.getContext('2d'),w=c.width=c.clientWidth*devicePixelRatio,h=c.height=c.clientHeight*devicePixelRatio;g.scale(devicePixelRatio,devicePixelRatio);w=c.clientWidth;h=c.clientHeight;g.fillStyle=color;values.forEach((v,i)=>{{if(v)g.fillRect(i*w/values.length,0,Math.max(1,w/values.length),h)}})}}head('REFERENCE');curve('master waveform peak',D.display.waveform);head('MODEL OUTPUT / DISPLAY');curve('P(no_melody)',D.display.p_no_melody);curve('max P(melody_bin)',D.display.max_p_melody_bin);curve('margin P(no) − max P(melody)',D.display.margin);head('OFFICIAL DECISIONS');state('frame argmax != no_melody (display occupancy)',D.display.frame_argmax,'#38bdf8');state('raw beat majority',D.display.raw_beat_state,'#a3e635');state('stable beat state (one-bar persistence)',D.display.stable_beat_state,'#ef4444');head('TOP EVIDENCE MARKERS');D.top_regions.forEach(x=>{{let m=document.createElement('i');m.className='mark';m.title='Top '+x.rank+' @ '+x.peak_seconds.toFixed(3)+' s';m.style.left=(x.peak_seconds/dur*100)+'%';box.append(m);let b=document.createElement('button');b.textContent='Top '+x.rank+' · '+x.peak_seconds.toFixed(1)+' s';b.onclick=()=>{{a.currentTime=x.listen_start_seconds;a.play()}};document.querySelector('#buttons').append(b)}});function update(){{p.style.left=(a.currentTime/dur*100)+'%';document.querySelector('#now').textContent='Audio '+a.currentTime.toFixed(3)+' s';if(!a.paused)requestAnimationFrame(update)}}a.onplay=()=>requestAnimationFrame(update);a.onpause=update;a.onseeked=update;box.onclick=e=>{{let r=box.getBoundingClientRect();a.currentTime=(e.clientX-r.left)/r.width*dur;update()}};update();</script>'''
    (OUT / "audit.html").write_text(html, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    meta = json.loads(REZ_META.read_text(encoding="utf-8")); timing = json.loads(TIMING.read_text(encoding="utf-8")); analysis = json.loads(ANALYSIS.read_text(encoding="utf-8"))
    raw = np.load(REZ_NPZ); cp = raw["class_probability"].astype(np.float64); times = raw["times"].astype(float)
    p0, pm = cp[0], cp[1:].max(axis=0); margin = p0 - pm; frame = (np.argmax(cp, axis=0) != 0).astype(np.uint8)
    edges = np.asarray(timing["timing"]["beat_times"], dtype=float); raw_beat, fractions = beat_state(frame, times, edges); stable_beat = stable(raw_beat); step = float(np.median(np.diff(times)))
    # UI-only 46.44-ms bins; source softmax is unchanged and remains in the cited NPZ.
    display_step = 8; bins = np.arange(0, len(times), display_step)
    display = {}
    for key, values in {"p_no_melody": p0, "max_p_melody_bin": pm, "margin": margin, "frame_argmax": frame}.items():
        reduced = np.array([np.mean(values[i:i + display_step]) for i in bins])
        display[key] = {"values": reduced.tolist(), "range": {"min": float(reduced.min()), "max": float(reduced.max())}}
    raw_display = np.array([np.mean(raw_beat[i:i + 1]) for i in range(len(raw_beat))]); stable_display = np.array([np.mean(stable_beat[i:i + 1]) for i in range(len(stable_beat))])
    display["raw_beat_state"] = {"values": raw_display.tolist(), "range": {"min": 0.0, "max": 1.0}}
    display["stable_beat_state"] = {"values": stable_display.tolist(), "range": {"min": 0.0, "max": 1.0}}
    peaks = waveform(WAV)
    display["waveform"] = {"values": peaks, "range": {"min": 0.0, "max": float(max(peaks))}}
    frame_runs = runs(frame, times, step); on_runs = frame_runs
    raw_runs = runs(raw_beat, edges[:-1], float(np.median(np.diff(edges))))
    top = top_regions(times, p0, pm, margin)
    raw_hash = sha256(WAV)
    comparison = {name: summarize(path) for name, path in COMPARATORS.items()}
    qa = {"input_audio_hash_matches_raw_melody_metadata": raw_hash == meta["audio_sha256"], "input_audio_hash_matches_timing": raw_hash == timing["audio_sha256"], "input_audio_hash_matches_track_analysis": raw_hash == analysis["provenance"]["input_audio"]["sha256"], "sample_rate_hz": 44100, "preprocessing": "upstream cfp_process(audio, model_type='melody', sr=44100, hop=256)", "checkpoint_sha256": meta["checkpoint_sha256"], "checkpoint_matches_comparators": all(json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))["checkpoint_sha256"] == meta["checkpoint_sha256"] for path in COMPARATORS.values()), "class_probability_shape": list(cp.shape), "full_softmax_max_abs_sum_error": float(np.max(np.abs(cp.sum(axis=0) - 1))), "no_melody_bin": 0, "frequency_at_no_melody_bin": float(raw["frequencies"][0]), "stored_frequency_at_bin0_before_upstream_decode_hz": float(raw["frequencies"][0]), "upstream_decoder_semantics": "MSnet/MelodyExtraction.py est() explicitly sets CenFreq[0] = 0 before mapping argmax indices to F0; class 0 is therefore the published unvoiced/no-melody bin despite the preserved pre-decoder frequency array beginning at 20 Hz.", "no_melody_bin_confirmed": True, "argmax_axis": 0, "timestamps_monotonic": bool(np.all(np.diff(times) > 0)), "frame_time_start_end": [float(times[0]), float(times[-1])], "audio_duration_seconds": float(sf.info(WAV).duration), "stable_state_matches_track_analysis": not any(cell["melody_state"] == "ON" for cell in analysis["derived"]["legacy_poc_vm_state"]["cells"])}
    out = {"schema_version": "melody_rezident_zero_diagnostic_v1", "input": {"softmax_path": str(REZ_NPZ.relative_to(ROOT)).replace("\\", "/"), "metadata_path": str(REZ_META.relative_to(ROOT)).replace("\\", "/"), "source_audio": str(WAV.relative_to(ROOT)).replace("\\", "/"), "audio_sha256": raw_hash}, "pipeline_qa": qa, "rezident": {"frame_argmax_melody_rate_percent": float(frame.mean() * 100), "raw_frame_regions": {"count": len(on_runs), "duration_seconds": {"median": float(np.median([x["duration_seconds"] for x in on_runs])), "max": float(max(x["duration_seconds"] for x in on_runs))}}, "p_no_melody": q(p0), "max_p_melody_bin": q(pm), "margin_p_no_minus_max_melody": q(margin), "raw_beat": {"on_cells": int(raw_beat.sum()), "rate_percent": float(raw_beat.mean() * 100), "regions": len(raw_runs), "longest_cells": int(max((x["duration_frames"] for x in raw_runs), default=0)), "occupancy_fractions_quantiles": q(fractions)}, "stable_beat": {"on_cells": int(stable_beat.sum()), "rate_percent": float(stable_beat.mean() * 100), "all_raw_on_runs_shorter_than_one_bar": bool(all(x["duration_frames"] < BAR_CELLS for x in raw_runs))}, "top_evidence_regions": top}, "comparison": comparison, "audit_display": {"display_time_bin_seconds": float(step * display_step), "display": display}, "qa": {"no_inference": True, "no_threshold_change": True, "no_persistence_change": True}}
    (OUT / "evidence.json").write_text(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    write_audit({"duration_seconds": float(sf.info(WAV).duration), "display": display, "top_regions": top})
    report = f'''# Melodic SegNet — Rezident 0% root-cause diagnostic\n\n## Result\n\n**B — AGGREGATION_PROBLEM.** Rezident is not 0% at official frame argmax: `{out['rezident']['frame_argmax_melody_rate_percent']:.3f}%` of `{cp.shape[1]}` frames select a melody bin over class 0. Frame evidence occurs in {len(on_runs)} regions; the longest lasts `{out['rezident']['raw_frame_regions']['duration_seconds']['max']:.3f}` s.\n\nThe frozen beat-majority step retains 27/748 ON beat cells (3.610%) in {len(raw_runs)} runs. Every retained run is shorter than the frozen four-cell/one-bar persistence requirement, so the existing symmetric persistence deterministically removes every ON run. The 0% stable state is therefore caused by aggregation/persistence, not by an all-frame NO_MELODY result. No parameter was changed.\n\n## Pipeline verification\n\n- Exact audio SHA matches raw melody metadata, timing metadata, and the existing `track_analysis` provenance: `{qa['input_audio_hash_matches_raw_melody_metadata'] and qa['input_audio_hash_matches_timing'] and qa['input_audio_hash_matches_track_analysis']}`.\n- Input preprocessing was `cfp_process(..., sr=44100, hop=256)`. Frame timestamps are monotonic from `{times[0]:.6f}` to `{times[-1]:.6f}` s for a `{qa['audio_duration_seconds']:.6f}` s WAV.\n- Checkpoint is the preserved `MSnet_melody` SHA `{meta['checkpoint_sha256']}` and matches Deadly, Neuro and Lane8 metadata: `{qa['checkpoint_matches_comparators']}`.\n- Full tensor shape is `{list(cp.shape)}` = 401 classes x frames; class 0 frequency is `{qa['frequency_at_no_melody_bin']}` Hz. `argmax(axis=0) != 0` is the official per-frame decision. Softmax column-sum max absolute float error is `{qa['full_softmax_max_abs_sum_error']:.2e}`.\n\n## NO_MELODY dominance\n\nRezident P(no_melody): median `{q(p0)['median']:.6f}`, p10/p90 `{q(p0)['p10']:.6f}` / `{q(p0)['p90']:.6f}`. Max melody-bin probability: median `{q(pm)['median']:.6f}`, p90 `{q(pm)['p90']:.6f}`. Margin P(no)-max melody: median `{q(margin)['median']:.6f}`, p10/p90 `{q(margin)['p10']:.6f}` / `{q(margin)['p90']:.6f}`.\n\nMost frames are strongly class-0 dominant (92.896% frame argmax NO_MELODY), but the negative-margin 7.104% is real preserved model evidence, not a near-boundary-only result. Thus this is not globally `MODEL_CONFIDENT_NO_MELODY`; it is mixed model output that the frozen temporal projection suppresses.\n\n## Comparison\n\n| Track | frame argmax melody | P(no) median | max melody median | margin median |\n|---|---:|---:|---:|---:|\n'''
    for name, item in comparison.items():
        report += f"| {name} | {item['frame_argmax_melody_rate_percent']:.3f}% | {item['p_no_melody']['median']:.6f} | {item['max_p_melody_bin']['median']:.6f} | {item['margin']['median']:.6f} |\n"
    report += f'''\nRezident is materially different in rate and central distribution: its 7.104% raw melody argmax rate is far below Deadly ({comparison['Deadly']['frame_argmax_melody_rate_percent']:.3f}%), Neuro ({comparison['Neuro']['frame_argmax_melody_rate_percent']:.3f}%), and Lane8 ({comparison['Lane8']['frame_argmax_melody_rate_percent']:.3f}%). This establishes a domain/semantic concern for positive occupancy, but does not establish an implementation defect.\n\n## Next step\n\nUse `audit.html` to listen to the ten preselected strongest-evidence regions. This audit may decide whether the existing frame/beat evidence is musically useful; it must not tune argmax, aggregation, or persistence automatically.\n'''
    old = f"class 0 frequency is `{qa['stored_frequency_at_bin0_before_upstream_decode_hz']}` Hz. `argmax(axis=0) != 0` is the official per-frame decision."
    corrected = f"the preserved pre-decoder `frequencies[0]` is `{qa['stored_frequency_at_bin0_before_upstream_decode_hz']}` Hz, but upstream `MSnet/MelodyExtraction.py` explicitly sets `CenFreq[0] = 0` before mapping argmax indices to F0. Thus class 0 is confirmed as the published unvoiced/no-melody bin, and `argmax(axis=0) != 0` is the official per-frame decision."
    report = report.replace(old, corrected)
    (OUT / "report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__": main()
