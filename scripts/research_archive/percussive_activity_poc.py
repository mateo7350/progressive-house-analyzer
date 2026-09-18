"""Frozen descriptive protocol: existing stem attacks, no semantic detector."""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
import soundfile as sf
import librosa
from scipy.signal import find_peaks
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frozen_evidence"))
from build_unified_layer_map import integrate, cells, safe
from prepare_unified_layer_map import ROOT, OUT as MAP, sha, dump

OUT = MAP/'activity_poc'
COMPONENTS = ('kick','hh','ride','crash','snare','toms')
N_FFT, HOP = 2048, 256
PROTOCOL = dict(status='DEVELOPMENT_DIAGNOSTIC_NOT_ACTIVE_LAYER', n_fft=N_FFT, hop=HOP,
    sample_rate=44100, window='hann', stft_center=True, onset_center=False,
    bands_hz={'low':[30,250],'mid':[250,2000],'high':[2000,22050]},
    methods=['frozen_rms','frozen_onset','logmel_positive_flux','linear_spectral_positive_flux',
             'positive_rms_derivative','upstream_default_onset_candidates','unthresholded_peak_prominence',
             'energy_at_candidate_attacks','onset_autocorrelation_at_1_and_2_beats'],
    onset_candidate_defaults=dict(normalize=True,delta=.07,pre_max_seconds=.03,post_max_seconds=0,
        pre_avg_seconds=.10,post_avg_seconds=.10,wait_seconds=.03,backtrack=False),
    aggregation=['duration_weighted_beat_mean','native_max_per_beat','4_beat_local_mean','8_beat_autocorrelation'],
    parameters='One configuration fixed before extraction; no sweep, label-fitted cutoff or composite score.',
    references=['https://librosa.org/doc/0.11.0/generated/librosa.onset.onset_strength.html',
                'https://librosa.org/doc/0.11.0/generated/librosa.onset.onset_detect.html',
                'https://www.audiolabs-erlangen.de/resources/MIR/FMP/C6/C6S1_NoveltySpectral.html'],
    bass='Separate sustained-source problem; no percussion activity rule applied.',
    melody='Untouched: 1-P(no_melody).',
    human_reference=dict(track='lane8',source_seconds=111.86823129251701,player_seconds=37,
        label='User confirms same audible hit in MASTER and SNARE SOLO; local positive only.',
        disappearance='Not yet localized by user; 158.868231 s is low-end break candidate only.'),
    comparison_windows=dict(snare_entry=[107.86823129251701,111.86823129251701,115.86823129251701],
        lane8_break=[154.86823129251701,158.86823129251701,162.86823129251701],
        neuro_shared=[156.59506692460863,172.2048388857588]))

def verify():
    entries=json.loads((OUT/'preserved_inputs.json').read_text(encoding='utf-8'))
    for entry in entries:
        assert sha(ROOT/entry['path'])==entry['sha256'],entry['path']
    return len(entries)

def prepare():
    OUT.mkdir(exist_ok=True)
    assert not (OUT/'protocol.json').exists(), 'Protocol already frozen; do not replace.'
    paths={p for p in MAP.rglob('*') if p.is_file() and OUT not in p.parents}
    for folder in ('src','frontend'):
        paths.update(p for p in (ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    paths.update([ROOT/'main.py', ROOT/'.gitignore'])
    for track in json.loads((MAP/'diagnostics/solo_manifest.json').read_text(encoding='utf-8')):
        paths.update(ROOT/v['source'] for v in track['components'].values())
    paths.update(ROOT/'scripts'/p for p in ['build_unified_layer_map.py','unified_layer_map_audit.html','build_rhythmic_layers_bakeoff1.py'])
    dump(OUT/'preserved_inputs.json',[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in sorted(paths)])
    dump(OUT/'protocol.json',PROTOCOL)
    dump(OUT/'extraction_code_freeze.json',dict(path=Path(__file__).relative_to(ROOT).as_posix(),sha256=sha(Path(__file__))))
    print(json.dumps(dict(protocol_frozen=True,protected_files=len(paths))))

def features(y,sr):
    dt=HOP/sr
    mag=np.abs(librosa.stft(y,n_fft=N_FFT,hop_length=HOP,center=True))
    rms=librosa.feature.rms(S=mag,frame_length=N_FFT,hop_length=HOP)[0]
    positive=np.maximum(np.diff(mag,axis=1,prepend=mag[:,:1]),0)
    flux=np.sqrt((positive[0]**2+positive[-1]**2+2*np.sum(positive[1:-1]**2,axis=0)))/N_FFT/dt
    mel=librosa.feature.melspectrogram(S=mag**2,sr=sr,n_fft=N_FFT,hop_length=HOP)
    onset=librosa.onset.onset_strength(S=librosa.power_to_db(mel),sr=sr,hop_length=HOP,n_fft=N_FFT,center=False)
    data=dict(short_rms=rms,onset=onset,flux=flux,rms_attack=np.maximum(np.diff(rms,prepend=rms[0]),0)/dt)
    f=librosa.fft_frequencies(sr=sr,n_fft=N_FFT)
    for name,(low,high) in PROTOCOL['bands_hz'].items():
        use=(f>=low)&(f<high)
        data['flux_'+name]=np.sqrt(2*np.sum(positive[use]**2,axis=0))/N_FFT/dt
    peaks,props=find_peaks(onset,prominence=(None,None))
    candidates=librosa.onset.onset_detect(onset_envelope=onset.copy(),sr=sr,hop_length=HOP)
    return data,peaks,props['prominences'],candidates

def acf_at(values,lag):
    if len(values)<=lag+1:return None
    v=values-np.mean(values);a,b=v[:-lag],v[lag:]
    denom=np.linalg.norm(a)*np.linalg.norm(b)
    return float(np.dot(a,b)/denom) if denom>1e-20 else None

def summarize_native(times,data,events,edges):
    starts,ends=cells(times);out={}
    for name,values in data.items():
        out[name+'_mean']=integrate(starts,ends,values,edges)[0]
        out[name+'_max']=np.array([np.max(values[(times>=a)&(times<b)]) for a,b in zip(edges[:-1],edges[1:])])
    eligible=events['candidate_times']<edges[-1]
    event_times=events['candidate_times'][eligible]
    out['event_rate']=np.histogram(event_times,bins=edges)[0]/np.diff(edges)
    eligible_peaks=events['peak_times']<edges[-1]
    out['prominence_rate']=np.histogram(events['peak_times'][eligible_peaks],bins=edges,weights=events['peak_prominence'][eligible_peaks])[0]/np.diff(edges)
    count=np.histogram(event_times,bins=edges)[0]
    energy=np.histogram(event_times,bins=edges,weights=events['candidate_rms'][eligible]**2)[0]
    out['attack_power']=np.divide(energy,count,out=np.zeros_like(energy),where=count>0)
    out['event_count']=count
    for name in ('event_rate','prominence_rate','flux_mean','onset_mean','rms_attack_mean'):
        out[name+'_4beat']=np.array([np.mean(out[name][max(0,i-1):min(len(count),i+3)]) for i in range(len(count))])
    for mult in (1,2):
        lag=round(mult*np.median(np.diff(edges))/(HOP/44100))
        out['periodicity_'+str(mult)+'beat']=np.array([acf_at(data['onset'][(times>=edges[max(0,i-4)])&(times<edges[min(len(edges)-1,i+4)])],lag) for i in range(len(count))],dtype=float)
    return out

def window_stats(times,data,events,a,b):
    use=(times>=a)&(times<b);et=events['candidate_times'];em=(et>=a)&(et<b)
    pm=(events['peak_times']>=a)&(events['peak_times']<b)
    result={k:float(np.mean(v[use])) for k,v in data.items()}
    result.update(onset_max=float(np.max(data['onset'][use])),event_count=int(em.sum()),event_rate=float(em.sum()/(b-a)),
        prominence_rate=float(events['peak_prominence'][pm].sum()/(b-a)),
        attack_rms=float(np.sqrt(np.mean(events['candidate_rms'][em]**2))) if em.any() else None)
    return result

def main():
    assert json.loads((OUT/'protocol.json').read_text(encoding='utf-8'))==PROTOCOL
    frozen=json.loads((OUT/'extraction_code_freeze.json').read_text(encoding='utf-8'))
    assert sha(Path(__file__))==frozen['sha256'],'Extraction changed after protocol freeze'
    verify(); report={}; tracks=[]
    manifests=json.loads((MAP/'diagnostics/solo_manifest.json').read_text(encoding='utf-8'))
    for item in manifests:
        id=item['track_id'];timeline=json.loads((MAP/f'{id}.json').read_text(encoding='utf-8'))
        edges=np.r_[timeline['grid']['beat_start_seconds'],timeline['grid']['beat_end_seconds'][-1]]
        track=dict(id=id,track=timeline['track'],audio='../'+timeline['audio'],offset=timeline['audio_source_offset'],
            edges=edges.tolist(),beat_index=timeline['grid']['beat_index'],components={})
        report[id]={}
        for comp in COMPONENTS:
            path=MAP/'diagnostics'/item['components'][comp]['path'];audio,sr=sf.read(path,dtype='float32',always_2d=True)
            assert sr==44100
            data,peaks,prom,candidates=features(audio.mean(axis=1),sr)
            times=np.arange(len(data['onset']))*HOP/sr+track['offset']
            events=dict(candidate_times=times[candidates],candidate_rms=data['short_rms'][candidates],peak_times=times[peaks],peak_prominence=prom)
            curves=summarize_native(times,data,events,edges)
            curves['rms_original']=np.array(timeline['signals'][comp+'_rms'])
            curves['onset_original']=np.array(timeline['signals'][comp+'_onset_strength'])
            curves['rms_original_db']=20*np.log10(np.maximum(curves['rms_original'],1e-12))
            for key in ('candidate_times','candidate_rms','peak_times','peak_prominence'):
                events[key]=np.asarray(events[key])
            np.savez_compressed(OUT/f'{id}_{comp}_native.npz',times=times,**data,**events)
            component=dict(audio='../diagnostics/'+item['components'][comp]['path'],curves={k:safe(v) for k,v in curves.items()},
                event_times=events['candidate_times'].tolist(),native={k:safe(v) for k,v in dict(times=times,**data).items()})
            # Descriptive windows fixed independently of the new features.
            ranges=[('block_'+str(i),edges[i],edges[min(i+8,len(edges)-1)]) for i in range(0,len(edges)-1,8)]
            if id=='lane8':
                for name,points in [('snare_entry',PROTOCOL['comparison_windows']['snare_entry']),('break',PROTOCOL['comparison_windows']['lane8_break'])]:
                    ranges.extend([(name+'_before',points[0],points[1]),(name+'_after',points[1],points[2]),(name+'_later',points[2],points[2]+4)])
            if id=='neurotransmitter':
                ranges.extend([('pre_shared',140.98529496345845,156.59506692460863),('shared',156.59506692460863,172.2048388857588)])
            windows=[]
            for name,a,b in ranges:
                s=window_stats(times,data,events,a,b)
                for mult in (1,2):s['periodicity_'+str(mult)+'beat']=acf_at(data['onset'][(times>=a)&(times<b)],round(mult*np.median(np.diff(edges))*sr/HOP))
                bt=(edges[:-1]+edges[1:])/2;mask=(bt>=a)&(bt<b)
                s['original_rms_mean']=float(np.mean(curves['rms_original'][mask]));s['original_onset_mean']=float(np.mean(curves['onset_original'][mask]))
                windows.append(dict(name=name,start=float(a),end=float(b),metrics=s))
            report[id][comp]=windows;track['components'][comp]=component
            print(id,comp,'done',flush=True)
        dump(OUT/f'{id}.json',track);tracks.append({k:v for k,v in track.items() if k!='components'})
    dump(OUT/'tracks.json',tracks);dump(OUT/'report.json',report)
    dump(OUT/'run_validation.json',dict(protected_files=verify(),mismatches=0,tracks=3,stems=18,
        librosa_version=librosa.__version__,models_run=0,threshold_searches=0))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--prepare',action='store_true');args=parser.parse_args()
    prepare() if args.prepare else main()
