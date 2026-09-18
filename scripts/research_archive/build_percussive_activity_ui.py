"""Build a separate view of existing audio and independently scaled evidence."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'output/unified_layer_map/activity_poc'
def main():
    tracks=json.loads((OUT/'tracks.json').read_text(encoding='utf-8'));scales={}
    native={'flux_mean':'flux','flux_max':'flux','onset_mean':'onset','onset_max':'onset','rms_attack_mean':'rms_attack',
            'flux_low_mean':'flux_low','flux_mid_mean':'flux_mid','flux_high_mean':'flux_high'}
    for track in tracks:
        data=json.loads((OUT/f"{track['id']}.json").read_text(encoding='utf-8'))
        for comp,d in data['components'].items():
            scales.setdefault(comp,{})
            for key,values in d['curves'].items():
                values=[v for v in values if v is not None]
                if key in native:values+=d['native'][native[key]]
                old=scales[comp].get(key,dict(min=0,max=0))
                scales[comp][key]=dict(min=-1 if key.startswith('periodicity') else 0,
                    max=1 if key.startswith('periodicity') else max(old['max'],max(values,default=0),1e-12))
    html=(ROOT/'scripts/percussive_activity_audit.html').read_text(encoding='utf-8')
    html=html.replace('__META__',json.dumps(tracks,ensure_ascii=False)).replace('__SCALES__',json.dumps(scales))
    (OUT/'audit.html').write_text(html,encoding='utf-8')
    (OUT/'display_scales.json').write_text(json.dumps(scales,indent=2),encoding='utf-8')
    print('POC UI ready; no original map file rewritten.')
if __name__=='__main__':main()
