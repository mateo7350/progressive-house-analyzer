"""Prepare, but do not analyze, the final small human calibration for RHYTHM_LOADED."""
from __future__ import annotations

import html
import json
import os
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "rhythm_loaded_poc_v2"
DIST = OUT / "rhythm_activity_distribution.json"
AUDIT = OUT / "binary" / "calibration.html"
MANIFEST = OUT / "binary" / "calibration_manifest.json"
SAMPLE_COUNT = 8


def relative(from_dir: Path, target: Path) -> str:
    return Path(os.path.relpath(target, from_dir)).as_posix()


def select(rows: list[dict]) -> tuple[list[dict], list[float]]:
    """Fixed evenly spaced value targets; nearest unused nonduplicate sample per target."""
    values = np.asarray([r["events_per_beat"] for r in rows], dtype=float)
    targets = np.linspace(float(values.min()), float(values.max()), SAMPLE_COUNT)
    picked, used, used_values = [], set(), set()
    for target in targets:
        choices = sorted(range(len(rows)), key=lambda i: (abs(values[i] - target), rows[i]["track_id"], rows[i]["quadrature"]))
        index = next((i for i in choices if i not in used and values[i] not in used_values), None)
        if index is None:
            index = next(i for i in choices if i not in used)
        used.add(index)
        used_values.add(values[index])
        picked.append(dict(rows[index]))
    for number, row in enumerate(picked, 1):
        row["sample"] = number
    return picked, targets.tolist()


def main() -> None:
    distribution = json.loads(DIST.read_text(encoding="utf-8"))
    samples, targets = select(distribution["quadratures"])
    binary_dir = AUDIT.parent
    binary_dir.mkdir(exist_ok=True)
    for row in samples:
        evidence = json.loads((OUT / row["track_id"] / "evidence.json").read_text(encoding="utf-8"))
        row["start_seconds"] = next(q["start_seconds"] for q in evidence["quadratures"] if q["quadrature"] == row["quadrature"])
        row["end_seconds"] = next(q["end_seconds"] for q in evidence["quadratures"] if q["quadrature"] == row["quadrature"])
        row["percussive_solo"] = relative(binary_dir, (OUT / row["track_id"] / evidence["percussive_relative_path"]).resolve())
    manifest = {
        "status": "AWAITING_HUMAN_LABELS", "selection": "Eight fixed evenly spaced targets from global min to max; nearest unused quadrature per target; duplicate activity values avoided when possible.",
        "targets_events_per_beat": targets, "question": "Escuchando solamente lo percusivo: ¿esto se siente como un patrón rítmico SIMPLE o CARGADO?", "samples": samples,
        "no_threshold": True, "no_labels_inferred": True,
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    payload = json.dumps(manifest, ensure_ascii=False, separators=(",", ":"))
    rows = "".join("<tr data-i='%d'><td>%d</td><td>%s</td><td>Q%02d</td><td>%.5f</td><td><button class='play'>PERCUSSIVE SOLO</button></td><td><button class='answer' data-answer='simple'>SIMPLE</button> <button class='answer' data-answer='loaded'>LOADED</button><span class='chosen'></span></td></tr>" % (i, r["sample"], html.escape(r["track"]), r["quadrature"], r["events_per_beat"]) for i, r in enumerate(samples))
    page = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>RHYTHM_LOADED — Binary calibration</title><style>body{{font:15px system-ui;margin:28px;max-width:1200px;background:#10131a;color:#eef3fa}}p{{color:#b6c5d5;line-height:1.45}}table{{width:100%;border-collapse:collapse;margin-top:20px}}th,td{{border-bottom:1px solid #314158;padding:10px;text-align:left;vertical-align:middle}}button{{padding:7px 10px;border:1px solid #64748b;border-radius:5px;background:#27334a;color:#fff;cursor:pointer}}button.chosen{{background:#0d7490;border-color:#5eead4}}#now{{margin-left:10px;font-variant-numeric:tabular-nums}}audio{{display:block;width:min(760px,100%);margin:12px 0}}.chosen{{margin-left:8px;color:#67e8f9;font-weight:700}}</style><body><h1>RHYTHM_LOADED — final binary calibration</h1><p><b>Pregunta:</b> “Escuchando solamente lo percusivo: ¿esto se siente como un patrón rítmico SIMPLE o CARGADO?”</p><p>SIMPLE: four-on-floor relativamente básico / poca actividad adicional. LOADED: claramente más actividad, groove o percusión adicional. No hace falta identificar instrumentos, contar golpes ni reconocer síncopas técnicamente.</p><audio id="audio" controls preload="metadata"></audio><button id="export">EXPORT JSON</button><span id="now"></span><table><thead><tr><th>Sample</th><th>Track</th><th>Quadrature</th><th>RHYTHM_ACTIVITY</th><th>Listen</th><th>Response</th></tr></thead><tbody>{rows}</tbody></table><script>const D={payload},A=document.querySelector('#audio'),K='pha-rhythm-loaded-calibration-v1',saved=JSON.parse(localStorage.getItem(K)||'{{}}');let active=null;function fmt(t){{return Math.floor(t/60)+':'+(t%60).toFixed(1).padStart(4,'0')}}function render(){{document.querySelectorAll('tbody tr').forEach((tr,i)=>{{let value=saved[D.samples[i].sample]||'';tr.querySelectorAll('.answer').forEach(b=>b.classList.toggle('chosen',b.dataset.answer===value));tr.querySelector('.chosen').textContent=value?value.toUpperCase():''}})}}function play(i){{let x=D.samples[i];active=x;A.src=x.percussive_solo;A.addEventListener('loadedmetadata',()=>{{A.currentTime=x.start_seconds;A.play()}},{{once:true}})}}document.querySelectorAll('.play').forEach((b,i)=>b.onclick=()=>play(i));document.querySelectorAll('.answer').forEach(b=>b.onclick=()=>{{let i=+b.closest('tr').dataset.i;saved[D.samples[i].sample]=b.dataset.answer;localStorage.setItem(K,JSON.stringify(saved));render()}});A.ontimeupdate=()=>{{if(active&&A.currentTime>=active.end_seconds)A.pause();document.querySelector('#now').textContent=fmt(A.currentTime||0)}};document.querySelector('#export').onclick=()=>{{let answers=D.samples.map(x=>({{sample:x.sample,track:x.track,quadrature:x.quadrature,rhythm_activity:x.events_per_beat,human_answer:saved[x.sample]||null}}));let blob=new Blob([JSON.stringify(answers,null,2)],{{type:'application/json'}}),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='rhythm_binary_calibration_responses.json';a.click();URL.revokeObjectURL(a.href)}};render();</script>'''
    AUDIT.write_text(page, encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
