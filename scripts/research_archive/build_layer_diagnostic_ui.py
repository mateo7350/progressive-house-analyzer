"""Separate diagnostic UI; reuse frozen curves and sample-exact stem crops."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/unified_layer_map'

def main():
    manifests = json.loads((OUT/'diagnostics/solo_manifest.json').read_text(encoding='utf-8'))
    data = []
    for item in manifests:
        track = json.loads((OUT/f"{item['track_id']}.json").read_text(encoding='utf-8'))
        track['audio'] = '../' + track['audio']
        track['solo_audio'] = {key: value['path'] for key, value in item['components'].items()}
        data.append(track)
    html = (ROOT/'scripts/unified_layer_map_audit.html').read_text(encoding='utf-8')
    html = html.replace('__DATA__', json.dumps(data, ensure_ascii=False))
    html = html.replace('<h1>', '<h1>Diagnóstico · ', 1)
    html = html.replace('<audio id="audio"', '''<p>SOLO permite comparar un stem con MASTER en el mismo instante, sin cambiar su ganancia. No confirma qué instrumento contiene.</p>
<div class="controls"><button id="master">MASTER</button><b id="listening">MASTER</b><button id="snare-event">Lane 8: posible snare · 0:37</button><button id="break-event">Lane 8: break · 1:24</button><button id="shared-event">Neuro: low-end compartido</button></div>
<p>Los tiempos 0:37 y 1:24 son del reproductor, que incluye 2 s de contexto previo. SOLO conserva ese reloj.</p>
<p><a href="README.md">Informe y límites</a> · <a href="neurotransmitter_melody.svg">Melody: raw vs beat</a> · <a href="lane8_rms_events.svg">Lane 8: eventos y RMS</a></p>
<audio id="audio"''')
    html = html.replace("let selected=0,viewStart=0,viewCount=0,loadToken=0;", "let selected=0,viewStart=0,viewCount=0,loadToken=0,mode='master',resumeAt=null,resumePlay=false;")
    html = html.replace("row.append(l,c);", """if(key.endsWith('_rms')){const solo=document.createElement('button');solo.textContent='SOLO';solo.dataset.solo=key.slice(0,-4);solo.setAttribute('aria-label','Escuchar '+label+' solo');solo.onclick=()=>switchSource(solo.dataset.solo);l.append(solo)}row.append(l,c);""")
    html = html.replace("selected=+selector.value;viewStart=0", "selected=+selector.value;mode='master';resumeAt=null;resumePlay=false;markMode();viewStart=0")
    html = html.replace("href=\"'+t.track_id", "href=\"../'+t.track_id")
    html = html.replace("audio.onloadedmetadata=()=>{audio.currentTime=bounds()[0]-current().audio_source_offset;draw()}", "audio.onloadedmetadata=()=>{audio.currentTime=resumeAt===null?bounds()[0]-current().audio_source_offset:resumeAt;resumeAt=null;if(resumePlay){resumePlay=false;audio.play().catch(e=>document.querySelector('#sampling').textContent=e.message)}draw()}")
    extra = r'''
function markMode(){document.querySelector('#listening').textContent=mode.toUpperCase();document.querySelectorAll('[data-solo]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.solo===mode)));document.querySelector('#master').setAttribute('aria-pressed',String(mode==='master'))}
async function switchSource(next){
 const time=resumeAt===null?audio.currentTime:resumeAt,playing=resumePlay||!audio.paused;
 audio.pause();audio.removeAttribute('src');audio.load();const token=++loadToken;mode=next;resumeAt=time;resumePlay=playing;markMode();
 const path=next==='master'?current().audio:current().solo_audio[next];
 try{if(!audioUrls.has(path)){const response=await fetch(path);if(!response.ok)throw Error('HTTP '+response.status);audioUrls.set(path,URL.createObjectURL(await response.blob()))}if(token!==loadToken)return;audio.src=audioUrls.get(path);audio.load()}
 catch(e){if(token===loadToken){resumePlay=false;document.querySelector('#sampling').textContent='No se pudo cargar SOLO: '+e.message}}
}
async function eventAt(trackId,sourceTime){selector.value=DATA.findIndex(t=>t.track_id===trackId);windowSelect.value='0';await load();resumeAt=sourceTime-current().audio_source_offset;if(audio.readyState){audio.currentTime=resumeAt;resumeAt=null}draw()}
document.querySelector('#master').onclick=()=>switchSource('master');
document.querySelector('#snare-event').onclick=()=>eventAt('lane8',111.86823129251701);
document.querySelector('#break-event').onclick=()=>eventAt('lane8',158.86823129251701);
document.querySelector('#shared-event').onclick=()=>eventAt('neurotransmitter',156.595);
window.__DIAGNOSTIC__={switchSource,eventAt,get mode(){return mode}};
'''
    html = html.replace('window.__LAYER_MAP__=', extra+'\nwindow.__LAYER_MAP__=')
    (OUT/'diagnostics/audit.html').write_text(html, encoding='utf-8')
    print('Diagnostic UI built; original map unchanged.')

if __name__ == '__main__':
    main()
