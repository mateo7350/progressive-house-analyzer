"""Align independent continuous evidence to frozen beat intervals."""
import json
from pathlib import Path
import numpy as np
from prepare_unified_layer_map import ROOT,OUT,sha,dump

def integrate(starts,ends,values,edges):
    """Duration-weighted finite evidence; missing coverage stays NaN, never zero."""
    starts,ends,values,edges=map(lambda x:np.asarray(x,dtype=float),(starts,ends,values,edges))
    assert starts.ndim==ends.ndim==values.ndim==edges.ndim==1
    assert len(starts)==len(ends)==len(values) and np.all(ends>starts) and np.all(np.diff(starts)>=0)
    assert np.all(np.diff(edges)>0)
    out=np.full(len(edges)-1,np.nan);coverage=np.zeros(len(out))
    for i,(a,b) in enumerate(zip(edges[:-1],edges[1:])):
        weights=np.maximum(0,np.minimum(ends,b)-np.maximum(starts,a))
        mask=(weights>0)&np.isfinite(values)
        total=weights[mask].sum()
        if total>0:out[i]=np.sum(weights[mask]*values[mask])/total;coverage[i]=min(1,total/(b-a))
    return out,coverage

def cells(times):
    times=np.asarray(times,dtype=float);step=float(np.median(np.diff(times)))
    return times-step/2,times+step/2

def safe(v):return [float(x) if np.isfinite(x) else None for x in v]

def main():
    items=json.loads((OUT/'selection.json').read_text(encoding='utf-8'))
    rhythmic_manifest=json.loads((ROOT/'output/rhythmic_layers_bakeoff1/manifest.json').read_text(encoding='utf-8'))
    expected={e['path']:e['sha256'] for e in rhythmic_manifest['files']}
    consumed={}
    def consume(path):
        path=Path(path);relative=path.relative_to(ROOT).as_posix();actual=sha(path)
        if relative in expected:assert actual==expected[relative],relative
        consumed[relative]=actual;return relative
    tracks=[]
    for item in items:
        track_id=item['id'];edges=np.asarray(item['beat_edges']);folder=OUT/'raw'/track_id
        signals={};coverage={};meta={}
        consume(ROOT/item['master']);assert consumed[item['master']]==item['master_sha256']
        consume(ROOT/item['lattice']);assert consumed[item['lattice']]==item['lattice_sha256']
        def add(name,starts,ends,values,unit,source,model,alignment):
            signals[name],coverage[name]=integrate(starts,ends,values,edges)
            meta[name]=dict(unit=unit,source=consume(source),model=model,alignment=alignment,status='CONTINUOUS_DEVELOPMENT_EVIDENCE_NOT_FINAL_LAYER')
        vocal_path=folder/'vocal.json';v=json.loads(vocal_path.read_text(encoding='utf-8'));records=v['records']
        consume(ROOT/v['source']);assert consumed[v['source']]==v['source_sha256']
        assert v['checkpoint_sha256']=='fb3091c1808465d76d4963127bb98f87ee602f8a841e676dfd31c5477e204fe3'
        add('vocal_probability',[r['time_start'] for r in records],[r['time_end'] for r in records],[r['vocal_score'] for r in records],
            'model sigmoid, not calibrated presence',vocal_path,v['model'],'Native 50ms support intervals, absolute timestamps; overlap-duration mean, no threshold')
        meta['vocal_probability'].update(checkpoint_sha256=v['checkpoint_sha256'],inference_mode=v['mode'])
        mel_path=folder/'melody.npz';mel=np.load(mel_path);mel_meta=json.loads(mel_path.with_suffix('.json').read_text(encoding='utf-8'))
        assert mel_meta['checkpoint_sha256']=='d56d10ede86aaf2053fca10047e0120ccb75b05f7e55f4dcaba90a0b2be159cb'
        start,end=cells(mel['times']+item['context_start_seconds'])
        add('melody_probability',start,end,mel['melody_existence'],'1-P(no_melody), not lead identity',mel_path,'Melodic SegNet frozen checkpoint',
            'Native CFP timestamps ~5.805ms + exact source excerpt offset; half-step support cells, overlap-duration mean')
        meta['melody_probability']['checkpoint_sha256']=mel_meta['checkpoint_sha256']
        h_path=folder/'harmonic.npz';h=np.load(h_path);hs,he=cells(h['times']+item['context_start_seconds'])
        for key,unit in [('harmonic_energy_dbfs','dBFS harmonic RMS'),('harmonic_to_mixture_ratio','RMS ratio'),('chroma_persistence_500ms','lag cosine'),('harmonic_sustain_100ms','lag cosine')]:
            add(key,hs,he,h[key],unit,h_path,'Frozen PAD POC1 MIR formulas: HPSS/chroma persistence/sustain',
                'Centered STFT 2048/hop512 at 44100Hz; absolute source offset; half-hop support cells, overlap mean; 2s context excludes startup lag padding')
        for component in ('kick','bass','hh','ride','crash','snare','toms'):
            path=ROOT/f'output/rhythmic_layers_bakeoff1/evidence/native/{track_id}_{component}.jsonl'
            rows=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line]
            assert all(r['track_sha256']==item['master_sha256'] for r in rows)
            # The frozen extractor uses librosa.stft(center=True): time_start is
            # the actual frame center, not the midpoint of time_start/time_end.
            # Old time_end describes a forward nominal support, so do not add n_fft/2.
            rs,re=cells([r['time_start'] for r in rows])
            model='htdemucs_ft' if component=='bass' else 'MDX23C DrumSep frozen'
            for key,unit in [('rms','linear RMS amplitude'),('onset_strength','native onset units'),('lowband_energy','native low-band magnitude')]:
                add(component+'_'+key,rs,re,[r[key] for r in rows],unit,path,model,
                    'Frozen native center=True STFT4096/hop2048: time_start is center. Half-hop support cells, overlap mean; no old +half-window shift')
                meta[component+'_'+key]['model_integrity']=rhythmic_manifest['models']['htdemucs_ft' if component=='bass' else 'mdx23c']
        indices=np.arange(item['start_beat'],item['end_beat'])
        qedges=edges[::32]
        if qedges[-1]!=edges[-1]:qedges=np.r_[qedges,edges[-1]]
        quadratures={k:safe(integrate(edges[:-1],edges[1:],v,qedges)[0]) for k,v in signals.items()}
        np.savez_compressed(OUT/f'{track_id}.npz',beat_index=indices,beat_start_seconds=edges[:-1],beat_end_seconds=edges[1:],
                            quadrature_index=indices//32,**signals,**{k+'__coverage':v for k,v in coverage.items()})
        timeline=dict(track_id=track_id,track=item['track'],master=item['master'],master_sha256=item['master_sha256'],
                      audio='audio/'+track_id+'.wav',audio_source_offset=item['context_start_seconds'],
                      sampled_range=[float(edges[0]),float(edges[-1])],sampling_intention=item['sampling_intention'],sampling_is_gt=False,
                      grid=dict(clock=item['clock'],lattice=item['lattice'],lattice_sha256=item['lattice_sha256'],
                                interval_semantics='[beat_i,beat_i+1), original global zero-based beat indices',
                                beat_index=indices.tolist(),beat_start_seconds=edges[:-1].tolist(),beat_end_seconds=edges[1:].tolist(),
                                quadrature_index=(indices//32).tolist(),quadrature_note='32-beat navigation groups only; not confirmed phrase/downbeat GT'),
                      signals={k:safe(v) for k,v in signals.items()},coverage={k:safe(v) for k,v in coverage.items()},signal_metadata=meta,
                      quadratures=dict(starts=qedges[:-1].tolist(),ends=qedges[1:].tolist(),signals=quadratures),
                      interpretation='Evidence != active layer. No PAD score, percussion aggregation, FX, energy, texture or compatibility score.')
        dump(OUT/f'{track_id}.json',timeline);tracks.append(timeline)
    for name in ('prepare_unified_layer_map.py','build_unified_layer_map.py','run_pad_poc1.py','run_melody_poc1.py','run_vocal_specialist_keums.py','build_rhythmic_layers_bakeoff1.py'):
        consume(ROOT/'scripts'/name)
    dump(OUT/'sources_manifest.json',[dict(path=k,sha256=v) for k,v in sorted(consumed.items())])
    dump(OUT/'summary.json',dict(status='DEVELOPMENT_EVIDENCE_ONLY',tracks=[dict(id=t['track_id'],track=t['track'],beats=len(t['grid']['beat_index']),range=t['sampled_range']) for t in tracks],
                               signal_count=len(tracks[0]['signals']),no_fresh_holdout=True,fx_included=False,percussion_aggregated=False,pad_score=None))
    template=(ROOT/'scripts/unified_layer_map_audit.html').read_text(encoding='utf-8')
    (OUT/'audit.html').write_text(template.replace('__DATA__',json.dumps(tracks,ensure_ascii=False,allow_nan=False).replace('</','<\\/')),encoding='utf-8')
    print(json.dumps(dict(tracks=len(tracks),beat_intervals=sum(len(t['grid']['beat_index']) for t in tracks),continuous_signals=len(tracks[0]['signals']),sources=len(consumed))))

if __name__=='__main__':main()
