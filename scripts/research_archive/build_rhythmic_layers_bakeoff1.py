"""Build native/beat/quadrature evidence and an audit UI from frozen stems."""
from __future__ import annotations

import csv
import hashlib
import html
import json
import time
from pathlib import Path
from urllib.parse import quote

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/rhythmic_layers_bakeoff1"
MODEL = "MDX23C-DrumSep-aufr33-jarredou.ckpt"
SOURCES = ("kick", "bass", "hh", "ride", "crash", "snare", "toms")
TRACKS = [
    {"id":"deadly_valentine", "track":"Layton Giordani & Bart Skils - Deadly Valentine.mp3", "role":"clear_constant_kick",
     "master":"audio/newaudiosv3/Layton Giordani & Bart Skils - Deadly Valentine.mp3", "old":"Layton Giordani & Bart Skils - Deadly Valentine"},
    {"id":"neurotransmitter", "track":"Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3", "role":"breakdowns_kick_in_out",
     "master":"audio/newaudiosv3/Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3", "old":"Ruben Karapetyan - Neurotransmitter (Extended Mix)"},
    {"id":"lane8", "track":"lane_8__jyll___stay_still__a_little_while.mp3", "role":"dense_complex_layers",
     "master":"audio/audios4/lane_8__jyll___stay_still__a_little_while.mp3", "old":"lane_8_jyll_stay_still_a_little_while"},
]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def rel(path: Path) -> str:
    return str(path.relative_to(ROOT)).replace("\\", "/")


def stems_for(item: dict) -> dict[str, Path]:
    folder = OUT / "stems" / item["id"]
    result = {}
    for source in SOURCES:
        if source == "bass" and item["id"] != "lane8":
            result[source] = ROOT / "output/layer_drumsep_probe/stems" / f'{item["old"]}_(Bass)_htdemucs_ft.wav'
        elif source == "bass":
            result[source] = next(folder.glob("*_(Bass)_htdemucs_ft.flac"))
        else:
            result[source] = next(folder.glob(f"*_({source})_MDX23C-DrumSep-aufr33-jarredou.flac"))
    return result


def lattice(item: dict) -> np.ndarray:
    if item["id"] == "lane8":
        data = json.loads((ROOT / "output/layer_vocal_exp1/lattices/lane_8__jyll___stay_still__a_little_while.json").read_text(encoding="utf-8"))
        return np.asarray(data["beat_times"], dtype=float)
    path = ROOT / "output/layer_drumsep_probe/evidence" / f'{item["id"]}_per_beat.csv'
    with path.open(encoding="utf-8", newline="") as stream:
        return np.asarray([float(row["beat_time_seconds"]) for row in csv.DictReader(stream)], dtype=float)


def extract(path: Path) -> tuple[list[dict], dict]:
    audio, sr = sf.read(path, dtype="float32", always_2d=True)
    mono = np.mean(audio, axis=1)
    hop, n_fft = 2048, 4096
    power = np.abs(librosa.stft(mono, n_fft=n_fft, hop_length=hop)) ** 2
    rms = librosa.feature.rms(S=np.sqrt(power), frame_length=n_fft, hop_length=hop)[0]
    onset = librosa.onset.onset_strength(y=mono, sr=sr, hop_length=hop)
    n = min(power.shape[1], len(rms), len(onset))
    freq = librosa.fft_frequencies(sr=sr, n_fft=n_fft)
    low = np.sqrt(np.mean(power[(freq >= 30) & (freq <= 250), :n], axis=0))
    starts = np.arange(n) * hop / sr
    ends = np.minimum((np.arange(n) * hop + n_fft) / sr, len(mono) / sr)
    rows = [{"time_start":float(starts[i]), "time_end":float(ends[i]), "rms":float(rms[i]),
             "onset_strength":float(onset[i]), "lowband_energy":float(low[i])} for i in range(n)]
    total = float(np.sum(power[:, :n]))
    return rows, {"sample_rate":sr, "duration_seconds":len(mono)/sr, "lowband_fraction":float(np.sum(power[(freq>=30)&(freq<=250),:n])/(total+1e-12)),
                  "rms_median":float(np.median(rms[:n])), "rms_p95":float(np.percentile(rms[:n],95)),
                  "onset_median":float(np.median(onset[:n])), "onset_p95":float(np.percentile(onset[:n],95))}


def aggregate(rows: list[dict], starts: np.ndarray, ends: np.ndarray) -> list[dict]:
    centers = np.asarray([(r["time_start"] + r["time_end"])/2 for r in rows])
    output=[]
    for index,(start,end) in enumerate(zip(starts,ends)):
        use=(centers>=start)&(centers<end)
        chosen=[rows[i] for i in np.flatnonzero(use)]
        if not chosen: continue
        output.append({"index":index,"time_start":float(start),"time_end":float(end),
                       **{key:float(np.mean([r[key] for r in chosen])) for key in ("rms","onset_strength","lowband_energy")}})
    return output


def main() -> None:
    started=time.perf_counter(); (OUT/"evidence/native").mkdir(parents=True,exist_ok=True); (OUT/"evidence/beat").mkdir(parents=True,exist_ok=True); (OUT/"evidence/quadrature").mkdir(parents=True,exist_ok=True)
    reports=[]; html_sections=[]; frozen_files=[]
    for item in TRACKS:
        master=ROOT/item["master"]; master_hash=sha(master); beats=lattice(item); stems=stems_for(item); evidence={}; stats={}
        for source,path in stems.items():
            rows,desc=extract(path); evidence[source]=rows; stats[source]=desc
            native_path=OUT/"evidence/native"/f'{item["id"]}_{source}.jsonl'
            with native_path.open("w",encoding="utf-8") as out:
                for i,row in enumerate(rows):
                    out.write(json.dumps({"model_name":"htdemucs_ft" if source=="bass" else MODEL,"source_stem":source,"track_sha256":master_hash,**row,"raw_output_reference":f'{rel(path)}#frame={i}'},separators=(",",":"))+"\n")
            frozen_files.append(native_path)
            beat_ends=np.r_[((beats[:-1]+beats[1:])/2), beats[-1]+np.median(np.diff(beats))/2]
            beat_starts=np.r_[max(0,beats[0]-np.median(np.diff(beats))/2), beat_ends[:-1]]
            beat_rows=aggregate(rows,beat_starts,beat_ends)
            beat_path=OUT/"evidence/beat"/f'{item["id"]}_{source}.csv'
            with beat_path.open("w",encoding="utf-8",newline="") as out:
                w=csv.DictWriter(out,fieldnames=list(beat_rows[0]));w.writeheader();w.writerows(beat_rows)
            frozen_files.append(beat_path)
            qstarts=beat_starts[::32]; qends=np.asarray([beat_ends[min(i+31,len(beat_ends)-1)] for i in range(0,len(beats),32)])
            qrows=aggregate(rows,qstarts,qends)
            qpath=OUT/"evidence/quadrature"/f'{item["id"]}_{source}.csv'
            with qpath.open("w",encoding="utf-8",newline="") as out:
                w=csv.DictWriter(out,fieldnames=list(qrows[0]));w.writeheader();w.writerows(qrows)
            frozen_files.append(qpath)
        kick=np.asarray([x["rms"] for x in evidence["kick"]]); bass=np.asarray([x["rms"] for x in evidence["bass"]]); n=min(len(kick),len(bass))
        stats["cross_stem"]={"kick_bass_rms_correlation":float(np.corrcoef(kick[:n],bass[:n])[0,1])}
        reports.append({**item,"master_sha256":master_hash,"beat_count":len(beats),"stems":{k:rel(v) for k,v in stems.items()},"statistics":stats})
        duration=stats["kick"]["duration_seconds"]; curves=[]
        for source in SOURCES:
            rows=evidence[source]; step=max(1,len(rows)//1400); vals=np.asarray([r["rms"] for r in rows]); scale=max(float(np.percentile(vals,99)),1e-12)
            pts=" ".join(f'{100*r["time_start"]/duration:.4f},{100*(1-min(r["rms"]/scale,1)):.4f}' for r in rows[::step])
            stem_url="/"+quote(rel(stems[source]),safe="/")
            curves.append(f'<div class="layer"><h3>{source.upper()}</h3><audio controls preload="metadata" src="{stem_url}"></audio><svg class="curve" data-track="{item["id"]}" data-duration="{duration}" viewBox="0 0 100 100" preserveAspectRatio="none"><polyline points="{pts}"/></svg></div>')
        master_url="/"+quote(item["master"],safe="/")
        html_sections.append(f'<section><h2>{html.escape(item["track"])}</h2><p>{item["role"]} · Anchor V2 lattice: {len(beats)} beats</p><h3>MASTER</h3><audio class="master" data-track="{item["id"]}" controls preload="metadata" src="{master_url}"></audio>{"".join(curves)}</section>')
    summary={"experiment":"RHYTHMIC_LAYERS_BAKEOFF1","dataset":"DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT","tracks":reports,
             "models":{"drum_components":MODEL,"bass":"htdemucs_ft"},"semantics":"layer presence evidence; not Energy","runtime_analysis_seconds":time.perf_counter()-started}
    summary_path=OUT/"summary.json"; summary_path.write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n",encoding="utf-8"); frozen_files.append(summary_path)
    page=f'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Rhythmic Layers Bake-off 1</title><style>body{{margin:0;background:#11141a;color:#e8ebf1;font:14px system-ui}}main{{max-width:1100px;margin:auto;padding:24px}}section{{background:#1a1e26;border:1px solid #303642;border-radius:10px;padding:16px;margin:18px 0}}audio{{width:100%}}.layer{{margin:12px 0}}.layer h3{{margin-bottom:4px}}.curve{{width:100%;height:58px;background:#222732;cursor:crosshair}}polyline{{fill:none;stroke:#69d2e7;stroke-width:.5}}</style></head><body><main><h1>Rhythmic Layers Bake-off 1</h1><p>Evidence de presencia de capas; no es Energy, clasificación ni ground truth. Click en una curva para mover MASTER y el stem correspondiente.</p>{''.join(html_sections)}</main><script>const masters=Object.fromEntries([...document.querySelectorAll('.master')].map(x=>[x.dataset.track,x]));document.querySelectorAll('svg.curve').forEach(s=>s.addEventListener('click',e=>{{let r=s.getBoundingClientRect(),t=(e.clientX-r.left)/r.width*+s.dataset.duration,a=masters[s.dataset.track],stem=s.previousElementSibling;a.currentTime=t;stem.currentTime=t;a.play();stem.play()}}));</script></body></html>'''
    html_path=OUT/"rhythmic_layers_audit.html"; html_path.write_text(page,encoding="utf-8"); frozen_files.append(html_path)
    frozen_files.extend(sorted((OUT/"models").glob("*")))
    frozen_files.extend(sorted((OUT/"stems").rglob("*.*")))
    frozen_files.extend(sorted((OUT/"smoke").rglob("*.*")))
    frozen_files.extend([OUT/"README.md",OUT/"environment.txt",Path(__file__)])
    frozen_files=list(dict.fromkeys(p for p in frozen_files if p.is_file()))
    manifest={"status":"DEVELOPMENT_EVIDENCE_FROZEN_NOT_PRODUCTION","models":{"mdx23c":{"checkpoint":MODEL,"checkpoint_sha256":sha(OUT/"models"/MODEL),"config_sha256":sha(OUT/"models/config_drumsep_mdx23c.yaml"),"code_license":"python-audio-separator MIT; MDX23C implementation upstream MIT","weights_license":"UNKNOWN"},"htdemucs_ft":{"checkpoint_hashes":[sha(p) for p in sorted((ROOT/"output/layer_drumsep_probe/models").glob("*.th"))],"code_license":"MIT","weights_license":"UNKNOWN"}},"files":[{"path":rel(p),"sha256":sha(p),"bytes":p.stat().st_size} for p in frozen_files]}
    (OUT/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"tracks":len(reports),"native_files":len(TRACKS)*len(SOURCES),"files":len(frozen_files),"analysis_seconds":summary["runtime_analysis_seconds"]}))


if __name__ == "__main__": main()
