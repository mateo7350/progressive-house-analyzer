"""Summarize the fixed output; no parameter selection or new extraction."""
import json
import numpy as np
from percussive_activity_poc import MAP,OUT,dump

def main():
    report=json.loads((OUT/'report.json').read_text(encoding='utf-8'));summary={}
    for id in report:
        track=json.loads((OUT/f'{id}.json').read_text(encoding='utf-8'))
        original=json.loads((MAP/f'{id}.json').read_text(encoding='utf-8'))
        bass=np.array(original['signals']['bass_rms']);kick=track['components']['kick']['curves']
        corrs={key:float(np.corrcoef(kick[key],bass)[0,1]) for key in ['rms_original','flux_mean','onset_mean','rms_attack_mean','event_rate_4beat']}
        summary[id]=dict(kick_evidence_vs_bass_rms_pearson=corrs)
    comparisons={}
    for id,comp,names in [('lane8','snare',['snare_entry_before','snare_entry_after']),('lane8','snare',['break_before','break_after']),('lane8','kick',['break_before','break_after']),('neurotransmitter','kick',['pre_shared','shared'])]:
        rows=[next(x for x in report[id][comp] if x['name']==name) for name in names]
        a,b=(r['metrics'] for r in rows)
        ratios={k:float(b[k]/a[k]) if a[k] else None for k in ('original_rms_mean','onset','flux','rms_attack','event_rate','prominence_rate','attack_rms') if a[k] is not None and b[k] is not None}
        comparisons[id+'_'+comp+'_'+names[0]]=dict(before=rows[0],after=rows[1],after_before_ratio=ratios)
    dump(OUT/'summary.json',dict(tracks=summary,comparisons=comparisons,
        snare_reference_result='No clear activity increase. Confirmed event is retained; generic onset activity already exists before it.',
        kick_result='Transient/periodicity evidence decreases more than RMS in shared-low-tone window. No semantic detector.',
        disappearance='Only low-end break is localized; snare disappearance still requires human timestamp.'))
    print(json.dumps(summary,indent=2))
if __name__=='__main__':main()
