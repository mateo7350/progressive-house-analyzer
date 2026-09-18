"""Inspect user-localized events; no model runs or adjustment of mapped curves."""
import json
import sys
from pathlib import Path
import numpy as np
import soundfile as sf
import librosa
import html
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frozen_evidence"))
from prepare_unified_layer_map import ROOT,OUT as MAP,dump

OUT=MAP/'diagnostics'

def plot_svg(path,panels,xrange,markers,title):
    width,height=1200,80+210*len(panels);xmin,xmax=xrange
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="#fff"/><g font-family="sans-serif" font-size="12" fill="#222">',f'<text x="30" y="25">{html.escape(title)}</text>']
    colors=['#617caa','#c45039','#208567']
    for row,(label,ymin,ymax,series) in enumerate(panels):
        top=65+row*210
        parts.append(f'<text x="20" y="{top-12}">{html.escape(label)}</text>')
        for step in range(5):
            x=90+step*270;t=xmin+(xmax-xmin)*step/4
            parts.append(f'<path d="M{x},{top} v150" stroke="#ddd"/><text x="{x}" y="{top+170}">{t:.2f}s</text>')
        for k in range(4):
            y=top+150-k*50;value=ymin+(ymax-ymin)*k/3
            parts.append(f'<path d="M90,{y} h1080" stroke="#eee"/><text x="5" y="{y}">{value:.2f}</text>')
        for t in markers:
            x=90+(t-xmin)/(xmax-xmin)*1080
            parts.append(f'<path d="M{x:.2f},{top} v150" stroke="#e55" stroke-dasharray="3,4"/>')
        for k,(name,times,values) in enumerate(series):
            points=' '.join(f'{90+(t-xmin)/(xmax-xmin)*1080:.2f},{top+150-(min(ymax,max(ymin,v))-ymin)/(ymax-ymin)*150:.2f}' for t,v in zip(times,values) if np.isfinite(v))
            parts.append(f'<polyline points="{points}" fill="none" stroke="{colors[k%3]}" stroke-width="1" opacity="{.4 if k==0 else 1}"/><text x="{110+k*330}" y="{top+192}" fill="{colors[k%3]}">{html.escape(name)}</text>')
    parts.append('</g></svg>');path.write_text(''.join(parts),encoding='utf-8')

def main():
    lane=json.loads((MAP/'lane8.json').read_text(encoding='utf-8'))
    offset=lane['audio_source_offset']; events=[]
    for name,relative in [('possible_snare_entry',37),('kick_low_end_disappearance',84)]:
        for origin in ('player_file','displayed_grid_start'):
            at=(offset if origin=='player_file' else lane['sampled_range'][0])+relative
            windows=[]
            for label,a,b in [('before',at-4,at),('after',at,at+4),('later',at+4,at+8)]:
                row=dict(label=label,start=a,end=b)
                for comp in ('kick','bass','snare'):
                    native=np.load(OUT/f'lane8_{comp}_native.npz');mask=(native['times']>=a)&(native['times']<b)
                    rms=native['rms'][mask];onset=native['onset'][mask]
                    row[comp]=dict(mean_rms=float(rms.mean()),mean_rms_db=float(20*np.log10(max(rms.mean(),1e-12))),
                                   onset_mean=float(onset.mean()),onset_p95=float(np.percentile(onset,95)),rms_peak_to_mean=float(rms.max()/max(rms.mean(),1e-12)))
                windows.append(row)
            events.append(dict(id=name,source_time=at,time_origin=origin,user_player_seconds=relative,
                               human_semantics='Possible snare only, identity uncertain' if name.startswith('possible') else 'Reported loss of kick/most elements, novice observation',windows=windows))
    neuro=json.loads((MAP/'neurotransmitter.json').read_text(encoding='utf-8'));raw=np.load(MAP/'raw/neurotransmitter/melody.npz')
    times=raw['times']+neuro['audio_source_offset'];seams=[]
    for index in range(5120,len(times),5120):
        at=times[index];v=raw['melody_existence'];seams.append(dict(source_time=float(at),mean_2s_before=float(v[(times>=at-2)&(times<at)].mean()),mean_2s_after=float(v[(times>=at)&(times<at+2)].mean())))
    # Strong shared-residual window, selected from fixed 32-beat blocks.
    a,b=156.59506692460863,172.2048388857588;psds={}
    for comp in ('kick','bass'):
        y,sr=sf.read(OUT/f'audio/neurotransmitter_{comp}.wav',dtype='float32',always_2d=True)
        y=y.mean(axis=1);start=round((a-neuro['audio_source_offset'])*sr);end=round((b-neuro['audio_source_offset'])*sr)
        power=np.abs(librosa.stft(y[start:end],n_fft=4096,hop_length=512))**2
        f=librosa.fft_frequencies(sr=sr,n_fft=4096);low=(f>=30)&(f<=250);psd=power.mean(axis=1)
        psds[comp]=dict(dominant_30_250_hz=float(f[low][np.argmax(psd[low])]),lowband_power_fraction=float(psd[low].sum()/psd.sum()))
    dump(OUT/'localized_events.json',dict(lane8_events=events,neuro_segnet_chunk_seams=seams,neuro_shared_lowband_window=dict(start=a,end=b,spectra=psds),
                                        note='Both possible time origins retained; no expert GT. Seam windows are descriptive, not evidence of causation.'))
    # Diagnostic plots of already available raw/beat evidence; no UI curve changes.
    diag=np.load(OUT/'neurotransmitter_diagnostic_curves.npz');bt=diag['beat_times'];s=neuro['signals']
    panels=[('Melody model mass',0,1,[('native (every 8th point)',diag['melody_native_times'][::8],diag['melody_native'][::8]),('unchanged beat mean',bt,s['melody_probability'])]),
            ('Pitch-bin confidence (not calibrated F0 certainty)',0,1,[('max pitch softmax mass',diag['melody_native_times'][::8],diag['pitch_max_mass'][::8]),('conditional max pitch mass',diag['melody_native_times'][::8],diag['conditional_pitch_confidence'][::8])]),
            ('RMS dB',-80,0,[(name,bt,20*np.log10(np.maximum(values,1e-12))) for name,values in [('MASTER',diag['master_rms']),('KICK',s['kick_rms']),('BASS',s['bass_rms'])]]),
            ('Existing onset units',0,max(max(s[x+'_onset_strength']) for x in ('kick','snare','hh')),[(x,bt,s[x+'_onset_strength']) for x in ('kick','snare','hh')])]
    plot_svg(OUT/'neurotransmitter_melody.svg',panels,neuro['sampled_range'],[x['source_time'] for x in seams],'Neurotransmitter - frozen raw vs beat; red dotted = inference chunk boundaries')
    panels=[]
    for comp in ('kick','bass','snare'):
        nr=np.load(OUT/f'lane8_{comp}_native.npz');beat_t=(np.array(lane['grid']['beat_start_seconds'])+lane['grid']['beat_end_seconds'])/2
        panels.append((comp.upper()+' RMS dB',-100,0,[('native',nr['times'],20*np.log10(np.maximum(nr['rms'],1e-12))),('beat mean',beat_t,20*np.log10(np.maximum(lane['signals'][comp+'_rms'],1e-12)))]))
    plot_svg(OUT/'lane8_rms_events.svg',panels,lane['sampled_range'],[e['source_time'] for e in events],'Lane 8 - frozen native vs beat RMS; red = reported events, both time-origin interpretations')
    print(json.dumps(dict(events=events,seams=seams,shared_spectra=psds),indent=2))

if __name__=='__main__':main()
