"""Bounded application of frozen layer components, never compatibility research."""
import argparse
import ast
import csv
import hashlib
import json
import sys
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "research_archive"))
OUT=ROOT/'output/unified_layer_map'
SPECS=[('deadly_valentine',128,256,'groove / vocal / busy-section inspection candidate'),
       ('neurotransmitter',256,384,'harmonic atmosphere / transition inspection candidate'),
       ('lane8',160,416,'vocal / melody / changing texture inspection candidate')]

def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()

def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')

def prepare():
    import soundfile as sf
    summary=json.loads((ROOT/'output/rhythmic_layers_bakeoff1/summary.json').read_text(encoding='utf-8'))
    specs=[]
    for track_id,start,end,intention in SPECS:
        item=next(x for x in summary['tracks'] if x['id']==track_id)
        source=ROOT/item['master'];assert sha(source)==item['master_sha256']
        if track_id=='lane8':
            lattice_path=ROOT/'output/layer_vocal_exp1/lattices/lane_8__jyll___stay_still__a_little_while.json'
            lattice=json.loads(lattice_path.read_text(encoding='utf-8'));beats=np.asarray(lattice['beat_times'])
        else:
            lattice_path=ROOT/f'output/layer_drumsep_probe/evidence/{track_id}_per_beat.csv'
            beats=np.asarray([float(r['beat_time_seconds']) for r in csv.DictReader(lattice_path.open(encoding='utf-8'))])
        with sf.SoundFile(source) as f:
            sr=f.samplerate
            context_start=max(0,round((beats[start]-2)*sr));context_end=min(len(f),round((beats[end]+2)*sr))
            f.seek(context_start);samples=f.read(context_end-context_start,dtype='float32',always_2d=True)
        audio=OUT/'audio'/f'{track_id}.wav';audio.parent.mkdir(parents=True,exist_ok=True)
        sf.write(audio,samples,sr,subtype='FLOAT')
        specs.append(dict(**item,start_beat=start,end_beat=end,beat_edges=beats[start:end+1].tolist(),
                          context_start_seconds=context_start/sr,context_end_seconds=context_end/sr,
                          sampling_intention=intention,sampling_is_gt=False,audio=audio.relative_to(ROOT).as_posix(),
                          audio_sha256=sha(audio),lattice=lattice_path.relative_to(ROOT).as_posix(),lattice_sha256=sha(lattice_path),
                          clock='Frozen LF Clock V1 + Anchor V2; global Beat1 provisional'))
    dump(OUT/'selection.json',specs)
    print(json.dumps([dict(id=s['id'],start=s['beat_edges'][0],end=s['beat_edges'][-1],beats=len(s['beat_edges'])-1) for s in specs]),flush=True)

def melody_harmonic():
    import librosa
    from run_melody_poc1 import run_melodic_segnet
    # Import only the unchanged helper: importing the old POC module runs its experiment.
    tree=ast.parse((ROOT/'scripts/run_pad_poc1.py').read_text(encoding='utf-8'))
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='cosine_lag')
    namespace={'np':np};exec(compile(ast.Module(body=[fn],type_ignores=[]),'frozen_pad_cosine_lag','exec'),namespace)
    lag=namespace['cosine_lag']
    for item in json.loads((OUT/'selection.json').read_text(encoding='utf-8')):
        folder=OUT/'raw'/item['id'];folder.mkdir(parents=True,exist_ok=True)
        mel=folder/'melody.npz'
        if not mel.exists():run_melodic_segnet(ROOT/item['audio'],mel)
        harmonic_path=folder/'harmonic.npz'
        if not harmonic_path.exists():
            y,sr=librosa.load(ROOT/item['audio'],sr=44100,mono=True)
            n_fft,hop=2048,512
            stft=librosa.stft(y,n_fft=n_fft,hop_length=hop)
            harmonic,_=librosa.decompose.hpss(stft)
            hmag,mmag=np.abs(harmonic),np.abs(stft)
            hrms=librosa.feature.rms(S=hmag,frame_length=n_fft,hop_length=hop)[0]
            mrms=librosa.feature.rms(S=mmag,frame_length=n_fft,hop_length=hop)[0]
            chroma=librosa.feature.chroma_stft(S=hmag,sr=sr,n_fft=n_fft,hop_length=hop)
            np.savez_compressed(harmonic_path,times=librosa.frames_to_time(np.arange(hmag.shape[1]),sr=sr,hop_length=hop),
                                harmonic_energy_dbfs=20*np.log10(hrms+1e-8),harmonic_to_mixture_ratio=hrms/(mrms+1e-8),
                                chroma_persistence_500ms=lag(chroma,max(1,round(.5*sr/hop))),
                                harmonic_sustain_100ms=lag(hmag,max(1,round(.1*sr/hop))))
        print('Frozen melody + harmonic evidence:',item['id'],flush=True)

def vocal():
    from run_vocal_specialist_keums import build_model,features,predict_feature,WEIGHTS,MEAN,STD,MODEL_NAME
    frozen=json.loads((ROOT/'output/vocal_specialist_bakeoff1/candidate_a_results.json').read_text(encoding='utf-8'))
    model=None
    for item in json.loads((OUT/'selection.json').read_text(encoding='utf-8')):
        folder=OUT/'raw'/item['id'];folder.mkdir(parents=True,exist_ok=True)
        path=folder/'vocal.json'
        if path.exists():continue
        cached=next((t for t in frozen['tracks'] if t['integrity']['track_sha256']==item['master_sha256']),None)
        if cached:
            records=[r for r in cached['native'] if r['time_end']>item['context_start_seconds'] and r['time_start']<item['context_end_seconds']]
            mode='Reused frozen full-track native keums outputs';source='output/vocal_specialist_bakeoff1/candidate_a_results.json'
        else:
            if model is None:model=build_model()
            records=predict_feature(model,features(ROOT/item['audio']),item['context_start_seconds'])
            mode='Existing frozen keums adapter/checkpoint on bounded development excerpt with 2s context';source=item['audio']
        dump(path,dict(model=MODEL_NAME,checkpoint_sha256=sha(WEIGHTS),mean_sha256=sha(MEAN),std_sha256=sha(STD),
                       source=source,source_sha256=sha(ROOT/source),mode=mode,records=records))
        print('Vocal:',item['id'],len(records),mode,flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','melody-harmonic','vocal']);a=p.parse_args()
    {'prepare':prepare,'melody-harmonic':melody_harmonic,'vocal':vocal}[a.stage]()
