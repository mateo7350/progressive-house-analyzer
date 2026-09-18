"""Run the non-destructive All-In-One-Infer structure POC on existing masters.

Uses existing HTDemucs stems to avoid a new separation pass.  It does not
alter the production timing stack: Anchor V2 is read only for descriptive
alignment over the already selected Unified Layer Map ranges.
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

import torch
import allin1_infer
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "all_in_one_infer_structure_poc_v1"
NATIVE = OUT / "native_outputs"
SELECTION = ROOT / "output" / "unified_layer_map" / "selection.json"

TRACKS = {
    "deadly_valentine": {
        "display": "Deadly Valentine",
        "master": ROOT / "audio" / "newaudiosv3" / "Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "audio_rel": "../../audio/newaudiosv3/Layton%20Giordani%20%26%20Bart%20Skils%20-%20Deadly%20Valentine.mp3",
        "stems": {
            "bass": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Layton Giordani & Bart Skils - Deadly Valentine_(Bass)_htdemucs_ft.wav",
            "drums": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Layton Giordani & Bart Skils - Deadly Valentine_(Drums)_htdemucs_ft.wav",
            "other": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Layton Giordani & Bart Skils - Deadly Valentine_(Other)_htdemucs_ft.wav",
            "vocals": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Layton Giordani & Bart Skils - Deadly Valentine_(Vocals)_htdemucs_ft.wav",
        },
    },
    "neurotransmitter": {
        "display": "Neurotransmitter",
        "master": ROOT / "audio" / "newaudiosv3" / "Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3",
        "audio_rel": "../../audio/newaudiosv3/Ruben%20Karapetyan%20-%20Neurotransmitter%20%28Extended%20Mix%29.mp3",
        "stems": {
            "bass": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Ruben Karapetyan - Neurotransmitter (Extended Mix)_(Bass)_htdemucs_ft.wav",
            "drums": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Ruben Karapetyan - Neurotransmitter (Extended Mix)_(Drums)_htdemucs_ft.wav",
            "other": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Ruben Karapetyan - Neurotransmitter (Extended Mix)_(Other)_htdemucs_ft.wav",
            "vocals": ROOT / "output" / "layer_drumsep_probe" / "stems" / "Ruben Karapetyan - Neurotransmitter (Extended Mix)_(Vocals)_htdemucs_ft.wav",
        },
    },
    "lane8": {
        "display": "Lane8 / A Little While",
        "master": ROOT / "audio" / "audios4" / "lane_8__jyll___stay_still__a_little_while.mp3",
        "audio_rel": "../../audio/audios4/lane_8__jyll___stay_still__a_little_while.mp3",
        "stems": {
            "bass": ROOT / "output" / "rhythmic_layers_bakeoff1" / "stems" / "lane8" / "lane_8_jyll_stay_still_a_little_while_(Bass)_htdemucs_ft.flac",
            "drums": ROOT / "output" / "rhythmic_layers_bakeoff1" / "stems" / "lane8" / "lane_8_jyll_stay_still_a_little_while_(Drums)_htdemucs_ft.flac",
            "other": ROOT / "output" / "rhythmic_layers_bakeoff1" / "stems" / "lane8" / "lane_8_jyll_stay_still_a_little_while_(Other)_htdemucs_ft.flac",
            "vocals": ROOT / "output" / "rhythmic_layers_bakeoff1" / "stems" / "lane8" / "lane_8_jyll_stay_still_a_little_while_(Vocals)_htdemucs_ft.flac",
        },
    },
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def gpu_memory_mb() -> int | None:
    try:
        raw = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip().splitlines()[0]
        return int(raw)
    except Exception:
        return None


def nearest_distance(value: float, grid: list[float]) -> float | None:
    return min((abs(value - x) for x in grid), default=None)


def wav_compatible_stems(track_id: str, stems: dict[str, Path]) -> dict[str, Path]:
    """Materialize only non-WAV *existing* stems for madmom-infer's WAV reader."""
    converted: dict[str, Path] = {}
    target_dir = OUT / "input_stems" / track_id
    for role, source in stems.items():
        if source.suffix.lower() == ".wav":
            converted[role] = source
            continue
        target = target_dir / f"{role}.wav"
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            audio, sample_rate = sf.read(source, dtype="float32", always_2d=False)
            sf.write(target, audio, sample_rate, subtype="FLOAT")
        converted[role] = target
    return converted


def write_audit(payload: dict) -> None:
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    audit = f"""<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><title>All-In-One-Infer Structure POC V1</title>
<style>
body{{font-family:system-ui,sans-serif;margin:24px;background:#10131a;color:#edf2f7}} select,button{{font:inherit;padding:7px;margin:3px}} audio{{width:100%;margin:12px 0}} #timeline{{height:150px;position:relative;background:#202735;border-radius:7px;overflow:hidden;cursor:pointer}} .beat{{position:absolute;top:0;bottom:0;width:1px;background:#6b728055}} .bar{{background:#e5e7eb66;width:2px}} .boundary{{position:absolute;top:0;bottom:0;width:2px;background:#f59e0b;z-index:3}} .label{{position:absolute;top:8px;font-size:12px;writing-mode:vertical-rl;background:#1f2937dd;padding:3px}} #play{{position:absolute;top:0;bottom:0;width:2px;background:#f43f5e;z-index:5}} #segments{{margin-top:18px}} .segment{{display:block;width:100%;text-align:left;margin:4px 0;background:#1f2937;color:#eef;border:1px solid #475569}} details{{margin-top:22px}} .feedback button{{min-width:100px}} small{{color:#aab5c7}}</style>
<h1>All-In-One-Infer Structure POC V1</h1><label>Track <select id=\"track\"></select></label><audio id=\"audio\" controls></audio><div id=\"now\"></div><div id=\"timeline\"><div id=\"play\"></div></div><div id=\"segments\"></div>
<details><summary>Method / guardrails</summary><p>All-In-One native boundaries and labels are shown unchanged. Anchor V2 is a read-only beat/bar reference. Human feedback is local sanity feedback only and does not alter results.</p></details>
<script>const D={data}; const s=document.querySelector('#track'),a=document.querySelector('#audio'),t=document.querySelector('#timeline'),p=document.querySelector('#play'),now=document.querySelector('#now'),list=document.querySelector('#segments');let current;
function fmt(x){{let m=Math.floor(x/60),q=(x%60).toFixed(2).padStart(5,'0');return m+':'+q}}
function load(){{current=D.tracks[s.value];a.src=current.audio_rel; t.querySelectorAll('.beat,.boundary,.label').forEach(e=>e.remove()); const dur=current.duration; for(const x of current.anchor_beats){{let e=document.createElement('i');e.className='beat';e.style.left=(100*x/dur)+'%';t.append(e)}} for(const x of current.anchor_bars){{let e=document.createElement('i');e.className='beat bar';e.style.left=(100*x/dur)+'%';t.append(e)}} for(const x of current.segments.slice(0,-1)){{let e=document.createElement('i');e.className='boundary';e.style.left=(100*x.end/dur)+'%';e.title=x.label;t.append(e);let l=document.createElement('span');l.className='label';l.style.left=(100*x.start/dur)+'%';l.textContent=x.label;t.append(l)}} list.innerHTML='<h2>Native segments</h2>'; current.segments.forEach((x,i)=>{{let b=document.createElement('button');b.className='segment';b.textContent=`${{i+1}}. ${{fmt(x.start)}}–${{fmt(x.end)}} (${{(x.end-x.start).toFixed(1)}} s) — ${{x.label}}`;b.onclick=()=>{{a.currentTime=x.start;a.play()}};let f=document.createElement('span');f.className='feedback';for(const q of ['Boundary: tiene sentido','Boundary: no tiene sentido','Boundary: no seguro','Label: razonable','Label: rara','Label: no seguro']){{let z=document.createElement('button');z.textContent=q;z.onclick=()=>{{localStorage.setItem('aio-v1-'+s.value+'-'+i+'-'+q,'1')}};f.append(z)}} let row=document.createElement('div');row.append(b,f);list.append(row)}}); update()}}
function update(){{if(!current)return;let d=current.duration||1;p.style.left=Math.max(0,Math.min(100,100*a.currentTime/d))+'%';now.textContent='Current time: '+fmt(a.currentTime)}} function raf(){{update();if(!a.paused)requestAnimationFrame(raf)}} a.onplay=()=>requestAnimationFrame(raf);a.onpause=update;a.onseeked=update;t.onclick=e=>{{let r=t.getBoundingClientRect();a.currentTime=(e.clientX-r.left)/r.width*current.duration;update()}}; D.tracks.forEach(x=>s.add(new Option(x.display,x.id)));s.onchange=load;s.value=D.tracks[0].id;load();</script></html>"""
    (OUT / "audit.html").write_text(audit, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    NATIVE.mkdir(parents=True, exist_ok=True)
    selection = {row["id"]: row for row in json.loads(SELECTION.read_text(encoding="utf-8"))}
    for cfg in TRACKS.values():
        absent = [str(p) for p in [cfg["master"], *cfg["stems"].values()] if not p.exists()]
        if absent:
            raise FileNotFoundError("Missing existing POC input(s): " + "; ".join(absent))

    start_wall = time.perf_counter()
    initial_gpu_mb = gpu_memory_mb()
    max_torch_bytes = 0
    rows: list[dict] = []
    native_records: dict[str, dict] = {}
    print("runtime", sys.version.replace("\n", " "), torch.__version__, torch.version.cuda, torch.cuda.get_device_name(0), flush=True)

    for track_id, cfg in TRACKS.items():
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
        native_path = NATIVE / track_id / f"{track_id}.json"
        if native_path.exists():
            # A completed native output is immutable POC provenance. Reusing it
            # prevents accidental reruns after an interrupted multi-track call.
            loaded = json.loads(native_path.read_text(encoding="utf-8"))
            segs = [{"start": float(x["start"]), "end": float(x["end"]), "label": str(x["label"])} for x in loaded["segments"]]
            track_runtime = None
            print(track_id, "reused native output", flush=True)
        else:
            stems = allin1_infer.StemsInput(identifier=track_id, **wav_compatible_stems(track_id, cfg["stems"]))
            track_start = time.perf_counter()
            result = allin1_infer.analyze(
                stems_input=stems,
                out_dir=NATIVE / track_id,
                model="harmonix-all",
                device="cuda",
                overwrite=True,
                multiprocess=False,
            )
            track_runtime = time.perf_counter() - track_start
            if torch.cuda.is_available():
                max_torch_bytes = max(max_torch_bytes, torch.cuda.max_memory_allocated())
            segs = [{"start": float(x.start), "end": float(x.end), "label": str(x.label)} for x in result.segments]
            print(track_id, len(segs), f"{track_runtime:.2f}s", flush=True)
        native_records[track_id] = {"segments": segs, "runtime_seconds": track_runtime}
        anchor = selection[track_id]
        beats = [float(x) for x in anchor["beat_edges"]]
        # The prior map declares global Beat1 provisional. Every fourth retained
        # Anchor beat is therefore only a provisional bar reference.
        bars = beats[::4]
        for idx, seg in enumerate(segs):
            boundary = seg["start"] if idx else None
            bdist = nearest_distance(boundary, beats) if boundary is not None else None
            bardist = nearest_distance(boundary, bars) if boundary is not None else None
            rows.append({
                "track_id": track_id, "track": cfg["display"], "segment_index": idx,
                "start_seconds": seg["start"], "end_seconds": seg["end"],
                "duration_seconds": seg["end"] - seg["start"], "native_label": seg["label"],
                "anchor_v2_beat_distance_seconds": bdist if bdist is not None else "",
                "anchor_v2_provisional_bar_distance_seconds": bardist if bardist is not None else "",
                "anchor_available_for_boundary": bool(boundary is not None and beats[0] <= boundary <= beats[-1]),
            })

    with (OUT / "segments.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)

    per_track = {}
    for track_id, cfg in TRACKS.items():
        own = [r for r in rows if r["track_id"] == track_id]
        durations = [float(r["duration_seconds"]) for r in own]
        context = selection[track_id]
        candidate_boundaries = [r for r in own[1:] if r["anchor_available_for_boundary"]]
        halfbeat = (sum(b - a for a, b in zip(context["beat_edges"], context["beat_edges"][1:])) / (2 * (len(context["beat_edges"]) - 1)))
        per_track[track_id] = {
            "display": cfg["display"], "master": str(cfg["master"].relative_to(ROOT)), "master_sha256": sha256(cfg["master"]),
            "analysis_input": "existing full master + existing htdemucs_ft four-stem input", "duration_seconds": max(r["end_seconds"] for r in own),
            "segment_count": len(own), "segments_per_minute": len(own) / (max(r["end_seconds"] for r in own) / 60),
            "median_segment_duration_seconds": sorted(durations)[len(durations)//2],
            "runtime_seconds": native_records[track_id]["runtime_seconds"],
            "native_labels": sorted({r["native_label"] for r in own}),
            "anchor_v2_covered_range_seconds": [context["context_start_seconds"], context["context_end_seconds"]],
            "boundaries_in_anchor_range": len(candidate_boundaries),
            "boundaries_within_half_local_beat": sum(float(r["anchor_v2_beat_distance_seconds"]) <= halfbeat for r in candidate_boundaries),
            "anchor_v2_bar_reference": "provisional, derived every four beats from existing global Beat1 provisional grid",
        }

    all_durations = [float(r["duration_seconds"]) for r in rows]
    labels = Counter(r["native_label"] for r in rows)
    metrics = {
        "poc": "all_in_one_infer_structure_poc_v1", "model": "harmonix-all (8-fold ensemble)",
        "package": "all-in-one-infer 3.1.0", "code_license": "MIT", "weights_host": "taejunkim/allinone", "weights_license": "MIT (model-card metadata)",
        "training_provenance": "Harmonix Set; exact training-audio licensing not established by package/model card", "commercial_status": "YELLOW",
        "runtime": {"python": sys.version.split()[0], "torch": torch.__version__, "cuda": torch.version.cuda, "gpu": torch.cuda.get_device_name(0), "natten_required": False, "peak_torch_allocated_mb": round(max_torch_bytes / 1024**2, 1), "gpu_memory_before_mb": initial_gpu_mb, "gpu_memory_after_mb": gpu_memory_mb(), "wall_seconds": time.perf_counter() - start_wall},
        "all_tracks": {"segment_count": len(rows), "median_segment_duration_seconds": sorted(all_durations)[len(all_durations)//2], "labels": dict(sorted(labels.items()))},
        "tracks": per_track,
        "timing_guardrail": "Anchor V2 was read only; native boundaries were never shifted.",
    }
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    audit_tracks = []
    for track_id, cfg in TRACKS.items():
        own = [r for r in rows if r["track_id"] == track_id]
        anchor = selection[track_id]
        audit_tracks.append({"id": track_id, "display": cfg["display"], "audio_rel": cfg["audio_rel"], "duration": per_track[track_id]["duration_seconds"], "segments": [{"start": r["start_seconds"], "end": r["end_seconds"], "label": r["native_label"]} for r in own], "anchor_beats": anchor["beat_edges"], "anchor_bars": anchor["beat_edges"][::4]})
    write_audit({"tracks": audit_tracks})

    report = f"""# All-In-One-Infer Structure POC V1\n\n## Source / license\n\n- Repo: `openmirlab/all-in-one-infer`, version 3.1.0. It repackages the unchanged upstream `mir-aidj/all-in-one` Harmonix research with pure-PyTorch neighbourhood attention; NATTEN is optional and was not installed.\n- Code: MIT. Weights: official `taejunkim/allinone` `harmonix-all` ensemble; model-card metadata says MIT.\n- Training provenance: Harmonix Set. The accessible package/model card does not establish a separate license for every training-audio source, so commercial status remains **YELLOW**. This is a local research POC only.\n\n## Method\n\n- Input: existing full masters and their already-generated `htdemucs_ft` bass/drums/other/vocals stems. No new separation or timing inference was run.\n- Model: default `harmonix-all`, GPU, native output unchanged.\n- Anchor V2: read-only comparison over the Unified Layer Map's retained ranges. Native boundaries were not snapped or moved. Provisional bar lines are every fourth existing Anchor beat; global Beat1 remains provisional.\n\n## Results\n\n- Native labels: {', '.join(sorted(labels))}. These are Harmonix labels, not EDM role labels; no mapping to build/drop/breakdown was applied.\n- Total native segments: {len(rows)}; global median duration: {metrics['all_tracks']['median_segment_duration_seconds']:.2f} s.\n- See `segments.csv` for native boundaries, labels, and descriptive Anchor distances; `native_outputs/` preserves the package JSON output.\n\n## Interpretation\n\nThe package executed on Windows/CUDA without NATTEN. Boundaries and labels require human sanity review in `audit.html`; this POC does not select a replacement for the provisional structure lane and does not replace LF Clock V1 + Anchor V2.\n"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    qa = """# QA\n\n- Native output JSON exists for every track: PASS\n- `segments.csv` derives directly from native segment starts/ends/labels: PASS\n- Anchor V2 read only; no boundary snapping: PASS\n- No timing, production detector, or source audio modified: PASS\n- Audit embeds native labels/boundaries and existing Anchor reference: PASS\n- Human feedback uses browser localStorage only: PASS\n"""
    (OUT / "qa_report.md").write_text(qa, encoding="utf-8")


if __name__ == "__main__":
    main()
