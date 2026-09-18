"""Build comparison and static audit from frozen specialist/BS outputs only."""
from __future__ import annotations

import csv, hashlib, html, json
from pathlib import Path
from urllib.parse import quote

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"output/vocal_specialist_bakeoff1"
VOCAL=ROOT/"output/layer_vocal_exp1"
P1=ROOT/"output/frankenstein_poc1"

def load(path): return json.loads(path.read_text(encoding="utf-8"))
def dump(path,obj): path.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()
def stamp(t):
    m,s=divmod(max(0,t),60); return f"{int(m):02d}:{s:04.1f}"

def main():
    results=load(OUT/"candidate_a_results.json"); post=load(OUT/"temporal_postprocess.json"); post_by={t["track"]:t for t in post["tracks"]}; base=load(VOCAL/"manifest.json"); by={t["track"]:t for t in base["tracks"]}
    with (P1/"comparison.csv").open(encoding="utf-8",newline="") as f: bs={(r["track"],int(r["quadrature_index"])):r for r in csv.DictReader(f)}
    rows=[]; extremes={}; track_summaries=[]
    for track in results["tracks"]:
        native=track["native"]; ordered=sorted(enumerate(native),key=lambda x:x[1]["vocal_score"])
        compact=lambda pair:{"native_index":pair[0],"time_start":pair[1]["time_start"],"time_end":pair[1]["time_end"],"vocal_score":pair[1]["vocal_score"],"raw_output_reference":pair[1]["raw_output_reference"]}
        extremes[track["track"]]={"top_10":[compact(x) for x in reversed(ordered[-10:])],"bottom_10":[compact(x) for x in ordered[:10]]}
        track_summaries.append({"track":track["track"],"fraction_ge_upstream_0_5":track["diagnostics"]["fraction_ge_upstream_0_5"],"native_records":len(native)})
        for q in track["quadratures"]:
            b=bs[(track["track"],q["quadrature_index"])]
            rows.append({"track":track["track"],"quadrature_index":q["quadrature_index"],"time_start":q["time_start"],"time_end":q["time_end"],
                         "specialist_mean":q["mean"],"specialist_p90":q["p90"],"specialist_max":q["max"],
                         "specialist_fraction_ge_upstream_0_5":q["fraction_ge_upstream_0_5"],
                         "bs_vocal_rms_dbfs_p95":b["bs_vocal_rms_dbfs_p95"],"bs_vocal_to_mixture_db_p95":b["bs_vocal_to_mixture_db_p95"],
                         "bs_vocal_to_instrumental_db_p95":b["bs_vocal_to_instrumental_db_p95"]})
    with (OUT/"comparison.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    checkpoint=OUT/"checkpoints/SVAD_CNN_ML.hdf5"
    manifest={"experiment":"VOCAL_SPECIALIST_BAKEOFF1","dataset_role":"DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT","semantic_target":"VOCAL_RELEVANT_FOR_MIXING",
      "candidate_a":{"model":"keums/SingingVoiceDetection@abcd8062d24e97ebac81d6efc1653b9dd55b9409","status":"SMOKE_PASSED_BATCH_COMPLETE","checkpoint":"SVAD_CNN_ML.hdf5","checkpoint_sha256":sha(checkpoint),"native_resolution_seconds":0.05,"native_score":"pre-threshold sigmoid","diagnostic_threshold":"upstream published 0.5; reporting only, not selected or productive"},
      "candidate_b":{"model":"moses1994/singing-voice-detection@bb07b9e717bb30af3d09e62095efdf537771179a","status":"NO_INFERIBLE","reason":"official supplementary repository has no source code, pretrained weights, or declared license"},
      "temporal_postprocess":{"status":"DIAGNOSTIC_DERIVED_NOT_VOCAL_V1","parameters":post["parameters"],"source_raw_sha256":post["source_raw_sha256"],"artifact":"temporal_postprocess.json","artifact_sha256":sha(OUT/"temporal_postprocess.json")},
      "tracks":[{"track":x["track"],"path":by[x["track"]]["path"],"selection_role":by[x["track"]]["user_supplied_role"],"audio_sha256":by[x["track"]]["audio_sha256"],"duration_seconds":by[x["track"]]["duration_seconds"]} for x in results["tracks"]],
      "track_summaries":track_summaries,"bs_roformer":"existing evidence only; no rerun, no fusion, not ground truth","fresh_holdout_used":False}
    dump(OUT/"manifest.json",manifest)
    sections=[]
    for track in results["tracks"]:
        name=track["track"]; duration=by[name]["duration_seconds"]; native=track["native"]
        step=max(1,len(native)//1800); sampled=native[::step]; pts=" ".join(f"{100*x['time_start']/duration:.4f},{100*(1-x['vocal_score']):.4f}" for x in sampled)
        merged=post_by[name]["merged_vocal_regions"]
        region_buttons="".join(f'<button class="merged-region" data-track="{html.escape(name,quote=True)}" data-time="{r["start_time"]:.5f}" style="left:{100*r["start_time"]/duration:.5f}%;width:{100*r["duration"]/duration:.5f}%" title="{stamp(r["start_time"])}–{stamp(r["end_time"])} · mean {r["mean_score"]:.3f}"></button>' for r in merged)
        lists=[]
        for side,title in (("top_10","Top 10"),("bottom_10","Bottom 10")):
            items="".join(f'<li><button data-track="{html.escape(name,quote=True)}" data-time="{x["time_start"]:.5f}">▶</button> {stamp(x["time_start"])}–{stamp(x["time_end"])} · <code>{x["vocal_score"]:.5f}</code></li>' for x in extremes[name][side])
            lists.append(f"<div><h3>{title}</h3><ol>{items}</ol></div>")
        src="/"+quote(by[name]["path"],safe="/")
        sections.append(f'<section><h2>{html.escape(name)}</h2><p>High-score fraction ≥ upstream 0.5: <b>{100*track["diagnostics"]["fraction_ge_upstream_0_5"]:.2f}%</b></p><audio controls preload="metadata" data-track="{html.escape(name,quote=True)}" src="{src}"></audio><svg class="curve" data-track="{html.escape(name,quote=True)}" data-duration="{duration}" viewBox="0 0 100 100" preserveAspectRatio="none"><line x1="0" y1="50" x2="100" y2="50"/><polyline points="{pts}"/></svg><p class="band-label">Regiones mergeadas ({len(merged)})</p><div class="region-band">{region_buttons}</div><div class="cols">{"".join(lists)}</div></section>')
    page=f'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Vocal Specialist Bake-off 1</title><style>body{{margin:0;background:#11141a;color:#e8ebf1;font:14px system-ui}}main{{max-width:1100px;margin:auto;padding:24px}}section{{background:#1a1e26;border:1px solid #303642;border-radius:10px;padding:16px;margin:18px 0}}audio{{width:100%}}.curve{{width:100%;height:170px;background:#222732;margin-top:10px;cursor:crosshair}}polyline{{fill:none;stroke:#a9b4c7;stroke-width:.35}}line{{stroke:#586173;stroke-width:.2}}.band-label{{margin:10px 0 4px;color:#b9c2d1}}.region-band{{height:34px;position:relative;background:#222732;border:1px solid #343b48;border-radius:5px;overflow:hidden}}button.merged-region{{position:absolute;top:3px;height:26px;min-width:2px;background:#9b5de5;border:1px solid #caa8f5;border-radius:3px;opacity:.88;padding:0}}button.merged-region:hover{{opacity:1;background:#b879ff}}.cols{{display:grid;grid-template-columns:1fr 1fr;gap:24px}}li{{margin:5px}}button{{background:#303744;color:white;border:1px solid #596477;border-radius:4px;cursor:pointer}}code{{color:#ced6e4}}@media(max-width:700px){{.cols{{grid-template-columns:1fr}}}}</style></head><body><main><h1>Vocal Specialist Bake-off 1</h1><p>Development audit. La curva conserva el score sigmoid raw cada ~50 ms. La banda violeta deriva regiones legibles usando threshold 0.5, merge de gaps ≤2.0 s y duración mínima 1.0 s; son parámetros diagnósticos, no Vocal V1. Click en una región para escucharla.</p>{''.join(sections)}</main><script>const players=Object.fromEntries([...document.querySelectorAll('audio')].map(x=>[x.dataset.track,x]));function go(track,time){{Object.values(players).forEach(x=>{{if(x!==players[track])x.pause()}});let a=players[track];a.currentTime=+time;a.play();a.scrollIntoView({{behavior:'smooth',block:'center'}})}}document.addEventListener('click',e=>{{let b=e.target.closest('button[data-track]');if(b)go(b.dataset.track,b.dataset.time)}});document.querySelectorAll('svg.curve').forEach(s=>s.addEventListener('click',e=>{{let r=s.getBoundingClientRect();go(s.dataset.track,(e.clientX-r.left)/r.width*+s.dataset.duration)}}));</script></body></html>'''
    (OUT/"vocal_specialist_audit.html").write_text(page,encoding="utf-8")
    dump(OUT/"audit_extremes.json",extremes)
    table="\n".join(f'| {t["track"]} | {t["summary"]["raw_micro_regions"]} | {t["summary"]["merged_regions"]} | {t["summary"]["raw_vocal_duration_seconds"]:.2f} | {t["summary"]["merged_vocal_duration_seconds"]:.2f} | {t["summary"]["gaps_fused"]} | {t["summary"]["regions_removed_by_min_duration"]} |' for t in post["tracks"])
    readme=f"""# Vocal Specialist Bake-off 1

Candidate A, `keums/SingingVoiceDetection`, passed the fixed two-fragment smoke
and was run on five contaminated development tracks. Candidate B was not
inferible because its official supplementary repository publishes neither code
nor pretrained weights.

The candidate A adapter recreates the published Keras CNN in modern tf.keras and
loads the unmodified official HDF5 weights. Native pre-threshold sigmoid scores
are retained every approximately 50 ms. Quadrature aggregates are derived later
from the frozen LF Clock V1 → Anchor V2 lattice.

Human listening found candidate A clearly more useful than CLAP for Vocal. The
raw evidence remains immutable. A reversible display-only transformation uses
`threshold=0.5`, `max_gap_to_merge=2.0 s`, and `min_region_duration=1.0 s`.
These values were not searched or tuned and are not a production threshold.

| Track | Raw micro-regions | Merged regions | Raw vocal s | Merged vocal s | Gaps fused | Short regions removed |
|---|---:|---:|---:|---:|---:|---:|
{table}

Merged duration includes bridged gaps and excludes merged groups shorter than
the minimum. Full raw and derived regions are in `temporal_postprocess.json`.
BS-RoFormer evidence remains separate in `comparison.csv`.

Serve the static audit with:

    .\\.venv\\Scripts\\python.exe scripts\\serve_vocal_exp1_annotation.py --port 8765

Open `http://127.0.0.1:8765/output/vocal_specialist_bakeoff1/vocal_specialist_audit.html`.
"""
    (OUT/"README.md").write_text(readme,encoding="utf-8")
    print(json.dumps({"tracks":len(results["tracks"]),"native_records":sum(len(t["native"]) for t in results["tracks"]),"quadratures":len(rows)}))
if __name__=="__main__":main()
