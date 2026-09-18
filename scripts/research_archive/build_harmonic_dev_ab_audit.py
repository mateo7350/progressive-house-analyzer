"""Build fixed DEV A/B clips from frozen normalized master and component."""
from __future__ import annotations

import json
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
POC = ROOT / "output" / "harmonic_global_threshold_poc_v1"
OUT = POC / "dev_ab_audio"


def main() -> None:
    meta = json.loads((POC / "metadata.json").read_text(encoding="utf-8"))
    tracks = {x["track"]: x for x in meta["track_normalization"]}
    samples = meta["dev_samples"]
    OUT.mkdir(parents=True, exist_ok=True)
    cache = {}
    manifest = []
    issues = []
    for sample in samples:
        track_info = tracks[sample["track"]]
        track_id = sample["track_id"]
        if track_id not in cache:
            source_evidence = json.loads((POC / "tracks" / track_id / "evidence.json").read_text(encoding="utf-8"))
            master, sr = librosa.load(source_evidence["audio"], sr=None, mono=True)
            component, component_sr = sf.read(POC / "tracks" / track_id / "MID_HIGH_HARMONIC_SOLO_LUFS23.wav", dtype="float32")
            if sr != component_sr or len(master) != len(component):
                raise ValueError(f"Sample alignment failure for {track_id}: master {len(master)}@{sr}, component {len(component)}@{component_sr}")
            normalized_master = master.astype(np.float32) * float(track_info["gain_linear"])
            cache[track_id] = (normalized_master, component.astype(np.float32), sr)
        master, component, sr = cache[track_id]
        start_frame = int(round(sample["start_seconds"] * sr))
        end_frame = int(round(sample["end_seconds"] * sr))
        a = master[start_frame:end_frame]
        c = component[start_frame:end_frame]
        b = a - c
        if len(a) != len(c) or len(a) == 0:
            raise ValueError(f"Clip alignment failure for sample {sample['selection_order']}")
        label = f"sample_{sample['selection_order']:02d}"
        a_file = OUT / f"{label}_A_MASTER.wav"
        b_file = OUT / f"{label}_B_COMPONENT_REMOVED.wav"
        # Float WAV preserves exact A/B samples even if values exceed PCM range.
        sf.write(a_file, a, sr, subtype="FLOAT")
        sf.write(b_file, b, sr, subtype="FLOAT")
        max_a, max_b = float(np.max(np.abs(a))), float(np.max(np.abs(b)))
        if max_a > 1 or max_b > 1:
            issues.append({"sample": label, "peak_A": max_a, "peak_B": max_b, "action": "preserved float WAV; no limiter or rescale applied"})
        manifest.append({"selection_order": sample["selection_order"], "track": sample["track"], "track_id": track_id,
                         "quadrature": sample["quadrature"], "start_seconds": sample["start_seconds"], "end_seconds": sample["end_seconds"],
                         "E_q_db": sample["E_q_db"], "global_rank_ascending": sample["global_rank_ascending"],
                         "audio_A": f"dev_ab_audio/{a_file.name}", "audio_B": f"dev_ab_audio/{b_file.name}", "sample_rate": sr,
                         "frames": len(a), "peak_A": max_a, "peak_B": max_b})
    (POC / "dev_ab_manifest.json").write_text(json.dumps({"samples": manifest, "issues": issues, "A": "normalized mono analysis master", "B": "A - frozen normalized MID_HIGH_HARMONIC_COMPONENT"}, indent=2), encoding="utf-8")
    # Deliberately omit E_q/rank from page payload; provenance remains in manifest.
    page_samples = [{k: x[k] for k in ("selection_order", "track", "quadrature", "start_seconds", "end_seconds", "audio_A", "audio_B")} for x in manifest]
    payload = json.dumps(page_samples, separators=(",", ":"))
    html = f'''<!doctype html><html lang="en"><meta charset="utf-8"><title>Harmonic DEV — A/B perceptual contribution</title><style>body{{font:16px system-ui;max-width:820px;margin:32px;background:#10131a;color:#eef3fb}}button{{padding:9px 14px;margin:4px;border:1px solid #50617b;border-radius:5px;background:#26334b;color:#fff;cursor:pointer}}button.active,button.sel{{background:#287153}}#meta{{color:#b4c2d4;margin:14px 0}}#question{{font-size:20px;padding:16px;background:#192434;border-left:3px solid #77d4ef;margin:14px 0}}#status{{color:#b8c8da}}audio{{width:100%}}</style><body><h1>Harmonic DEV — A/B perceptual contribution</h1><p>Alterná A/B en la misma posición. No identifiques instrumentos, acordes, pads, melodías ni roles.</p><div id="meta"></div><audio id="audio" controls preload="metadata"></audio><div><button id="A" class="active">A — MASTER</button><button id="B">B — COMPONENT REMOVED</button></div><div id="question">¿Al quitar este componente falta una parte musical claramente perceptible durante una parte importante del fragmento?</div><button id="yes">SÍ</button><button id="no">NO</button><button id="prev">◀ Anterior</button><button id="next">Siguiente ▶</button><button id="export">EXPORTAR RESPUESTAS JSON</button><div id="status"></div><script>const S={payload},key='pha_harmonic_dev_ab_v1',a=document.querySelector('#audio');let i=0,mode='A',answers=JSON.parse(localStorage.getItem(key)||'{{}}');function render(){{let x=S[i];document.querySelector('#meta').textContent='Muestra '+(i+1)+' / '+S.length+' — '+x.track+' — Q'+String(x.quadrature).padStart(2,'0');a.src=x['audio_'+mode];a.load();['A','B'].forEach(k=>document.querySelector('#'+k).classList.toggle('active',mode===k));['yes','no'].forEach(k=>document.querySelector('#'+k).classList.toggle('sel',answers[x.selection_order]===k));document.querySelector('#status').textContent=answers[x.selection_order]?'Respuesta guardada localmente.':'Sin respuesta.'}}function switchMode(m){{let t=a.currentTime,was=!a.paused;mode=m;a.src=S[i]['audio_'+mode];a.addEventListener('loadedmetadata',()=>{{a.currentTime=t;if(was)a.play()}},{{once:true}});a.load();['A','B'].forEach(k=>document.querySelector('#'+k).classList.toggle('active',mode===k))}}function answer(v){{answers[S[i].selection_order]=v;localStorage.setItem(key,JSON.stringify(answers));render()}}document.querySelector('#A').onclick=()=>switchMode('A');document.querySelector('#B').onclick=()=>switchMode('B');document.querySelector('#yes').onclick=()=>answer('yes');document.querySelector('#no').onclick=()=>answer('no');document.querySelector('#prev').onclick=()=>{{i=(i+S.length-1)%S.length;mode='A';render()}};document.querySelector('#next').onclick=()=>{{i=(i+1)%S.length;mode='A';render()}};document.querySelector('#export').onclick=()=>{{let out=S.map(x=>({{...x,human_answer:answers[x.selection_order]||null}}));let url=URL.createObjectURL(new Blob([JSON.stringify(out,null,2)],{{type:'application/json'}}));let l=document.createElement('a');l.href=url;l.download='harmonic_dev_ab_responses.json';l.click();URL.revokeObjectURL(url)}};render();</script></body></html>'''
    (POC / "dev_ab.html").write_text(html, encoding="utf-8")
    report = f"""# Harmonic DEV A/B perceptual contribution audit

The 12 frozen DEV quadratures were reused unchanged. A is the mono analysis master after the exact pre-HPSS constant LUFS gain used for E_q. B is sample-exact `A - MID_HIGH_HARMONIC_COMPONENT`, using the same normalized >=150 Hz HPSS harmonic component. Neither A nor B is independently normalized, limited, compressed, equalized, or post-matched. Float WAV prevents PCM clipping; any peak above 1.0 is listed in `dev_ab_manifest.json`.

No labels were analyzed and no threshold was calculated. E_q and rank remain only in the manifest, not in the listening UI.
"""
    (POC / "dev_ab_report.md").write_text(report, encoding="utf-8")


if __name__ == "__main__":
    main()
