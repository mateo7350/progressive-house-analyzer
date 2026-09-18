"""Minimal default ADTOF inference on three existing MASTER excerpts."""
import json,sys,time,subprocess
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'experiments/adtof_runtime'),str(ROOT/'experiments/third_party/ADTOF-pytorch/src'),str(ROOT/'scripts'/'frozen_evidence')]
import torch
import adtof_pytorch as adtof
from prepare_unified_layer_map import sha,dump
from build_unified_layer_map import integrate,cells,safe
MAP=ROOT/'output/unified_layer_map';OUT=MAP/'adtof_poc'
CLASSES=[('kick',35),('snare',38),('toms',47),('hh',42),('cymbals',49)]

def event_counts(times,edges):
    times=np.asarray(times);return np.histogram(times[(times>=edges[0])&(times<edges[-1])],bins=edges)[0]

def main():
    OUT.mkdir(exist_ok=True);assert not (OUT/'summary.json').exists(),'Do not rerun completed POC'
    repo=ROOT/'experiments/third_party/ADTOF-pytorch'
    protected=json.loads((MAP/'activity_poc/preserved_inputs.json').read_text(encoding='utf-8'))
    known={x['path']:x for x in protected}
    for p in MAP.rglob('*'):
        if p.is_file() and OUT not in p.parents:
            rel=p.relative_to(ROOT).as_posix();known.setdefault(rel,dict(path=rel,sha256=sha(p)))
    dump(OUT/'preserved_inputs.json',list(known.values()))
    weights=Path(adtof.get_default_weights_path());assert weights.is_file()
    assert not __import__('os').environ.get('ADTOF_USE_KERAS_GRU','0') not in ('0','')
    protocol=dict(revision=subprocess.check_output(['git','-C',str(repo),'rev-parse','HEAD'],text=True).strip(),
        model='Frame_RNN default PyTorch GRU',fps=100,thresholds=adtof.FRAME_RNN_THRESHOLDS,labels=CLASSES,
        weights_path=weights.relative_to(ROOT).as_posix(),weights_sha256=sha(weights),
        inputs='3 existing MASTER WAV with original 2s context; no stem summation, no new separation',
        preprocessing='Upstream defaults: 44100Hz mono, 2048 Hann, hop441, log filterbank, normalize=False',
        device='cuda' if torch.cuda.is_available() else 'cpu',torch=torch.__version__,
        no_tuning=True,code_sha256=sha(Path(__file__)))
    dump(OUT/'protocol.json',protocol)
    model=adtof.create_frame_rnn_model(adtof.calculate_n_bins()).eval()
    checkpoint=torch.load(weights,map_location='cpu',weights_only=True)
    state=checkpoint.get('model_weights',checkpoint)
    loaded=model.load_state_dict(state,strict=True)
    assert not loaded.missing_keys and not loaded.unexpected_keys
    model=model.to(protocol['device']);picker=adtof.PeakPicker()
    previous=json.loads((MAP/'activity_poc/report.json').read_text(encoding='utf-8'));tracks=[];summary={}
    for id in ('deadly_valentine','neurotransmitter','lane8'):
        old=json.loads((MAP/f'{id}.json').read_text(encoding='utf-8'))
        activity=json.loads((MAP/f'activity_poc/{id}.json').read_text(encoding='utf-8'))
        audio=MAP/old['audio'];start=time.perf_counter();x=adtof.load_audio_for_model(str(audio)).to(protocol['device'])
        with torch.inference_mode():pred=model(x).cpu().numpy()
        assert pred.shape==(1,x.shape[1],5) and np.isfinite(pred).all() and pred.min()>=0 and pred.max()<=1
        picked=picker.pick(pred)[0];offset=old['audio_source_offset'];times=np.arange(pred.shape[1])/100+offset
        edges=np.r_[old['grid']['beat_start_seconds'],old['grid']['beat_end_seconds'][-1]]
        np.savez_compressed(OUT/f'{id}_raw.npz',activations=pred[0],source_times=times,midi_labels=np.array(adtof.LABELS_5))
        adtof.activations_to_pretty_midi(picked).write(str(OUT/f'{id}.mid'))
        track=dict(id=id,track=old['track'],audio='../'+old['audio'],offset=offset,range=old['sampled_range'],edges=edges.tolist(),classes={})
        summary[id]=dict(runtime_seconds=time.perf_counter()-start,frames=len(times),input_sha256=sha(audio),classes={})
        for index,(name,label) in enumerate(CLASSES):
            ev=np.asarray(picked[label])+offset;counts=event_counts(ev,edges)
            comps=['crash','ride'] if name=='cymbals' else [name]
            detail=dict(midi=label,events=ev[(ev>=edges[0])&(ev<edges[-1])].tolist(),
                probability_mean=safe(integrate(*cells(times),pred[0,:,index],edges)[0]),count=counts.tolist(),
                rms={c:old['signals'][c+'_rms'] for c in comps},
                activity={c:activity['components'][c]['curves']['flux_mean'] for c in comps})
            track['classes'][name]=detail
            windows=[]
            for w in previous[id][comps[0]]:
                if w['name'].startswith('block_'):continue
                a,b=w['start'],w['end'];mask=(times>=a)&(times<b);evmask=(ev>=a)&(ev<b)
                windows.append(dict(name=w['name'],start=a,end=b,event_count=int(evmask.sum()),event_rate=float(evmask.sum()/(b-a)),
                    mean_probability=float(pred[0,mask,index].mean()),max_probability=float(pred[0,mask,index].max()),
                    previous_component=comps[0],previous_metrics=w['metrics']))
            summary[id]['classes'][name]=dict(events=len(detail['events']),windows=windows)
        dump(OUT/f'{id}.json',track);tracks.append(track)
        print(json.dumps(dict(track=id,seconds=summary[id]['runtime_seconds'],events={k:v['events'] for k,v in summary[id]['classes'].items()})),flush=True)
        del x,pred
    dump(OUT/'summary.json',summary);dump(OUT/'tracks.json',[{k:v for k,v in t.items() if k!='classes'} for t in tracks])
    assert all(sha(ROOT/e['path'])==e['sha256'] for e in known.values())
    dump(OUT/'validation.json',dict(protected_files=len(known),mismatches=0,strict_weights=True,finite_activations=True,classes=5,tracks=3))

if __name__=='__main__':main()
