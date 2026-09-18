"""Build a human-only Melody Role candidate audit from contaminated audio.

This script extracts master-audio clips and creates a labeling page.  It never
loads Melody SegNet outputs or computes audio/MIR features.
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
from pathlib import Path

import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "melody_role_gt"
CLIPS = OUT / "clips"

CANDIDATES = [
    {
        "id": "fg_quantum_confirmed",
        "track": "Maze 28 - Quantum Touch.mp3",
        "source": "audio/audios4/Maze 28 - Quantum Touch.mp3",
        "start": 143.081673,
        "end": 158.949400,
        "candidate_type": "FOREGROUND_CANDIDATE",
        "candidate_reason": "First homogeneous half of the previously human-confirmed foreground-melody passage.",
        "human_label": "FOREGROUND",
        "notes": "Prior user audit explicitly confirmed clear foreground melody.",
    },
    {
        "id": "fg_quantum_followup",
        "track": "Maze 28 - Quantum Touch.mp3",
        "source": "audio/audios4/Maze 28 - Quantum Touch.mp3",
        "start": 158.949400,
        "end": 174.817126,
        "candidate_type": "FOREGROUND_CANDIDATE",
        "candidate_reason": "Second short half of the prior foreground passage; audit independently to avoid inheriting a role across a possible change.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "fg_always_mid",
        "track": "always__tinlicker_extended_mix_.mp3",
        "source": "audio/audios4/always__tinlicker_extended_mix_.mp3",
        "start": 140.362100,
        "end": 155.972062,
        "candidate_type": "FOREGROUND_CANDIDATE",
        "candidate_reason": "Previously inspected development quadrature; audition for a clear lead/hook without assigning GT.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "fg_always_late",
        "track": "always__tinlicker_extended_mix_.mp3",
        "source": "audio/audios4/always__tinlicker_extended_mix_.mp3",
        "start": 358.901572,
        "end": 374.511535,
        "candidate_type": "FOREGROUND_CANDIDATE",
        "candidate_reason": "Different late-track development quadrature; audition for foreground melody diversity.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "bg_sofia_ambiguous",
        "track": "John Moblack - Sofia (Ewan Rill Remix).wav",
        "source": "audio/audios4/John Moblack - Sofia (Ewan Rill Remix).wav",
        "start": 192.256240,
        "end": 208.256197,
        "candidate_type": "BACKGROUND_CANDIDATE",
        "candidate_reason": "Previously confirmed harmonic-atmosphere passage; audit whether an actual secondary melodic line exists.",
        "human_label": "AMBIGUOUS",
        "notes": "Do not reinterpret harmonic atmosphere as background melody without a new human verdict.",
    },
    {
        "id": "bg_lane8_breakdown",
        "track": "lane_8__jyll___stay_still__a_little_while.mp3",
        "source": "audio/audios4/lane_8__jyll___stay_still__a_little_while.mp3",
        "start": 168.788225,
        "end": 184.148223,
        "candidate_type": "BACKGROUND_CANDIDATE",
        "candidate_reason": "Previously inspected sparse/breakdown quadrature; audition for a subordinate melodic line versus harmony only.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "bg_always_sparse",
        "track": "always__tinlicker_extended_mix_.mp3",
        "source": "audio/audios4/always__tinlicker_extended_mix_.mp3",
        "start": 296.461723,
        "end": 312.071685,
        "candidate_type": "BACKGROUND_CANDIDATE",
        "candidate_reason": "Previously inspected contrasting development quadrature; audition for quiet accompaniment versus no melody.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "bg_neuro_transition",
        "track": "Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3",
        "source": "audio/newaudiosv3/Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3",
        "start": 145.000000,
        "end": 160.000000,
        "candidate_type": "BACKGROUND_CANDIDATE",
        "candidate_reason": "Previously audited development transition; audition for any secondary melodic sequence distinct from FX/harmony.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "nm_dixieland_ambiguous",
        "track": "Will DeKeizer - Dixieland.mp3",
        "source": "audio/audios4/Will DeKeizer - Dixieland.mp3",
        "start": 16.257540,
        "end": 32.258097,
        "candidate_type": "NO_MELODY_CANDIDATE",
        "candidate_reason": "First half of the prior groove passage; audit separately because a light melody was reported somewhere in the longer window.",
        "human_label": "AMBIGUOUS",
        "notes": "Do not reinterpret the previous groove verdict as NO_MELODY.",
    },
    {
        "id": "nm_dixieland_intro",
        "track": "Will DeKeizer - Dixieland.mp3",
        "source": "audio/audios4/Will DeKeizer - Dixieland.mp3",
        "start": 0.256983,
        "end": 16.257540,
        "candidate_type": "NO_MELODY_CANDIDATE",
        "candidate_reason": "Short intro/groove development quadrature; audition for absence of a relevant melodic line.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "nm_lane8_intro",
        "track": "lane_8__jyll___stay_still__a_little_while.mp3",
        "source": "audio/audios4/lane_8__jyll___stay_still__a_little_while.mp3",
        "start": 0.000000,
        "end": 15.188248,
        "candidate_type": "NO_MELODY_CANDIDATE",
        "candidate_reason": "Short opening quadrature; audition for groove/texture/harmony without a melodic line.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "nm_deadly_groove",
        "track": "Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "source": "audio/newaudiosv3/Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "start": 60.000000,
        "end": 76.000000,
        "candidate_type": "NO_MELODY_CANDIDATE",
        "candidate_reason": "Previously reused rhythmic-layer development slice; audition for kick/bass/percussion without relevant melody.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "amb_quantum_transition",
        "track": "Maze 28 - Quantum Touch.mp3",
        "source": "audio/audios4/Maze 28 - Quantum Touch.mp3",
        "start": 127.000000,
        "end": 143.000000,
        "candidate_type": "AMBIGUOUS_CANDIDATE",
        "candidate_reason": "Previously audited transition immediately before the confirmed melody; role may change inside or near the edge.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "amb_lane8_build",
        "track": "lane_8__jyll___stay_still__a_little_while.mp3",
        "source": "audio/audios4/lane_8__jyll___stay_still__a_little_while.mp3",
        "start": 183.381000,
        "end": 195.381000,
        "candidate_type": "AMBIGUOUS_CANDIDATE",
        "candidate_reason": "Short build/arrival neighborhood previously difficult to identify; audition without forcing a melody role.",
        "human_label": "",
        "notes": "",
    },
    {
        "id": "amb_deadly_impact",
        "track": "Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "source": "audio/newaudiosv3/Layton Giordani & Bart Skils - Deadly Valentine.mp3",
        "start": 100.000000,
        "end": 112.000000,
        "candidate_type": "AMBIGUOUS_CANDIDATE",
        "candidate_reason": "Previously audited impact/transition neighborhood; audition for homogeneous role or mark ambiguous.",
        "human_label": "",
        "notes": "",
    },
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_clip(item: dict) -> None:
    source = ROOT / item["source"]
    target = CLIPS / f"{item['id']}.wav"
    with sf.SoundFile(source) as audio:
        start_frame = round(item["start"] * audio.samplerate)
        end_frame = min(len(audio), round(item["end"] * audio.samplerate))
        if end_frame <= start_frame:
            raise ValueError(f"Invalid interval for {item['id']}")
        audio.seek(start_frame)
        samples = audio.read(end_frame - start_frame, dtype="float32", always_2d=True)
        sf.write(target, samples, audio.samplerate, subtype="PCM_16")
    item["clip"] = f"clips/{target.name}"
    item["duration"] = (end_frame - start_frame) / audio.samplerate
    item["source_sha256"] = sha256(source)
    item["clip_sha256"] = sha256(target)


def write_csv() -> None:
    fields = ["track", "start", "end", "candidate_reason", "human_label", "notes"]
    with (OUT / "candidates.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in CANDIDATES:
            writer.writerow({key: item[key] for key in fields})


def write_html() -> None:
    payload = json.dumps(CANDIDATES, ensure_ascii=False).replace("</", "<\\/")
    labels = ("FOREGROUND", "BACKGROUND", "NO_MELODY", "AMBIGUOUS")
    cards = []
    for item in CANDIDATES:
        buttons = "".join(
            f'<button type="button" data-label="{label}">{label}</button>'
            for label in labels
        )
        current = item["human_label"] or "SIN ETIQUETAR"
        cards.append(
            f'<section class="card" data-id="{html.escape(item["id"])}">'
            f'<h2>{html.escape(item["track"])}</h2>'
            f'<p class="meta">{item["start"]:.3f} → {item["end"]:.3f} s · '
            f'{item["duration"]:.2f} s · {html.escape(item["candidate_type"])}</p>'
            f'<p>{html.escape(item["candidate_reason"])}</p>'
            f'<p><strong>Human label actual:</strong> '
            f'<span class="current-label">{html.escape(current)}</span></p>'
            f'<audio controls preload="metadata" src="{html.escape(item["clip"])}"></audio>'
            f'<div class="actions">{buttons}</div><p class="note">Notas</p>'
            f'<textarea rows="2">{html.escape(item["notes"])}</textarea></section>'
        )
    cards_html = "".join(cards)
    template = """<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Melody Role human GT</title><style>
body{margin:0;background:#10131a;color:#eef2f7;font:15px system-ui}main{max-width:980px;margin:auto;padding:22px}.card{background:#191e28;border:1px solid #343c4a;border-radius:10px;padding:17px;margin:17px 0}audio{width:100%}.meta,.note{color:#aeb7c7}.actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}button{padding:9px 12px;border:1px solid #536075;background:#252c39;color:#eef2f7;border-radius:7px;cursor:pointer}button.active{background:#7755a8;border-color:#d8afff}.save{background:#315f4b}textarea{width:100%;box-sizing:border-box;background:#10141c;color:#eef2f7;border:1px solid #455064;border-radius:6px;padding:8px}.progress{position:sticky;top:0;background:#10131a;padding:10px 0;z-index:2}</style></head><body><main><h1>Melody Role — human GT</h1><p class="note">Sólo MASTER audio. No hay features, scores, stems ni predicciones. Candidate bucket es una razón de muestreo, no ground truth.</p><div class="progress"><strong id="progress">Cargando estado…</strong> <button class="save" id="download" type="button">Download reviewed CSV</button></div><div id="root">__CARDS__</div></main><script>
if(typeof document==='undefined'){WScript.Quit(0)}
var D=__DATA__;var labels=['FOREGROUND','BACKGROUND','NO_MELODY','AMBIGUOUS'];var key='melody-role-human-gt-v1';var state={};try{state=JSON.parse(localStorage.getItem(key)||'{}')||{}}catch(error){state={}}for(var i=0;i<D.length;i++){if(!Object.prototype.hasOwnProperty.call(state,D[i].id)){state[D[i].id]={label:D[i].human_label||'',notes:D[i].notes||''}}}function csvEscape(value){return '"'+String(value==null?'':value).split('"').join('""')+'"'}function save(){try{localStorage.setItem(key,JSON.stringify(state))}catch(error){}var count=0;for(var id in state){if(Object.prototype.hasOwnProperty.call(state,id)&&state[id].label){count++}}document.getElementById('progress').textContent='Annotated '+count+'/'+D.length}function paint(card,id){var current=state[id]||{label:'',notes:''};card.querySelector('.current-label').textContent=current.label||'SIN ETIQUETAR';var buttons=card.querySelectorAll('button[data-label]');for(var j=0;j<buttons.length;j++){buttons[j].className=buttons[j].getAttribute('data-label')===current.label?'active':''}card.querySelector('textarea').value=current.notes||''}var cards=document.querySelectorAll('.card');for(var c=0;c<cards.length;c++){(function(card){var id=card.getAttribute('data-id');var buttons=card.querySelectorAll('button[data-label]');for(var b=0;b<buttons.length;b++){buttons[b].onclick=function(){state[id].label=this.getAttribute('data-label');save();paint(card,id)}}var notes=card.querySelector('textarea');notes.oninput=function(){state[id].notes=this.value;save()};paint(card,id)})(cards[c])}document.getElementById('download').onclick=function(){var rows=['track,start,end,candidate_reason,human_label,notes'];for(var i=0;i<D.length;i++){var item=D[i];var current=state[item.id]||{label:'',notes:''};rows.push([item.track,item.start,item.end,item.candidate_reason,current.label,current.notes].map(csvEscape).join(','))}var link=document.createElement('a');link.href=URL.createObjectURL(new Blob([rows.join(String.fromCharCode(10))],{type:'text/csv;charset=utf-8'}));link.download='candidates_reviewed.csv';link.click();setTimeout(function(){URL.revokeObjectURL(link.href)},0)};save();window.__MELODY_GT_AUDIT__={cards:cards.length,audios:document.querySelectorAll('audio').length,buttons:document.querySelectorAll('button[data-label]').length,rows:D.length};
</script></body></html>""".replace("__DATA__", payload).replace("__CARDS__", cards_html)
    (OUT / "audit.html").write_text(template, encoding="utf-8")


def write_readme() -> None:
    (OUT / "README.md").write_text(
        """# Melody Role human ground-truth audit

Human-only candidate set built from already-contaminated development audio.
The page exposes only short MASTER clips and selection context; no Melody
SegNet output, MIR feature, stem, threshold, score or prediction is shown.

Candidate allocation: 4 foreground candidates, 4 background candidates,
4 no-melody candidates and 3 ambiguous candidates. These are sampling buckets,
not labels. `human_label` is initially empty except for the previously confirmed
Quantum Touch foreground and the required ambiguous Sofia/Dixieland cases.

Run `python -m http.server 8765` from the repository root, then open:

`http://localhost:8765/output/melody_role_gt/audit.html`

Selections are saved locally in the browser. Use **Download reviewed CSV** after
auditing. Do not run the Melody Role feature comparison until that reviewed CSV
has been inspected and frozen.

The 15 cards and audio elements are rendered statically into the HTML; JavaScript
only manages label/notes persistence and CSV download. This avoids a blank audit
if dynamic card creation fails. Validate the served page with:

`python scripts/validate_melody_role_gt.py`
""",
        encoding="utf-8",
    )


def write_manifest() -> None:
    files = []
    for path in sorted(p for p in OUT.rglob("*") if p.is_file() and p.name != "freeze_manifest.json"):
        files.append({
            "path": path.relative_to(ROOT).as_posix(),
            "size": path.stat().st_size,
            "sha256": sha256(path),
        })
    manifest = {
        "status": "MELODY_ROLE_HUMAN_GT_CANDIDATES_READY",
        "dataset": "DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT",
        "candidate_count": len(CANDIDATES),
        "candidate_distribution": {
            key: sum(item["candidate_type"] == key for item in CANDIDATES)
            for key in sorted({item["candidate_type"] for item in CANDIDATES})
        },
        "initial_human_labels": {
            "FOREGROUND": sum(item["human_label"] == "FOREGROUND" for item in CANDIDATES),
            "BACKGROUND": sum(item["human_label"] == "BACKGROUND" for item in CANDIDATES),
            "NO_MELODY": sum(item["human_label"] == "NO_MELODY" for item in CANDIDATES),
            "AMBIGUOUS": sum(item["human_label"] == "AMBIGUOUS" for item in CANDIDATES),
            "UNLABELED": sum(not item["human_label"] for item in CANDIDATES),
        },
        "feature_comparison_executed": False,
        "generator": {
            "path": "scripts/build_melody_role_gt.py",
            "sha256": sha256(ROOT / "scripts" / "build_melody_role_gt.py"),
        },
        "validator": {
            "path": "scripts/validate_melody_role_gt.py",
            "sha256": sha256(ROOT / "scripts" / "validate_melody_role_gt.py"),
        },
        "files": files,
    }
    (OUT / "freeze_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    CLIPS.mkdir(parents=True, exist_ok=True)
    for item in CANDIDATES:
        extract_clip(item)
    write_csv()
    write_html()
    write_readme()
    write_manifest()
    print(json.dumps({"candidates": len(CANDIDATES), "output": str(OUT)}, indent=2))


if __name__ == "__main__":
    main()
