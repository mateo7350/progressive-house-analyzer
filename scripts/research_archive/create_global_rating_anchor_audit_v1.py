"""Build the 28-track global Rating anchor audit from historic labels only."""

from __future__ import annotations

import csv
import html
import json
import random
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "peak_rating_reopen_model_v1" / "01_dataset.csv"
OUT = ROOT / "output" / "global_rating_anchor_audit_v1"
SELECTION = OUT / "selection_manifest.csv"
RESPONSES_TEMPLATE = OUT / "responses.json"
HTML = OUT / "index.html"
SEED = 20260915
LEVELS = tuple(range(2, 16))  # Level 1 has no historical track.


def audio_uri(path: str) -> str:
    return "file:///" + quote(path.replace("\\", "/"), safe="/:()'-_.~")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with SOURCE.open("r", encoding="utf-8", newline="") as fh:
        source = list(csv.DictReader(fh))
    selected: list[dict[str, object]] = []
    for level in LEVELS:
        candidates = [
            row for row in source
            if int(row["ordinal_level"]) == level and Path(row["file_path"]).is_file()
        ]
        if len(candidates) < 2:
            raise RuntimeError(f"legacy level {level} has {len(candidates)} accessible tracks")
        # Fixed, level-specific pseudo-random selection. No automatic audio
        # score, function inference, or manual curation participates.
        chosen = random.Random(SEED + level).sample(candidates, 2)
        for row in chosen:
            selected.append({
                "track_id": row["ContentID"], "artist": row["artist"], "title": row["title"],
                "path": row["file_path"], "legacy_function": row["function_tag"],
                "legacy_rating": int(row["rating_stars"]), "legacy_global_level": level,
                "expected_global_star": ((level - 1) // 3) + 1,
            })
    if len(selected) != 28 or len({row["track_id"] for row in selected}) != 28:
        raise RuntimeError("selection must contain 28 unique tracks")

    ordered = selected[:]
    random.Random(SEED).shuffle(ordered)
    for presentation_index, row in enumerate(ordered, start=1):
        row["presentation_index"] = presentation_index
        row["audio_url"] = audio_uri(str(row["path"]))

    manifest_fields = [
        "presentation_index", "track_id", "artist", "title", "path", "legacy_function",
        "legacy_rating", "legacy_global_level", "expected_global_star",
    ]
    with SELECTION.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=manifest_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(ordered)
    RESPONSES_TEMPLATE.write_text(json.dumps({
        "schema": "global_rating_anchor_audit_v1", "status": "awaiting_28_human_responses",
        "selection_seed": SEED, "responses": [],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    safe_tracks = [{
        "track_id": row["track_id"], "artist": row["artist"], "title": row["title"],
        "audio_url": row["audio_url"], "presentation_index": row["presentation_index"],
        # Deliberately present only to export logic; never rendered as text.
        "legacy_function": row["legacy_function"], "legacy_rating": row["legacy_rating"],
        "legacy_global_level": row["legacy_global_level"], "expected_global_star": row["expected_global_star"],
    } for row in ordered]
    tracks_json = json.dumps(safe_tracks, ensure_ascii=False).replace("</", "<\\/")
    document = f'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Global Rating — Anchor Audit</title>
<style>
:root{{color-scheme:dark;--bg:#101114;--card:#1b1d22;--line:#30333c;--ink:#f2f4f8;--muted:#a9afbc;--accent:#f6c85f;--selected:#29443f}}*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,-apple-system,Segoe UI,sans-serif}}main{{width:min(900px,calc(100% - 32px));margin:42px auto 72px}}h1{{margin:0 0 8px;font-size:28px}}.intro{{margin:0 0 20px;color:var(--muted)}}.progress{{position:sticky;top:0;z-index:2;padding:12px 16px;background:#24262d;border:1px solid var(--line);border-radius:12px;font-weight:700}}.card{{margin:20px 0;padding:24px;background:var(--card);border:1px solid var(--line);border-radius:14px}}.card.answered{{border-color:#75c7ab}}.case{{color:var(--accent);font-weight:750;letter-spacing:.08em}}h2{{margin:8px 0 16px;font-size:20px}}audio{{width:100%;margin-bottom:18px}}.choices{{display:grid;grid-template-columns:repeat(5,1fr);gap:9px}}button{{font:inherit}}.choice{{padding:13px 5px;border:1px solid #4b4e58;border-radius:10px;background:#262832;color:var(--ink);font-size:18px;cursor:pointer}}.choice.active{{background:var(--selected);border:2px solid #82cfb1}}.export{{width:100%;margin-top:28px;padding:17px;border:0;border-radius:12px;background:var(--accent);color:#21190b;font-size:18px;font-weight:750;cursor:pointer}}#result{{margin-top:16px;color:var(--muted);white-space:pre-wrap}}@media(max-width:620px){{main{{width:min(100% - 20px,900px)}}.choices{{grid-template-columns:repeat(5,1fr)}}.choice{{font-size:15px}}}}
</style></head><body><main><h1>Global Rating</h1><p class="intro">¿En qué zona global del set pondrías este track hoy?</p><div class="progress" id="progress">Casos completos: 0 / 28</div><div id="cards"></div><button class="export" id="export" type="button">Exportar respuestas</button><div id="result" aria-live="polite"></div></main>
<script>
const TRACKS={tracks_json}; const STORAGE_KEY='global_rating_anchor_audit_v1_answers';
const answers=JSON.parse(localStorage.getItem(STORAGE_KEY)||'{{}}');
function persist(){{localStorage.setItem(STORAGE_KEY,JSON.stringify(answers));}}
function download(name,text,type){{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([text],{{type}}));a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),0);}}
function update(){{document.getElementById('progress').textContent=`Casos completos: ${{Object.keys(answers).length}} / ${{TRACKS.length}}`;}}
function render(){{const root=document.getElementById('cards');TRACKS.forEach(t=>{{const card=document.createElement('section');card.className='card';const c=document.createElement('div');c.className='case';c.textContent=`CASO ${{String(t.presentation_index).padStart(2,'0')}}`;const title=document.createElement('h2');title.textContent=`${{t.artist ? t.artist+' — ' : ''}}${{t.title}}`;const audio=document.createElement('audio');audio.controls=true;audio.preload='metadata';audio.src=t.audio_url;const choices=document.createElement('div');choices.className='choices';for(let star=1;star<=5;star++){{const b=document.createElement('button');b.type='button';b.className='choice';b.textContent=`★${{star}}`;if(answers[t.track_id]?.human_new_global_star===star){{b.classList.add('active');card.classList.add('answered');}}b.onclick=()=>{{answers[t.track_id]={{human_new_global_star:star,timestamp:new Date().toISOString()}};persist();choices.querySelectorAll('button').forEach(x=>x.classList.remove('active'));b.classList.add('active');card.classList.add('answered');update();}};choices.append(b);}}card.append(c,title,audio,choices);root.append(card);}});update();}}
function spearman(a,b){{const rank=x=>{{const pairs=x.map((v,i)=>[v,i]).sort((u,v)=>u[0]-v[0]);const r=Array(x.length);for(let i=0;i<pairs.length;){{let j=i;while(j+1<pairs.length&&pairs[j+1][0]===pairs[i][0])j++;const avg=(i+j+2)/2;for(let k=i;k<=j;k++)r[pairs[k][1]]=avg;i=j+1;}}return r;}};const ra=rank(a),rb=rank(b),ma=ra.reduce((s,x)=>s+x,0)/a.length,mb=rb.reduce((s,x)=>s+x,0)/b.length;let num=0,da=0,db=0;for(let i=0;i<a.length;i++){{const x=ra[i]-ma,y=rb[i]-mb;num+=x*y;da+=x*x;db+=y*y;}}return num/Math.sqrt(da*db);}}
document.getElementById('export').onclick=()=>{{if(Object.keys(answers).length!==TRACKS.length){{document.getElementById('result').textContent='Completá los 28 casos antes de exportar.';return;}}const responses=TRACKS.map(t=>({{track_id:t.track_id,artist:t.artist,title:t.title,legacy_function:t.legacy_function,legacy_rating:t.legacy_rating,legacy_global_level:t.legacy_global_level,expected_global_star:t.expected_global_star,human_new_global_star:answers[t.track_id].human_new_global_star,timestamp:answers[t.track_id].timestamp}}));const exact=responses.filter(r=>r.expected_global_star===r.human_new_global_star).length;const errs=responses.map(r=>Math.abs(r.expected_global_star-r.human_new_global_star));const within=errs.filter(e=>e<=1).length;const matrix=Array.from({{length:5}},()=>Array(5).fill(0));responses.forEach(r=>matrix[r.expected_global_star-1][r.human_new_global_star-1]++);const metrics={{exact_agreement_percent:100*exact/responses.length,within_plus_minus_1_percent:100*within/responses.length,mean_absolute_error:errs.reduce((a,b)=>a+b,0)/errs.length,spearman: spearman(responses.map(r=>r.expected_global_star),responses.map(r=>r.human_new_global_star)),confusion_matrix_rows_expected_columns_human:matrix}};const csv=['track_id,artist,title,legacy_function,legacy_rating,legacy_global_level,expected_global_star,human_new_global_star,absolute_error',...responses.map(r=>[r.track_id,r.artist,r.title,r.legacy_function,r.legacy_rating,r.legacy_global_level,r.expected_global_star,r.human_new_global_star,Math.abs(r.expected_global_star-r.human_new_global_star)].map(v=>'"'+String(v).replaceAll('"','""')+'"').join(','))].join('\\n');download('responses.json',JSON.stringify({{schema:'global_rating_anchor_audit_v1',responses}},null,2),'application/json');download('audit_results.csv',csv,'text/csv;charset=utf-8');download('audit_metrics.json',JSON.stringify(metrics,null,2),'application/json');document.getElementById('result').textContent=`Exportados responses.json, audit_results.csv y audit_metrics.json.\nExact agreement: ${{metrics.exact_agreement_percent.toFixed(1)}}% | Within ±1: ${{metrics.within_plus_minus_1_percent.toFixed(1)}}% | MAE: ${{metrics.mean_absolute_error.toFixed(3)}} | Spearman: ${{metrics.spearman.toFixed(3)}}`;}};render();
</script></body></html>'''
    HTML.write_text(document, encoding="utf-8")
    rendered = HTML.read_text(encoding="utf-8")
    assert "const TRACKS=" in rendered and "function render" in rendered
    assert "DJ Tagger" not in rendered and "effective_energy" not in rendered
    print(f"tracks={len(ordered)} levels={len(LEVELS)}/15 interface={HTML}")


if __name__ == "__main__":
    main()
