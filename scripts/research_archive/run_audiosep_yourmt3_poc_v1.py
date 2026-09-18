"""Frozen AudioSep-Hive source/timbre -> YourMT3+ research POC V1.

No role classifier is built here.  AudioSep is queried only with the four
pre-registered source/timbre words and the winner is selected before YourMT3.
"""
from __future__ import annotations

import csv, json, os, sys, time
from collections import Counter
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
import torch
import torchaudio
from huggingface_hub import hf_hub_download

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "audiosep_yourmt3_poc_v1"
HIVE = ROOT / "output" / "audiosep_hive_pad_poc" / "vendor" / "Hive"
OLD = ROOT / "output" / "yourmt3_event_features_poc_v1"
QUERIES = ["synthesizer", "piano", "strings", "guitar"]
ITEMS = [
 {"id":"deadly","track":"Deadly Valentine","start":74.462,"end":94.462,"master":OLD/"inputs/deadly_master.wav","other":OLD/"inputs/deadly_stem.wav","drums":ROOT/"output/layer_drumsep_probe/stems/Layton Giordani & Bart Skils - Deadly Valentine_(Drums)_htdemucs_ft.wav"},
 {"id":"neuro","track":"Neurotransmitter","start":156.59506692460863,"end":172.2048388857588,"master":OLD/"inputs/neuro_master.wav","other":OLD/"inputs/neuro_stem.wav","drums":ROOT/"output/layer_drumsep_probe/stems/Ruben Karapetyan - Neurotransmitter (Extended Mix)_(Drums)_htdemucs_ft.wav"},
 {"id":"lane8","track":"Lane 8 / A Little While","start":153.669,"end":173.669,"master":OLD/"inputs/lane8_master.wav","other":OLD/"inputs/lane8_stem.wav","drums":ROOT/"output/rhythmic_layers_bakeoff1/stems/lane8/lane_8_jyll_stay_still_a_little_while_(Drums)_htdemucs_ft.flac"},
]

def rms(x): return float(np.sqrt(np.mean(np.square(x), dtype=np.float64))) if len(x) else 0.0
def norm(vals):
    lo, hi = min(vals), max(vals)
    return [0.5]*len(vals) if hi == lo else [(x-lo)/(hi-lo) for x in vals]
def env_corr(a,b):
    n=min(len(a),len(b)); a,b=a[:n],b[:n]
    ea=librosa.feature.rms(y=a, frame_length=3200, hop_length=1600)[0]
    eb=librosa.feature.rms(y=b, frame_length=3200, hop_length=1600)[0]
    return float(np.corrcoef(ea,eb)[0,1]) if len(ea)>1 and np.std(ea)>0 and np.std(eb)>0 else 0.0
def crop_audio(path,start,duration):
    x,sr=sf.read(path,start=round(start*sf.info(path).samplerate),frames=round(duration*sf.info(path).samplerate),always_2d=True)
    return librosa.resample(np.mean(x,axis=1).astype(np.float32),orig_sr=sr,target_sr=32000)
def write_csv(name, rows):
    with (OUT/name).open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]) if rows else []);w.writeheader();w.writerows(rows)

def load_audiosep():
    sys.path.insert(0,str(HIVE/"models/audiosep"))
    from models.clap_encoder import CLAP_Encoder
    from utils import load_ss_model, parse_yaml
    # Offline mode is set by the caller: this must resolve from the already
    # validated local cache and cannot download a different checkpoint.
    # The already-validated official checkpoint snapshot is AlayaLab/AudioSep-hive.
    # Hive's wrapper uses the same three filenames under an older repo identifier.
    clap=hf_hub_download("AlayaLab/AudioSep-hive","music_speech_audioset_epoch_15_esc_89.98.pt")
    cfg=hf_hub_download("AlayaLab/AudioSep-hive","config.yaml")
    ckpt=hf_hub_download("AlayaLab/AudioSep-hive","audiosep_hive.ckpt")
    enc=CLAP_Encoder(pretrained_path=clap).eval()
    model=load_ss_model(configs=parse_yaml(cfg),checkpoint_path=ckpt,query_encoder=enc).to("cuda").eval()
    return model,{"audiosep_checkpoint":ckpt,"clap_checkpoint":clap,"config":cfg}

def audiosep(model, master, query, output):
    mix,_=librosa.load(str(master),sr=32000,mono=True); started=time.perf_counter()
    with torch.no_grad():
        condition=model.query_encoder.get_query_embed(modality="text",text=[query],device=torch.device("cuda"))
        inp={"mixture":torch.tensor(mix)[None,None,:].to("cuda"),"condition":condition}
        y=model.ss_model.chunk_inference(inp).squeeze() if len(mix)>320000 else model.ss_model(inp)["waveform"].squeeze()
        if isinstance(y, torch.Tensor): y=y.detach().cpu().numpy()
    y=np.asarray(y[:len(mix)],dtype=np.float32); torchaudio.save(str(output),torch.from_numpy(y)[None],32000)
    return y,mix,time.perf_counter()-started

def main():
    OUT.mkdir(parents=True,exist_ok=True); (OUT/"candidates").mkdir(exist_ok=True)
    saved=OUT/"candidate_scores.csv"
    if saved.exists() and len(list(csv.DictReader(saved.open(encoding="utf-8")))) == 12:
        scores=list(csv.DictReader(saved.open(encoding="utf-8")))
        for r in scores:
            for k in ("rms","rms_relative_master","peak","spectral_centroid_hz","duration_s","inference_s","drum_envelope_correlation","peak_allocated_gib","energy_norm","drum_contamination_norm","selection_score"): r[k]=float(r[k])
            r["selected"]=r["selected"].lower()=="true"
        selected={item["id"]:next(r for r in scores if r["track_id"]==item["id"] and r["selected"]) for item in ITEMS}
        model_info={"audiosep_checkpoint":"reused cached candidate generation (see prior AudioSep run)","clap_checkpoint":"reused cached candidate generation","config":"reused cached candidate generation"}
    else:
        model, model_info=load_audiosep(); scores=[]; selected={}
        for item in ITEMS:
            drum=crop_audio(item["drums"],item["start"],item["end"]-item["start"])
            pending=[]
            for q in QUERIES:
                path=OUT/"candidates"/f'{item["id"]}_{q}.wav'
                torch.cuda.reset_peak_memory_stats(); y,mix,secs=audiosep(model,item["master"],q,path)
                pending.append({"track_id":item["id"],"track":item["track"],"query":q,"candidate_path":str(path.relative_to(OUT)).replace("\\\\","/"),"rms":rms(y),"rms_relative_master":rms(y)/rms(mix) if rms(mix) else 0.0,"peak":float(np.max(np.abs(y))),"spectral_centroid_hz":float(np.mean(librosa.feature.spectral_centroid(y=y,sr=32000))),"duration_s":len(y)/32000,"inference_s":secs,"drum_envelope_correlation":env_corr(y,drum),"peak_allocated_gib":round(torch.cuda.max_memory_allocated()/1024**3,3)})
            e=norm([x["rms_relative_master"] for x in pending]); d=norm([x["drum_envelope_correlation"] for x in pending])
            for r,en,dn in zip(pending,e,d): r.update({"energy_norm":en,"drum_contamination_norm":dn,"selection_score":en-dn})
            winner=max(pending,key=lambda r:r["selection_score"]); winner["selected"]=True
            for r in pending: r.setdefault("selected",False)
            selected[item["id"]]=winner; scores+=pending
        write_csv("candidate_scores.csv",scores)
    # Import the same previous POC implementation only after AudioSep selection.
    sys.path.insert(0,str(ROOT/"scripts")); import run_yourmt3_event_features_poc_v1 as mt3
    if mt3.sha256(mt3.CHECKPOINT)!=mt3.EXPECTED_SHA: raise RuntimeError("YourMT3 checkpoint hash mismatch")
    expected=mt3.SOURCE/"amt/logs/2024/mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops/checkpoints/last.ckpt"
    if not expected.exists(): expected.parent.mkdir(parents=True,exist_ok=True); os.link(mt3.CHECKPOINT,expected)
    # AudioSep also exposes a top-level ``utils`` module.  Clear that imported
    # namespace so the already validated YourMT3 ``utils`` package is loaded.
    for key in list(sys.modules):
        if key == "utils" or key.startswith("utils."): del sys.modules[key]
    sys.path[:0]=[str(mt3.SOURCE),str(mt3.SOURCE/"amt/src")]; os.chdir(mt3.SOURCE)
    from model_helper import load_model_checkpoint
    args=["mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops@last.ckpt","-p","2024","-tk","mc13_full_plus_256","-dec","multi-t5","-nl","26","-enc","perceiver-tf","-sqr","1","-ff","moe","-wf","4","-nmoe","8","-kmoe","2","-act","silu","-epe","rope","-rp","1","-ac","spec","-hop","300","-atc","1","-pr","16"]
    mt3.OUTPUT=OUT; model2=load_model_checkpoint(args=args,device="cpu").to("cuda"); os.chdir(OUT)
    old_features=list(csv.DictReader((OLD/"features.csv").open(encoding="utf-8"))); old_events=list(csv.DictReader((OLD/"note_events.csv").open(encoding="utf-8")))
    rows=[]; events_rows=[]; distributions=[]; all_events={}
    for item in ITEMS:
        dur=item["end"]-item["start"]
        # Reuse frozen Other results, no re-inference.
        old=[r for r in old_features if r["track_id"]==item["id"] and r["source"]=="STEM"][0]
        base={k:old[k] for k in old}; base["source"]="OTHER"; base["selected_query"]=""; rows.append(base)
        ev=[]
        for r in old_events:
            if r["track_id"]==item["id"] and r["source"]=="STEM":
                x={"track_id":item["id"],"track":item["track"],"source":"OTHER","selected_query":"",**{k:r[k] for k in ("instrument_program","instrument_family","pitch","onset","offset","duration","velocity","confidence","is_drum")}};events_rows.append(x);ev.append({"program":int(r["instrument_program"]),"pitch":int(r["pitch"]),"onset":float(r["onset"]),"offset":float(r["offset"]),"duration":float(r["duration"]),"velocity":int(r["velocity"]),"is_drum":r["is_drum"].lower()=="true"})
        all_events[(item["id"],"OTHER")]=ev
        cand=OUT/selected[item["id"]]["candidate_path"]
        midi=mt3.transcribe_batch_one(model2,cand,f'{item["id"]}_audiosep')
        ev=mt3.parse_midi(midi); all_events[(item["id"],"AUDIOSEP")]=ev
        rows.append({"track_id":item["id"],"track":item["track"],"source":"AUDIOSEP","selected_query":selected[item["id"]]["query"],"interval_start":item["start"],"interval_end":item["end"],"duration_s":dur,**mt3.summarize(ev,dur)})
        for e in ev: events_rows.append({"track_id":item["id"],"track":item["track"],"source":"AUDIOSEP","selected_query":selected[item["id"]]["query"],"instrument_program":e["program"],"instrument_family":mt3.family(e["program"],e["is_drum"]),"pitch":e["pitch"],"onset":e["onset"],"offset":e["offset"],"duration":e["duration"],"velocity":e["velocity"],"confidence":"","is_drum":e["is_drum"]})
    for row in rows:
        ev=all_events[(row["track_id"],row["source"])]; counts=Counter(mt3.family(e["program"],e["is_drum"]) for e in ev)
        for fam in ["Synth Lead","Synth Pad","Piano/Keys","Strings","Bass","Guitar","Singing","Drums","Other"]: distributions.append({"track_id":row["track_id"],"track":row["track"],"source":row["source"],"instrument_family":fam,"event_count":counts[fam],"event_ratio":counts[fam]/len(ev) if ev else 0})
    write_csv("features.csv",rows);write_csv("note_events.csv",events_rows);write_csv("instrument_distribution.csv",distributions)
    make_audit(rows,all_events,selected)
    (OUT/"runtime.json").write_text(json.dumps({**model_info,"queries":QUERIES,"audiosep_device":torch.cuda.get_device_name(0),"yourmt3_checkpoint":str(mt3.CHECKPOINT),"yourmt3_sha256":mt3.EXPECTED_SHA},indent=2),encoding="utf-8")
    make_report(rows,selected)

def make_report(rows,selected):
    lines=["# AudioSep-Hive source/timbre → YourMT3+ POC V1","","Research-only. The frozen AudioSep queries are source/timbre words, not functional roles.","","## Pre-YourMT3 candidate selection","","Energy is candidate RMS / master RMS. Drum contamination is Pearson correlation of 100 ms RMS envelopes (50 ms hop) with the pre-existing full-track DrumSep stem. Both are min-max normalized only among the four frozen queries within each track; selection = normalized energy − normalized contamination. This is source/timbre selection, not a PAD score.",""]
    for item in ITEMS:
        x=selected[item["id"]]; lines.append(f'- {item["track"]}: `{x["query"]}` (score {x["selection_score"]:.3f}; drum envelope correlation {x["drum_envelope_correlation"]:.3f})')
    lines += ["","## YourMT3+ comparison","","`Other` is the frozen existing htdemucs_ft residual from the preceding POC. `AUDIOSEP` is exactly the selected candidate. YourMT3 uses the same verified checkpoint/preprocessing/decoding; no note confidence is produced. `features.csv`, `note_events.csv`, and `instrument_distribution.csv` are descriptive only.","","Drum predictions and envelope correlation are controls: rhythmic pulse can remain in a candidate and may not mean a distinct musical source."]
    (OUT/"report.md").write_text("\n".join(lines)+"\n",encoding="utf-8")

def make_audit(rows,all_events,selected):
    import run_yourmt3_event_features_poc_v1 as mt3
    cards=[]
    for item in ITEMS:
        tid=item["id"]; a=[r for r in rows if r["track_id"]==tid]; other=[r for r in a if r["source"]=="OTHER"][0]; cand=[r for r in a if r["source"]=="AUDIOSEP"][0]; sel=selected[tid]
        table=lambda r:''.join(f'<tr><td>{k}</td><td>{v}</td></tr>' for k,v in r.items() if k not in {"track_id","track","source","selected_query","interval_start","interval_end","duration_s"})
        score_list=' | '.join(f'{r["query"]}: E={float(r["rms_relative_master"]):.3f}, D={float(r["drum_envelope_correlation"]):.3f}, score={float(r["selection_score"]):.3f}' for r in csv.DictReader((OUT/"candidate_scores.csv").open(encoding="utf-8")) if r["track_id"]==tid)
        cards.append(f'''<section class="card"><h2>{item["track"]}</h2><p>{item["start"]:.3f}–{item["end"]:.3f} s · selected query: <b>{sel["query"]}</b></p><p class="scores">RMS rel master {sel["rms_relative_master"]:.4f}; drum envelope corr {sel["drum_envelope_correlation"]:.3f}; selection score {sel["selection_score"]:.3f}<br>All frozen candidates — {score_list}</p><div class="aud"><label>MASTER<audio controls src="../yourmt3_event_features_poc_v1/inputs/{tid}_master.wav"></audio></label><label>OTHER<audio controls src="../yourmt3_event_features_poc_v1/inputs/{tid}_stem.wav"></audio></label><label>AUDIOSEP selected<audio controls src="{sel["candidate_path"]}"></audio></label></div><h3>Other piano roll</h3>{mt3.render_pianoroll(all_events[(tid,"OTHER")],float(other["duration_s"]))}<h3>AudioSep piano roll</h3>{mt3.render_pianoroll(all_events[(tid,"AUDIOSEP")],float(cand["duration_s"]))}<div class="tables"><table><caption>Other</caption>{table(other)}</table><table><caption>AudioSep</caption>{table(cand)}</table></div><p class="question">¿El candidate de AudioSep deja más aislado un instrumento/capa musical concreta que Other?<br><button onclick="save('{tid}','isolation','SI')">SÍ</button><button onclick="save('{tid}','isolation','NO')">NO</button><button onclick="save('{tid}','isolation','NO SEGURO')">NO ESTOY SEGURO</button></p><p class="question">¿Los eventos parecen seguir de forma más limpia lo que suena?<br><button onclick="save('{tid}','events','SI')">SÍ</button><button onclick="save('{tid}','events','NO')">NO</button><button onclick="save('{tid}','events','NO SEGURO')">NO ESTOY SEGURO</button><span id="{tid}"></span></p></section>''')
    html='''<!doctype html><meta charset="utf-8"><title>AudioSep → YourMT3 audit</title><style>body{font:15px system-ui;background:#101316;color:#e8eded;margin:24px}.card{background:#1b2124;border:1px solid #354247;border-radius:8px;padding:14px;margin:16px 0}.aud,.tables{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}.tables{grid-template-columns:repeat(2,1fr)}audio{width:100%;display:block;margin-top:4px}.roll{height:120px;position:relative;background:#0b1012;border:1px solid #405057}.roll i{height:4px;position:absolute;border-radius:2px}table{width:100%;border-collapse:collapse;font-size:12px}td,caption{padding:3px;border-bottom:1px solid #313d41;text-align:left}.scores{color:#b8cfdd}.question{padding:10px;background:#111719}button{margin:5px;padding:6px 10px}@media(max-width:800px){.aud,.tables{grid-template-columns:1fr}}</style><h1>AudioSep-Hive source/timbre → YourMT3+ audit</h1><p>Research-only comparison. Candidate query is a pre-selected source/timbre word; no role claim is made. Piano-roll colors: teal tonal, orange drums.</p><button onclick="download()">Export JSON</button>'''+''.join(cards)+'''<script>const K='audiosep_yourmt3_poc_v1_human';let d=JSON.parse(localStorage.getItem(K)||'{}');function save(t,q,a){d[t]=d[t]||{};d[t][q]=a;localStorage.setItem(K,JSON.stringify(d));document.getElementById(t).textContent=' Guardado: '+JSON.stringify(d[t])}function download(){let b=new Blob([JSON.stringify(d,null,2)],{type:'application/json'}),a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='audiosep_yourmt3_human_audit.json';a.click()}</script>'''
    (OUT/"audit.html").write_text(html,encoding="utf-8")

if __name__ == "__main__": main()
