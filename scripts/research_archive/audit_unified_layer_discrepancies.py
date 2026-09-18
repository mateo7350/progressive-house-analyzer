"""Descriptive discrepancy audit only: frozen inference, no tuning or corrections."""
import json
import sys
from pathlib import Path
import numpy as np
import soundfile as sf
from scipy.signal import butter,sosfiltfilt
import librosa
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frozen_evidence"))
from build_unified_layer_map import integrate,cells
from prepare_unified_layer_map import ROOT,OUT as MAP,sha,dump

OUT=MAP/'diagnostics'

def corr(a,b):
    a,b=np.asarray(a),np.asarray(b);use=np.isfinite(a)&np.isfinite(b)
    return float(np.corrcoef(a[use],b[use])[0,1]) if use.sum()>2 and np.std(a[use])>1e-12 and np.std(b[use])>1e-12 else None

def db(a):return 20*np.log10(np.maximum(a,1e-12))

def read_crop(path,offset,end):
    with sf.SoundFile(path) as f:
        sr=f.samplerate;start=round(offset*sr);stop=round(end*sr);assert stop<=len(f)
        f.seek(start);audio=f.read(stop-start,dtype='float32',always_2d=True)
    return audio,sr

def main():
    OUT.mkdir(exist_ok=True)
    # Record existing map artifacts before creating diagnostics; no original is rewritten.
    preserved=[dict(path=p.relative_to(ROOT).as_posix(),sha256=sha(p)) for p in MAP.rglob('*') if p.is_file() and OUT not in p.parents]
    dump(OUT/'preserved_map_manifest.json',preserved)
    inputs={};report={};solo=[];plotdata={}
    selections=json.loads((MAP/'selection.json').read_text(encoding='utf-8'))
    for item in selections:
        id=item['id'];timeline=json.loads((MAP/f'{id}.json').read_text(encoding='utf-8'))
        edges=np.asarray(item['beat_edges']);times=(edges[:-1]+edges[1:])/2;s=timeline['signals'];n=len(times)
        offset=item['context_start_seconds'];end=item['context_end_seconds']
        master,sr=sf.read(ROOT/item['audio'],dtype='float32',always_2d=True);mono=master.mean(axis=1)
        samples=(np.arange(len(mono))+.5)/sr+offset
        master_rms=np.array([np.sqrt(np.mean(mono[(samples>=a)&(samples<b)].astype(float)**2)) for a,b in zip(edges[:-1],edges[1:])])
        mel=np.load(MAP/'raw'/id/'melody.npz');p=mel['class_probability'].astype(float);mt=mel['times']+offset
        ms,me=cells(mt);native=mel['melody_existence'].astype(float)
        recomputed,coverage=integrate(ms,me,1-p[0],edges)
        assert np.max(np.abs(recomputed-s['melody_probability']))<1e-7
        assert np.max(np.abs(p.sum(axis=0)-1))<1e-5
        pitchmax=p[1:].max(axis=0);conditional=pitchmax/np.maximum(p[1:].sum(axis=0),1e-12)
        argmax=p.argmax(axis=0);freq=mel['frequencies'].copy();freq[0]=0
        assert argmax.max()<len(freq)
        f0=freq[argmax] # Same class-to-frequency mapping as frozen upstream decoder.
        pitchbeat=integrate(ms,me,pitchmax,edges)[0];conditionalbeat=integrate(ms,me,conditional,edges)[0]
        voicedbeat=integrate(ms,me,(argmax!=0).astype(float),edges)[0]
        stems={};solo_item=dict(track_id=id,components={})
        for comp,pathstr in item['stems'].items():
            path=ROOT/pathstr;inputs[pathstr]=sha(path)
            wav,sr2=read_crop(path,offset,end);assert sr2==sr and len(wav)==len(master)
            dest=OUT/'audio'/f'{id}_{comp}.wav';dest.parent.mkdir(exist_ok=True)
            sf.write(dest,wav,sr,subtype='FLOAT') # Native amplitude, no loudness/peak normalization.
            written,_=sf.read(dest,dtype='float32',always_2d=True);assert np.array_equal(written,wav)
            solo_item['components'][comp]=dict(path='audio/'+dest.name,source=pathstr,source_sha256=inputs[pathstr],sha256=sha(dest),sample_rate=sr,samples=len(wav),gain_db=0)
            if comp in ('kick','bass','snare'):stems[comp]=wav.mean(axis=1)
        solo.append(solo_item)
        lowfilter=butter(4,[30,250],btype='bandpass',fs=sr,output='sos')
        filtered={k:sosfiltfilt(lowfilter,v.astype(float)) for k,v in stems.items()}
        spectra={k:np.abs(librosa.stft(v,n_fft=4096,hop_length=512))**2 for k,v in stems.items()}
        st=np.arange(spectra['kick'].shape[1])*512/sr+offset;freqs=librosa.fft_frequencies(sr=sr,n_fft=4096);low=(freqs>=30)&(freqs<=250)
        spectral_cos=np.sum(spectra['kick'][low]*spectra['bass'][low],axis=0)/np.maximum(np.linalg.norm(spectra['kick'][low],axis=0)*np.linalg.norm(spectra['bass'][low],axis=0),1e-20)
        specbeat=integrate(*cells(st),spectral_cos,edges)[0]
        blocks=[]
        for first in range(0,n,32):
            last=min(first+32,n);a,b=edges[first],edges[last];use=(mt>=a)&(mt<b);su=(samples>=a)&(samples<b);fu=(st>=a)&(st<b)
            psd={k:v[:,fu].sum(axis=1) for k,v in spectra.items()}
            pitch_use=f0[use];pitch_use=pitch_use[pitch_use>0]
            blocks.append(dict(start=float(a),end=float(b),start_beat=int(item['start_beat']+first),
                               melody_native_mean=float(native[use].mean()),melody_beat_mean=float(np.mean(s['melody_probability'][first:last])),
                               pitch_max_mass_mean=float(pitchmax[use].mean()),conditional_pitch_confidence_mean=float(conditional[use].mean()),
                               map_voiced_fraction=float(np.mean(argmax[use]!=0)),f0_voiced_median_hz=float(np.median(pitch_use)) if len(pitch_use) else None,
                               master_rms_db=float(db(np.sqrt(np.mean(mono[su].astype(float)**2)))),
                               **{k+'_rms_db':float(db(np.mean(s[k+'_rms'][first:last]))) for k in ('kick','bass','snare','hh','ride','crash','toms')},
                               **{k+'_onset_mean':float(np.mean(s[k+'_onset_strength'][first:last])) for k in ('kick','bass','snare','hh')},
                               kick_bass_rms_corr=corr(s['kick_rms'][first:last],s['bass_rms'][first:last]),
                               kick_bass_lowband_waveform_corr=corr(filtered['kick'][su],filtered['bass'][su]),
                               kick_bass_spectral_cosine_median=float(np.median(spectral_cos[fu])),
                               snare_lowband_power_fraction=float(psd['snare'][low].sum()/max(psd['snare'].sum(),1e-20)),
                               kick_snare_waveform_corr=corr(stems['kick'][su],stems['snare'][su]),
                               snare_native_rms_peak_to_mean=None))
        # Frame-scale versus beat-scale summaries of the exact same frozen RMS.
        rhythmic={}
        for comp in ('kick','bass','snare'):
            rows=[json.loads(line) for line in (ROOT/f'output/rhythmic_layers_bakeoff1/evidence/native/{id}_{comp}.jsonl').read_text(encoding='utf-8').splitlines()]
            nt=np.array([r['time_start'] for r in rows]);nr=np.array([r['rms'] for r in rows]);no=np.array([r['onset_strength'] for r in rows]);sel=(nt>=edges[0])&(nt<edges[-1])
            means=integrate(*cells(nt),nr,edges)[0];assert np.max(np.abs(means-s[comp+'_rms']))<1e-10
            cv=np.std(nr[sel])/max(np.mean(nr[sel]),1e-12);beatcv=np.std(means)/max(np.mean(means),1e-12)
            for block in blocks:
                mask=(nt>=block['start'])&(nt<block['end']);block[comp+'_native_peak_to_mean']=float(np.max(nr[mask])/max(np.mean(nr[mask]),1e-12))
            rhythmic[comp]=dict(native_rms_cv=float(cv),beat_rms_cv=float(beatcv),rms_onset_beat_correlation=corr(means,s[comp+'_onset_strength']),
                                displayed_height_min=float(np.clip((db(means)+80)/80,0,1).min()),displayed_height_max=float(np.clip((db(means)+80)/80,0,1).max()))
            np.savez_compressed(OUT/f'{id}_{comp}_native.npz',times=nt[sel],rms=nr[sel],onset=no[sel])
        kr=np.asarray(s['kick_rms']);br=np.asarray(s['bass_rms'])
        centered=lambda x:np.concatenate([np.asarray(x[i:i+32])-np.mean(x[i:i+32]) for i in range(0,n,32)])
        candidate_windows=[]
        for i in range(0,n-7,8):
            a,b=edges[i],edges[i+8];candidate_windows.append(dict(start=float(a),end=float(b),
                median_abs_kick_bass_db_difference=float(np.median(np.abs(db(kr[i:i+8])-db(br[i:i+8])))),
                kick_db=float(db(kr[i:i+8]).mean()),bass_db=float(db(br[i:i+8]).mean())))
        report[id]=dict(track=item['track'],range=[float(edges[0]),float(edges[-1])],blocks_32beats=blocks,
                        vocal_mean=float(np.mean(s['vocal_probability'])),
                        melody=dict(raw_identity_max_error=float(np.max(np.abs(native-(1-p[0])))),softmax_sum_max_error=float(np.max(np.abs(p.sum(axis=0)-1))),
                                    aggregation_max_error=float(np.max(np.abs(recomputed-s['melody_probability']))),
                                    raw_time_correlation=corr(mt[(mt>=edges[0])&(mt<edges[-1])],native[(mt>=edges[0])&(mt<edges[-1])]),
                                    beat_time_correlation=corr(times,s['melody_probability']),
                                    correlations=dict(master_rms=corr(s['melody_probability'],master_rms),master_rms_db=corr(s['melody_probability'],db(master_rms)),
                                                      kick_onset=corr(s['melody_probability'],s['kick_onset_strength']),snare_onset=corr(s['melody_probability'],s['snare_onset_strength']),hh_onset=corr(s['melody_probability'],s['hh_onset_strength']),
                                                      pitch_max_mass=corr(s['melody_probability'],pitchbeat),conditional_pitch_confidence=corr(s['melody_probability'],conditionalbeat))),
                        kick_bass=dict(beat_rms_pearson=corr(kr,br),display_db_pearson=corr(db(kr),db(br)),
                                       within_32beat_demeaned_rms_pearson=corr(centered(kr),centered(br)),
                                       lowband_waveform_corr=corr(filtered['kick'],filtered['bass']),spectral_cosine_median=float(np.median(specbeat))),
                        rhythmic= rhythmic,
                        window_candidates=dict(closest_level=min(candidate_windows,key=lambda w:w['median_abs_kick_bass_db_difference']),
                                               most_different_level=max(candidate_windows,key=lambda w:w['median_abs_kick_bass_db_difference'])),
                        caveats=['Correlations do not identify causation or separator leakage.','Spectral overlap 30–250Hz is expected for kick and bass; no source GT.','Windows selected descriptively, not confirmed user event timestamps.'])
        use=(mt>=edges[0])&(mt<edges[-1]);np.savez_compressed(OUT/f'{id}_diagnostic_curves.npz',beat_times=times,master_rms=master_rms,melody_native_times=mt[use],melody_native=native[use],f0_map_hz=f0[use],pitch_max_mass=pitchmax[use],conditional_pitch_confidence=conditional[use],kick_bass_lowband_spectral_cosine=specbeat)
    dump(OUT/'report.json',report);dump(OUT/'solo_manifest.json',solo)
    dump(OUT/'stem_source_manifest.json',[dict(path=k,sha256=v) for k,v in inputs.items()])
    assert all(sha(ROOT/e['path'])==e['sha256'] for e in preserved)
    print(json.dumps({k:dict(melody=v['melody'],kick_bass=v['kick_bass'],windows=v['window_candidates']) for k,v in report.items()},indent=2))

if __name__=='__main__':main()
