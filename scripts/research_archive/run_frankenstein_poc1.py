"""Isolated, resumable runners for Frankenstein POC 1 (development data only)."""
from __future__ import annotations

import argparse, csv, hashlib, json, os, platform, time
from pathlib import Path

import librosa
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "frankenstein_poc1"
MANIFEST = OUT / "manifest.json"
VOCAL_ROOT = ROOT / "output" / "layer_vocal_exp1"
CLAP_CKPT = OUT / "checkpoints" / "music_audioset_epoch_15_esc_90.14.pt"
CLAP_URL = "https://huggingface.co/lukewys/laion_clap/resolve/main/music_audioset_epoch_15_esc_90.14.pt"
MERT_ID = "m-a-p/MERT-v1-95M"

PROMPTS = {
    "vocal": ["music with clearly audible human singing", "music containing a human vocal performance", "a human voice singing in electronic music"],
    "instrumental": ["purely instrumental electronic music with no vocals", "instrumental dance music without a human voice", "electronic music in which no human voice is audible"],
    "groove": ["electronic dance music with a strong four-on-the-floor kick drum", "music driven by a steady dance pulse and kick", "electronic dance music with a driving rhythmic groove"],
    "bass": ["music dominated by a strong bass line", "electronic music with prominent low-frequency bass", "music with a powerful electronic bass groove"],
    "percussion": ["music with prominent drums and percussion", "electronic music driven by busy percussive sounds", "dance music with prominent percussion and hi-hats"],
    "pad": ["electronic music with sustained atmospheric synthesizer pads", "music with broad harmonic pad textures", "electronic music with sustained synthesizer chords"],
    "lead": ["electronic music with a prominent lead melody", "music featuring a clear melodic synthesizer lead", "electronic music with a foreground electronic melody"],
    "fx": ["electronic music with prominent risers impacts and sound effects", "music featuring transitional effects and sweeps", "electronic music with transition effects risers and impacts"],
    "intensity_1": ["very low intensity calm sparse electronic music"],
    "intensity_2": ["low intensity restrained electronic music"],
    "intensity_3": ["medium intensity electronic dance music"],
    "intensity_4": ["high intensity energetic electronic dance music"],
    "intensity_5": ["very high intensity peak-time electronic dance music"],
}

def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""): h.update(block)
    return h.hexdigest()

def dump(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

def slug(track: str) -> str: return Path(track).stem.replace("/", "_").replace("\\", "_")

def inventory():
    exp = json.loads((VOCAL_ROOT / "manifest.json").read_text(encoding="utf-8"))
    by_name = {t["track"]: t for t in exp["tracks"]}
    selected = json.loads(MANIFEST.read_text(encoding="utf-8"))["tracks"]
    names = [item["track"] if isinstance(item, dict) else item for item in selected]
    return [by_name[n] for n in names]

def windows(track):
    lattice_path = ROOT / track["lattice_path"]
    lattice = json.loads(lattice_path.read_text(encoding="utf-8"))
    beats = lattice["beat_times"]
    result = []
    for start in range(0, len(beats) - 31, 32):
        end = min(start + 32, len(beats))
        period = float(lattice["period_seconds"])
        result.append({"index": len(result), "start_beat": start, "end_beat": end,
                       "start_seconds": max(0.0, beats[start] - period / 2),
                       "end_seconds": beats[end - 1] + period / 2})
    return result, sha(lattice_path)

def audio_window(path: Path, start: float, end: float, sr: int):
    y, _ = librosa.load(path, sr=sr, mono=True, offset=start, duration=end-start)
    return np.asarray(y, dtype=np.float32)

def config_hash(model: str):
    cfg = {"model": model, "beats": 32, "phase": 0, "prompts": PROMPTS if model == "clap" else None,
           "pooling": "final_hidden_state_temporal_mean_l2" if model == "mert" else "upstream_embedding_l2"}
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()

def valid_cached(path, audio_sha, lattice_sha, cfg_sha, checkpoint):
    if not path.exists(): return False
    try: obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception: return False
    integrity = obj.get("integrity", {})
    return integrity == {"audio_sha256": audio_sha, "lattice_sha256": lattice_sha,
                         "config_sha256": cfg_sha, "checkpoint": checkpoint}

def run_clap(smoke=False):
    import torch, laion_clap
    if not CLAP_CKPT.exists():
        from huggingface_hub import hf_hub_download
        downloaded = Path(hf_hub_download("lukewys/laion_clap", CLAP_CKPT.name,
                                          local_dir=CLAP_CKPT.parent))
        if downloaded != CLAP_CKPT: raise RuntimeError(downloaded)
    checkpoint = f"{CLAP_CKPT.name}:{sha(CLAP_CKPT)}"
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = laion_clap.CLAP_Module(enable_fusion=False, amodel="HTSAT-base", device=device)
    model.load_ckpt(str(CLAP_CKPT), verbose=False)
    flat = [p for group in PROMPTS.values() for p in group]
    text = np.asarray(model.get_text_embedding(flat, use_tensor=False), dtype=np.float32)
    text /= np.linalg.norm(text, axis=1, keepdims=True).clip(1e-12)
    offsets = {}; k=0
    for concept, ps in PROMPTS.items(): offsets[concept] = (k, k+len(ps)); k += len(ps)
    cfg_sha = config_hash("clap")
    started=time.perf_counter(); records=[]
    for ti, track in enumerate(inventory()):
        ws, lattice_sha = windows(track); ws = ws[:1] if smoke else ws
        target=OUT/"per_track"/f"clap_{slug(track['track'])}.json"
        integrity={"audio_sha256": track["audio_sha256"], "lattice_sha256": lattice_sha,
                   "config_sha256": cfg_sha, "checkpoint": checkpoint}
        if not smoke and valid_cached(target, track["audio_sha256"], lattice_sha, cfg_sha, checkpoint):
            records.append(json.loads(target.read_text(encoding="utf-8"))); continue
        rows=[]
        for w in ws:
            y=audio_window(ROOT/track["path"],w["start_seconds"],w["end_seconds"],48000)
            emb=np.asarray(model.get_audio_embedding_from_data([y],use_tensor=False)[0],dtype=np.float32)
            emb/=max(np.linalg.norm(emb),1e-12); sims=text@emb
            concepts={}
            for name,(a,b) in offsets.items(): concepts[name]={"prompt_cosines":sims[a:b].tolist(),"mean_cosine":float(np.mean(sims[a:b]))}
            rows.append({**w,"similarities":concepts,"embedding":emb.tolist()})
        obj={"track":track["track"],"integrity":integrity,"windows":rows}
        if not smoke: dump(target,obj)
        records.append(obj)
        if smoke: break
    if not smoke: dump(OUT/"clap_results.json",{"model":"LAION CLAP HTSAT-base non-fusion","checkpoint":checkpoint,"tracks":records})
    return {"model":"clap","smoke":smoke,"seconds":time.perf_counter()-started,"device":device,"windows":sum(len(r["windows"]) for r in records),"checkpoint":checkpoint}

def run_mert(smoke=False):
    import torch
    from transformers import AutoModel, AutoFeatureExtractor
    device="cuda" if torch.cuda.is_available() else "cpu"
    extractor=AutoFeatureExtractor.from_pretrained(MERT_ID,trust_remote_code=True)
    model=AutoModel.from_pretrained(MERT_ID,trust_remote_code=True).to(device).eval()
    revision=getattr(model.config,"_commit_hash",None) or "hub-main-unreported"
    checkpoint=f"{MERT_ID}@{revision}"
    sr=int(extractor.sampling_rate); cfg_sha=config_hash("mert")
    started=time.perf_counter(); records=[]
    for track in inventory():
        ws,lattice_sha=windows(track); ws=ws[:1] if smoke else ws
        target=OUT/"per_track"/f"mert_{slug(track['track'])}.json"
        integrity={"audio_sha256":track["audio_sha256"],"lattice_sha256":lattice_sha,"config_sha256":cfg_sha,"checkpoint":checkpoint}
        if not smoke and valid_cached(target,track["audio_sha256"],lattice_sha,cfg_sha,checkpoint):
            records.append(json.loads(target.read_text(encoding="utf-8"))); continue
        embs=[]; rows=[]
        for w in ws:
            y=audio_window(ROOT/track["path"],w["start_seconds"],w["end_seconds"],sr)
            inp=extractor(y,sampling_rate=sr,return_tensors="pt"); inp={k:v.to(device) for k,v in inp.items()}
            with torch.inference_mode(): hidden=model(**inp).last_hidden_state
            emb=hidden.mean(dim=1)[0].float().cpu().numpy(); emb/=max(np.linalg.norm(emb),1e-12)
            embs.append(emb); rows.append({**w,"embedding":emb.tolist()})
        matrix=np.stack(embs); ssm=matrix@matrix.T
        distances=[None]+[float(1-matrix[i]@matrix[i-1]) for i in range(1,len(matrix))]
        for row,d in zip(rows,distances): row["consecutive_cosine_distance"]=d
        pca=[]
        if len(matrix)>=2:
            from sklearn.decomposition import PCA
            pca=PCA(n_components=2).fit_transform(matrix).tolist()
            for row,xy in zip(rows,pca): row["pca_2d"]=xy
        obj={"track":track["track"],"integrity":integrity,"windows":rows,"self_similarity":ssm.tolist()}
        if not smoke: dump(target,obj)
        records.append(obj)
        if smoke: break
    if not smoke: dump(OUT/"mert_results.json",{"model":MERT_ID,"checkpoint":checkpoint,"tracks":records})
    return {"model":"mert","smoke":smoke,"seconds":time.perf_counter()-started,"device":device,"windows":sum(len(r["windows"]) for r in records),"checkpoint":checkpoint}

def compare():
    clap=json.loads((OUT/"clap_results.json").read_text(encoding="utf-8")); mert=json.loads((OUT/"mert_results.json").read_text(encoding="utf-8"))
    mtracks={t["track"]:t for t in mert["tracks"]}; rows=[]
    for ct in clap["tracks"]:
        evidence=VOCAL_ROOT/"evidence"/f"{slug(ct['track'])}_per_beat.csv"
        with evidence.open(encoding="utf-8-sig",newline="") as f: beats=list(csv.DictReader(f))
        mt=mtracks[ct["track"]]
        for cw,mw in zip(ct["windows"],mt["windows"]):
            cells=beats[cw["start_beat"]:cw["end_beat"]]
            row={"track":ct["track"],"quadrature_index":cw["index"],"start_beat":cw["start_beat"],"end_beat":cw["end_beat"],
                 "clap_vocal_mean_cosine":cw["similarities"]["vocal"]["mean_cosine"],
                 "mert_consecutive_cosine_distance":mw["consecutive_cosine_distance"]}
            for concept, values in cw["similarities"].items():
                row[f"clap_{concept}_mean_cosine"] = values["mean_cosine"]
            for col in ("vocal_rms_dbfs","vocal_to_mixture_db","vocal_to_instrumental_db"):
                vals=np.array([float(x[col]) for x in cells]); row[f"bs_{col}_mean"]=float(np.mean(vals)); row[f"bs_{col}_p95"]=float(np.percentile(vals,95))
            rows.append(row)
    with (OUT/"comparison.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

def main():
    p=argparse.ArgumentParser(); p.add_argument("mode",choices=["clap","mert","compare"]); p.add_argument("--smoke",action="store_true"); a=p.parse_args()
    result=compare() if a.mode=="compare" else (run_clap(a.smoke) if a.mode=="clap" else run_mert(a.smoke))
    if result: print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__": main()
