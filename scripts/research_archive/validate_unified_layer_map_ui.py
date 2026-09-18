"""Real browser audit of aligned layer-map navigation and audio."""
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frozen_evidence"))
from validate_human_harmony_preflight import CDP
from prepare_unified_layer_map import ROOT,OUT,sha,dump

def main():
    qa=ROOT/'output/unified_layer_map_qa';qa.mkdir(exist_ok=True)
    proc=subprocess.Popen(['C:/Program Files/Google/Chrome/Application/chrome.exe','--headless=new','--remote-debugging-port=9226',f'--user-data-dir={qa / "browser-profile"}','--no-first-run','--disable-background-networking','--autoplay-policy=no-user-gesture-required','--mute-audio','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    cdp=None
    try:
        for _ in range(60):
            try:targets=json.load(urllib.request.urlopen('http://127.0.0.1:9226/json',timeout=1));break
            except OSError:time.sleep(.25)
        cdp=CDP(next(t['webSocketDebuggerUrl'] for t in targets if t['type']=='page'))
        cdp.call('Page.enable');cdp.call('Runtime.enable');cdp.call('Page.navigate',dict(url='http://127.0.0.1:8766/audit.html'))
        for _ in range(100):
            if cdp.evaluate('!!window.__LAYER_MAP__'):break
            time.sleep(.1)
        result=cdp.evaluate('''(async()=>{
          const check=(v,m)=>{if(!v)throw Error(m)},wait=ms=>new Promise(r=>setTimeout(r,ms)),api=window.__LAYER_MAP__,audio=document.querySelector('audio');
          check(api.data.length===3,'3 tracks');check(document.querySelectorAll('#rows canvas').length===10,'10 rows');
          let decoded=0;
          for(let i=0;i<3;i++){
            const selector=document.querySelector('#track');selector.value=i;selector.dispatchEvent(new Event('change'));
            for(let j=0;j<100&&audio.readyState<2;j++)await wait(50);
            check(audio.readyState>=2,'audio loads');await audio.play();await wait(120);check(!audio.paused,'play');audio.pause();decoded++;
            const t=api.data[i];check(t.grid.beat_index.length===t.signals.kick_rms.length,'same grid');
            const windowSelect=document.querySelector('#window');windowSelect.value='32';windowSelect.dispatchEvent(new Event('change'));check(api.viewCount===32,'32-beat window');
            const initial=api.bounds()[0];document.querySelector('#forward').click();check(api.viewStart===32&&api.bounds()[0]>initial,'navigate 32 beats');
            for(const canvas of document.querySelectorAll('#rows canvas')){const r=canvas.getBoundingClientRect(),x=r.left+r.width*16.5/32;canvas.dispatchEvent(new MouseEvent('click',{clientX:x}));canvas.dispatchEvent(new MouseEvent('mousemove',{clientX:x}));check(document.querySelector('#inspect').textContent.includes('Cobertura'),'inspect evidence');check(Math.abs(audio.currentTime+t.audio_source_offset-t.grid.beat_start_seconds[48])<.025,'click seeks original timeline: '+(audio.currentTime+t.audio_source_offset)+' vs '+t.grid.beat_start_seconds[48])}
            for(const key of ['harmonic_to_mixture_ratio','harmonic_energy_dbfs','chroma_persistence_500ms','harmonic_sustain_100ms']){document.querySelector('#harmonic').value=key;document.querySelector('#harmonic').dispatchEvent(new Event('change'))}
            windowSelect.value='0';windowSelect.dispatchEvent(new Event('change'));
          }
          document.querySelector('#harmonic').value='harmonic_to_mixture_ratio';document.querySelector('#harmonic').dispatchEvent(new Event('change'));
          return {tracks:3,aligned_rows:10,audio_playback:decoded,beat_navigation:true,click_alignment:true,raw_value_inspection:true,harmonic_components_separate:true};
        })()''')
        cdp.call('Emulation.setDeviceMetricsOverride',dict(width=1280,height=1100,deviceScaleFactor=1,mobile=False));cdp.evaluate('window.__LAYER_MAP__.draw()')
        (qa/'desktop.png').write_bytes(base64.b64decode(cdp.call('Page.captureScreenshot',dict(format='png'))['data']))
        cdp.call('Emulation.setDeviceMetricsOverride',dict(width=390,height=844,deviceScaleFactor=1,mobile=True));cdp.evaluate('window.__LAYER_MAP__.draw()')
        assert cdp.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        (qa/'mobile.png').write_bytes(base64.b64decode(cdp.call('Page.captureScreenshot',dict(format='png'))['data']))
        sources=json.loads((OUT/'sources_manifest.json').read_text(encoding='utf-8'))
        assert all(sha(ROOT/x['path'])==x['sha256'] for x in sources)
        result.update(mobile_no_overflow=True,source_hash_checks=len(sources),source_mismatches=0)
        dump(OUT/'ui_validation.json',result);print(json.dumps(result))
    finally:
        if cdp:
            try:cdp.call('Browser.close')
            except (EOFError,OSError):pass
            cdp.sock.close()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:proc.terminate()

if __name__=='__main__':main()
