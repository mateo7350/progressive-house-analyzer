"""Frozen LF Clock V1 + Anchor V2 and Melodic SegNet inference for one V/M POC."""
from __future__ import annotations
import argparse, json, hashlib
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[2]

def sha(p: Path) -> str:
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1<<20), b''): h.update(b)
    return h.hexdigest()

def native(v):
    if isinstance(v, np.ndarray): return v.tolist()
    if isinstance(v, np.generic): return v.item()
    if isinstance(v, dict): return {k:native(x) for k,x in v.items()}
    if isinstance(v, (list,tuple)): return [native(x) for x in v]
    return v

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('audio',type=Path); ap.add_argument('out',type=Path); a=ap.parse_args()
    import sys; sys.path.insert(0,str(ROOT))
    from src.audio_loader import load_audio
    from src.beat_clock import build_frozen_lf_lattice
    from src.beat_anchor import refine_anchor
    from run_melody_poc1 import run_melodic_segnet
    a.out.mkdir(parents=True,exist_ok=True); raw=a.out/'raw'; raw.mkdir(exist_ok=True)
    audio,sr=load_audio(a.audio)
    clock=build_frozen_lf_lattice(audio,sr)
    clock=refine_anchor(a.audio,clock)
    if clock.get('anchor_method')!='beatthis_v2': raise RuntimeError('Anchor V2 unavailable: '+str(clock.get('anchor_v2_error')))
    (raw/'timing.json').write_text(json.dumps({'audio_sha256':sha(a.audio),'sample_rate':sr,'timing':native(clock)},indent=2),encoding='utf-8')
    run_melodic_segnet(a.audio,raw/'melody.npz')
    meta=json.loads((raw/'melody.json').read_text(encoding='utf-8')); meta['audio_sha256']=sha(a.audio); (raw/'melody.json').write_text(json.dumps(meta,indent=2),encoding='utf-8')
    print(json.dumps({'beat_count':clock['beat_count'],'bpm':clock['bpm'],'anchor_shift_seconds':clock['anchor_shift_seconds'],'melody':str(raw/'melody.npz')},indent=2))
if __name__=='__main__': main()
