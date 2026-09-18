"""Extract frozen Beat This downbeat evidence for the multi-track blind run."""
from __future__ import annotations

import csv, hashlib, json, platform, sys, time
from pathlib import Path
import importlib.metadata
import numpy as np
import torch
from beat_this.inference import Audio2Frames, CHECKPOINT_URL
from beat_this.preprocessing import load_audio

ROOT = Path(__file__).resolve().parents[2]
AUDIO_DIR = ROOT / "audio/newvalidation"
OUT = ROOT / "output/audio_clock_multitrack_blind"

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1048576), b""): h.update(b)
    return h.hexdigest()

def main():
    files=sorted([p for p in AUDIO_DIR.iterdir() if p.suffix.lower() in {".wav",".mp3"}], key=lambda p:p.name.lower())
    if len(files)!=5: raise RuntimeError(f"expected 5 audio files, found {len(files)}")
    model=Audio2Frames(checkpoint_path="final0", device="cpu", float16=False)
    checkpoint=Path(torch.hub.get_dir())/"checkpoints"/"beat_this-final0.ckpt"
    summaries=[]
    for audio in files:
        target=OUT/audio.stem; target.mkdir(parents=True, exist_ok=True)
        signal,sr=load_audio(str(audio.resolve())); started=time.perf_counter()
        _, logits_t=model(signal,sr); elapsed=time.perf_counter()-started
        logits=logits_t.cpu().numpy().astype(float); probs=torch.sigmoid(logits_t).cpu().numpy().astype(float)
        path=target/"beatthis_downbeat_frames.csv"
        with path.open("w",newline="",encoding="utf-8") as f:
            w=csv.writer(f); w.writerow(["timestamp","downbeat_logit","downbeat_probability"])
            w.writerows((f"{i/50:.9f}",f"{x:.9f}",f"{p:.9f}") for i,(x,p) in enumerate(zip(logits,probs)))
        item={"track":audio.name,"audio_sha256":sha(audio),"frames":len(logits),"inference_seconds":elapsed,"frames_sha256":sha(path)}
        (target/"beatthis_metadata.json").write_text(json.dumps({**item,"blind":True,"reference_data_read":False,"python":platform.python_version(),"python_executable":sys.executable,"beat_this_version":importlib.metadata.version("beat-this"),"torch_version":torch.__version__,"checkpoint_url":f"{CHECKPOINT_URL}/final0.ckpt","checkpoint_path":str(checkpoint),"checkpoint_sha256":sha(checkpoint),"frame_rate_hz":50.0},indent=2),encoding="utf-8")
        summaries.append(item); print(json.dumps(item))
    (OUT/"beatthis_blind_summary.json").write_text(json.dumps(summaries,indent=2),encoding="utf-8")
if __name__=="__main__": main()
