"""Create exact master excerpts and a deliberately blind PAD listening page."""

from __future__ import annotations

import html
import json
from pathlib import Path

import librosa
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
TRANSFER = ROOT / "output" / "pad_master_transfer_poc" / "summary.json"
OUT = ROOT / "output" / "pad_master_transfer_poc" / "human_audit"
MASTERS = {
    "deadly_valentine": ROOT / "audio" / "newaudiosv3" / "Layton Giordani & Bart Skils - Deadly Valentine.mp3",
    "neurotransmitter": ROOT / "audio" / "newaudiosv3" / "Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3",
    "lane8": ROOT / "audio" / "audios4" / "lane_8__jyll___stay_still__a_little_while.mp3",
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    report = json.loads(TRANSFER.read_text(encoding="utf-8"))
    items = []
    for index, row in enumerate(report["intervals"], start=1):
        start, end = float(row["start"]), float(row["end"])
        source = MASTERS[row["track_id"]]
        audio, sr = librosa.load(source, sr=None, mono=False, offset=start, duration=end - start)
        expected = round((end - start) * sr)
        if audio.shape[-1] < expected:
            raise RuntimeError(f"Truncated source excerpt: {source.name}")
        audio = audio[..., :expected]
        name = f"{index:02d}_{row['track_id']}_{start:.3f}_{end:.3f}.wav"
        sf.write(OUT / name, audio.T, sr, subtype="PCM_16")
        items.append({
            "id": row["id"], "track": row["track"], "start": start, "end": end,
            "pad_probability": float(row["pad_probability"]), "master_file": name,
            "harmonic_solo_file": None,
        })
    cards = "\n".join(
        f'''<section class="card" data-id="{html.escape(item["id"])}">
  <h2>{html.escape(item["track"])} <small>{item["start"]:.3f}–{item["end"]:.3f}</small></h2>
  <p>PAD probability: {item["pad_probability"]:.3f}</p>
  <label>MASTER</label><audio controls preload="metadata" src="{html.escape(item["master_file"])}"></audio>
  <div class="choices"><button data-choice="A">A = PAD/harmonic background claro</button><button data-choice="B">B = NO PAD</button><button data-choice="C">C = ambiguo/no sé</button></div>
  <textarea placeholder="Nota opcional (qué escuchaste)"></textarea>
</section>'''
        for item in items
    )
    page = f'''<!doctype html><html lang="es"><meta charset="utf-8"><title>PAD listening audit</title>
<style>body{{font:16px system-ui;max-width:820px;margin:28px auto;padding:0 16px}}.card{{border:1px solid #bbb;border-radius:8px;padding:16px;margin:16px 0}}small{{font-weight:normal;color:#555}}audio{{width:100%;display:block;margin:6px 0 12px}}button{{margin:3px;padding:7px}}button.active{{background:#165dff;color:white}}textarea{{display:block;width:100%;box-sizing:border-box;min-height:48px;margin-top:10px}}</style>
<h1>Auditoría humana: PAD / harmonic-background</h1><p>Escuchá cada MASTER y elegí una sola opción. La selección se guarda localmente en este navegador.</p>{cards}
<button id="copy">Copiar decisiones</button><pre id="status"></pre>
<script>const key='pad-master-human-audit-v1', saved=JSON.parse(localStorage.getItem(key)||'{{}}'); document.querySelectorAll('.card').forEach(card=>{{const id=card.dataset.id, note=card.querySelector('textarea'); note.value=saved[id]?.note||''; card.querySelectorAll('button[data-choice]').forEach(b=>{{if(saved[id]?.choice===b.dataset.choice)b.classList.add('active');b.onclick=()=>{{saved[id]={{choice:b.dataset.choice,note:note.value}};localStorage.setItem(key,JSON.stringify(saved));card.querySelectorAll('button[data-choice]').forEach(x=>x.classList.toggle('active',x===b));}}}});note.oninput=()=>{{saved[id]={{choice:saved[id]?.choice||'',note:note.value}};localStorage.setItem(key,JSON.stringify(saved));}}}});document.querySelector('#copy').onclick=async()=>{{await navigator.clipboard.writeText(JSON.stringify(saved,null,2));document.querySelector('#status').textContent='Decisiones copiadas.';}};</script></html>'''
    (OUT / "audit.html").write_text(page, encoding="utf-8")
    (OUT / "manifest.json").write_text(json.dumps({"items": items, "harmonic_solo_status": "No existing isolated harmonic audio matched these exact intervals; existing harmonic artifacts are NPZ evidence only, so no solo was generated."}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
