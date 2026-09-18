"""Build a blinded, local file:// pairwise listening session from existing POC pairs."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "track_energy_poc_v1" / "playlist_rating_validation_20260913" / "pairwise_candidates.json"
OUT = SOURCE.parent / "human_validation"
SEED = "track_energy_pairwise_v1_fixed_seed_20260913"


def token(value: str) -> int:
    return int(hashlib.sha256((SEED + value).encode()).hexdigest()[:16], 16)


def audio_url(path: str) -> str:
    return Path(path).as_uri()


def build_pairs(rows: list[dict]) -> list[dict]:
    pairs = []
    for row in rows:
        pair_id = f"{row['candidate']}__{row['phase']}__{row['pair']}"
        swap = bool(token(pair_id + "__swap") % 2)
        original_a, original_b = row["track_A"], row["track_B"]
        displayed_a, displayed_b = (original_b, original_a) if swap else (original_a, original_b)
        pairs.append({"pair_id": pair_id, "candidate": row["candidate"], "phase": row["phase"],
                      "original_track_1": original_a, "original_track_2": original_b, "display_swap": swap,
                      "display_A": {**displayed_a, "audio_url": audio_url(displayed_a["folder_path"])},
                      "display_B": {**displayed_b, "audio_url": audio_url(displayed_b["folder_path"])}})
    return sorted(pairs, key=lambda pair: (token(pair["pair_id"] + "__order"), pair["pair_id"]))


def main() -> None:
    rows = json.loads(SOURCE.read_text(encoding="utf-8"))
    pairs = build_pairs(rows)
    if len(pairs) != 18 or len({pair["pair_id"] for pair in pairs}) != 18:
        raise RuntimeError("expected exactly 18 unique pairwise candidates")
    OUT.mkdir(parents=True, exist_ok=True)
    metadata = {"schema_version": "track_energy_pairwise_human_validation_v1", "seed": SEED,
                "pair_count": len(pairs), "source": str(SOURCE), "blinding": "candidate, phase, values, ranks and expected ordering are embedded only for post-session analysis and never rendered", "pairs": pairs}
    (OUT / "session_metadata.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    (OUT / "responses.json").write_text(json.dumps({"schema_version": metadata["schema_version"], "responses": []}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    with (OUT / "responses.csv").open("w", newline="", encoding="utf-8") as handle:
        csv.DictWriter(handle, fieldnames=["pair_id", "candidate", "phase", "track_A", "track_B", "original_track_1", "original_track_2", "display_swap", "answer", "selected_track_identity", "timestamp"]).writeheader()
    payload = json.dumps({"seed": SEED, "pairs": pairs}, ensure_ascii=False).replace("</", "<\\/")
    html = f'''<!doctype html><meta charset="utf-8"><title>Track Energy — Pairwise Validation</title>
<style>body{{font-family:system-ui;max-width:980px;margin:32px auto;padding:0 18px;background:#121417;color:#f4f4f5}} .sub{{color:#adb5bd}} .pair{{display:grid;grid-template-columns:1fr 1fr;gap:18px}} .card{{background:#1c2026;padding:18px;border-radius:12px}} h2{{font-size:18px;margin:0 0 12px}} audio{{width:100%}} button{{cursor:pointer;border:0;border-radius:8px;padding:11px 17px;font-weight:700;margin:6px;background:#343a40;color:#fff}} button.answer{{font-size:18px;background:#395f88}} button.active{{outline:3px solid #ffe066}} #complete{{font-size:20px;color:#8ce99a;font-weight:700}} .controls{{display:flex;justify-content:space-between;align-items:center;margin:18px 0}} .hidden{{display:none}}</style>
<h1>¿Cuál se siente más energético?</h1><p class="sub">Escuchá y compará libremente. No hace falta identificar instrumentos ni elementos musicales.</p>
<div id="status"></div><div id="complete" class="hidden">Validación completada — 18/18 respuestas guardadas.</div>
<div id="session"><div class="pair"><section class="card"><h2 id="aName"></h2><audio id="audioA" controls preload="metadata"></audio><button id="playA">Play / Pause A</button></section><section class="card"><h2 id="bName"></h2><audio id="audioB" controls preload="metadata"></audio><button id="playB">Play / Pause B</button></section></div>
<div style="text-align:center;margin:20px"><button class="answer" id="answerA">A</button><button class="answer" id="answerB">B</button><button class="answer" id="answerSimilar">SIMILAR</button></div><div class="controls"><button id="previous">◀ Anterior</button><button id="next">Siguiente ▶</button></div><div><button id="exportJson">Export JSON</button><button id="exportCsv">Export CSV</button></div></div>
<script>const DATA={payload}, KEY='track_energy_pairwise_v1_'+DATA.seed; let responses=JSON.parse(localStorage.getItem(KEY)||'{{}}'), index=0; const a=document.querySelector('#audioA'),b=document.querySelector('#audioB'); function identity(t){{return t.artist?`${{t.artist}} — ${{t.title}}`:t.title}} function pair(){{return DATA.pairs[index]}} function save(){{localStorage.setItem(KEY,JSON.stringify(responses))}} function render(){{let p=pair(),r=responses[p.pair_id]; document.querySelector('#status').textContent=`Par ${{index+1}} de ${{DATA.pairs.length}}`;document.querySelector('#aName').textContent='A — '+identity(p.display_A);document.querySelector('#bName').textContent='B — '+identity(p.display_B);a.src=p.display_A.audio_url;b.src=p.display_B.audio_url;['A','B','SIMILAR'].forEach(x=>document.querySelector('#answer'+(x==='SIMILAR'?'Similar':x)).classList.toggle('active',r&&r.answer===x));document.querySelector('#complete').classList.toggle('hidden',Object.keys(responses).length===DATA.pairs.length);}} function choose(answer){{let p=pair(), selected=answer==='A'?p.display_A:answer==='B'?p.display_B:null;responses[p.pair_id]={{pair_id:p.pair_id,candidate:p.candidate,phase:p.phase,track_A:p.display_A,track_B:p.display_B,original_track_1:p.original_track_1,original_track_2:p.original_track_2,display_swap:p.display_swap,answer,selected_track_identity:selected?selected.content_id:null,timestamp:new Date().toISOString()}};save();render();}} function download(name,type,text){{let u=URL.createObjectURL(new Blob([text],{{type}})),x=document.createElement('a');x.href=u;x.download=name;x.click();URL.revokeObjectURL(u)}} a.onplay=()=>b.pause();b.onplay=()=>a.pause();document.querySelector('#playA').onclick=()=>a.paused?a.play():a.pause();document.querySelector('#playB').onclick=()=>b.paused?b.play():b.pause();document.querySelector('#answerA').onclick=()=>choose('A');document.querySelector('#answerB').onclick=()=>choose('B');document.querySelector('#answerSimilar').onclick=()=>choose('SIMILAR');document.querySelector('#previous').onclick=()=>{{index=Math.max(0,index-1);render()}};document.querySelector('#next').onclick=()=>{{index=Math.min(DATA.pairs.length-1,index+1);render()}};document.querySelector('#exportJson').onclick=()=>download('responses.json','application/json',JSON.stringify({{schema_version:'track_energy_pairwise_human_validation_v1',responses:Object.values(responses)}},null,2));document.querySelector('#exportCsv').onclick=()=>{{let h=['pair_id','candidate','phase','track_A','track_B','original_track_1','original_track_2','display_swap','answer','selected_track_identity','timestamp'];let q=x=>`"${{String(x??'').replaceAll('"','""')}}"`;download('responses.csv','text/csv',h.join(',')+'\\n'+Object.values(responses).map(r=>h.map(k=>q(typeof r[k]==='object'?JSON.stringify(r[k]):r[k])).join(',')).join('\\n'))}};let first=DATA.pairs.findIndex(p=>!responses[p.pair_id]);index=first<0?0:first;render();</script>'''
    (OUT / "pairwise_validation.html").write_text(html, encoding="utf-8")


if __name__ == "__main__": main()
