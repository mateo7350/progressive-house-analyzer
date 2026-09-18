"""Frozen keums/SingingVoiceDetection raw scores for one V/M POC input."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''):h.update(b)
 return h.hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('audio',type=Path);ap.add_argument('out',type=Path);a=ap.parse_args()
 import sys;sys.path.insert(0,str(ROOT))
 from run_vocal_specialist_keums import build_model,features,predict_feature,MODEL_NAME,WEIGHTS,MEAN,STD,SAMPLE_RATE,N_FFT,HOP,N_MELS,CONTEXT,STRIDE
 a.out.mkdir(parents=True,exist_ok=True); model=build_model(); rows=predict_feature(model,features(a.audio))
 obj={'audio_sha256':sha(a.audio),'model_name':MODEL_NAME,'checkpoint_sha256':sha(WEIGHTS),'config':{'sample_rate':SAMPLE_RATE,'n_fft':N_FFT,'hop':HOP,'n_mels':N_MELS,'context':CONTEXT,'stride':STRIDE},'native':rows}
 (a.out/'vocal.json').write_text(json.dumps(obj,indent=2),encoding='utf-8');print(json.dumps({'frames':len(rows),'mean_score':sum(x['vocal_score'] for x in rows)/len(rows)}))
if __name__=='__main__':main()
