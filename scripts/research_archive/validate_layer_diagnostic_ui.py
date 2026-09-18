"""Check diagnostic playback and preserved evidence, without inference."""
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frozen_evidence"))
from validate_human_harmony_preflight import CDP
from prepare_unified_layer_map import ROOT, OUT, sha, dump

def main():
    diagnostic = OUT/'diagnostics'
    qa = ROOT/'output/unified_layer_discrepancies_qa'
    qa.mkdir(exist_ok=True)
    proc = subprocess.Popen(['C:/Program Files/Google/Chrome/Application/chrome.exe', '--headless=new', '--remote-debugging-port=9227', f'--user-data-dir={qa / "browser-profile"}', '--no-first-run', '--disable-background-networking', '--autoplay-policy=no-user-gesture-required', '--mute-audio', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    cdp = None
    try:
        for _ in range(60):
            try:
                targets = json.load(urllib.request.urlopen('http://127.0.0.1:9227/json', timeout=1)); break
            except OSError:
                time.sleep(.25)
        cdp = CDP(next(t['webSocketDebuggerUrl'] for t in targets if t['type']=='page'))
        cdp.call('Page.enable'); cdp.call('Runtime.enable')
        cdp.call('Page.navigate', {'url':'http://127.0.0.1:8766/diagnostics/audit.html'})
        for _ in range(100):
            if cdp.evaluate('!!window.__DIAGNOSTIC__'): break
            time.sleep(.1)
        result = cdp.evaluate('''(async()=>{
          const check=(v,m)=>{if(!v)throw Error(m)},wait=ms=>new Promise(r=>setTimeout(r,ms));
          const api=window.__LAYER_MAP__,diag=window.__DIAGNOSTIC__,audio=document.querySelector('audio');
          const ready=async()=>{for(let j=0;j<200&&audio.readyState<2;j++)await wait(25);check(audio.readyState>=2,'audio loads');await wait(30)};
          check(api.data.length===3,'three tracks');check(document.querySelectorAll('[data-solo]').length===7,'seven solo buttons');
          let played=0,maxDelta=0;
          for(let i=0;i<3;i++){
            const sel=document.querySelector('#track');sel.value=i;sel.dispatchEvent(new Event('change'));await ready();
            check(diag.mode==='master','track resets master');
            const frozen=await(await fetch('../'+api.data[i].track_id+'.json')).json();
            check(JSON.stringify(frozen.signals)===JSON.stringify(api.data[i].signals),'exact frozen signals');
            for(const mode of ['master','kick','bass','hh','ride','crash','snare','toms']){
              audio.pause();audio.currentTime=10.125;await diag.switchSource(mode);await ready();
              const delta=Math.abs(audio.currentTime-10.125);maxDelta=Math.max(maxDelta,delta);check(delta<.025,'paused switch position');
              check(audio.paused,'paused retained');check(diag.mode===mode,'mode');
              check(audio.volume===1&&audio.playbackRate===1,'unchanged gain/speed');
              await audio.play();const before=audio.currentTime;await wait(100);check(!audio.paused&&audio.currentTime>before,'play advances');audio.pause();played++;
            }
            await audio.play();const before=audio.currentTime;await diag.switchSource('kick');await ready();
            check(!audio.paused,'playing switch resumes');check(Math.abs(audio.currentTime-before)<.5,'playing switch position');audio.pause();
            const ws=document.querySelector('#window');ws.value='32';ws.dispatchEvent(new Event('change'));
            const [a,b]=api.bounds();audio.currentTime=b-api.data[i].audio_source_offset-.08;await audio.play();await wait(450);
            check(!audio.paused&&audio.currentTime+api.data[i].audio_source_offset<a+1,'loop wraps');audio.pause();
            ws.value='0';ws.dispatchEvent(new Event('change'));
          }
          for(const [button,expected] of [['snare-event',37],['break-event',84]]){document.querySelector('#'+button).click();await ready();check(Math.abs(audio.currentTime-expected)<.025,'localized event '+button)}
          await diag.switchSource('snare');await ready();
          check(document.querySelectorAll('audio').length===1,'exclusive single source');
          return {tracks:3,rows:10,playback_checked:played,solo_buttons:7,unchanged_curves:true,paused_switch_max_delta_seconds:maxDelta,playing_switch:true,play_pause:true,loop:true,localized_events:true,single_audio_source:true};
        })()''')
        for name,width,height,mobile in [('desktop',1280,1200,False),('mobile',390,844,True)]:
            cdp.call('Emulation.setDeviceMetricsOverride',dict(width=width,height=height,deviceScaleFactor=1,mobile=mobile))
            cdp.evaluate('window.__LAYER_MAP__.draw()')
            assert cdp.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            (qa/f'{name}.png').write_bytes(base64.b64decode(cdp.call('Page.captureScreenshot',{'format':'png'})['data']))
        preserved=json.loads((diagnostic/'preserved_map_manifest.json').read_text(encoding='utf-8'))
        sources=json.loads((diagnostic/'stem_source_manifest.json').read_text(encoding='utf-8'))
        for row in preserved+sources:
            assert sha(ROOT/row['path'])==row['sha256'],row['path']
        manifest=json.loads((diagnostic/'solo_manifest.json').read_text(encoding='utf-8'))
        solos=[entry for track in manifest for entry in track['components'].values()]
        for row in solos:
            assert sha(diagnostic/row['path'])==row['sha256']
        result.update(preserved_map_files=len(preserved),preserved_stem_sources=len(sources),solo_hashes=len(solos),hash_mismatches=0,mobile_no_overflow=True)
        dump(diagnostic/'validation.json',result)
        print(json.dumps(result))
    finally:
        if cdp:
            try: cdp.call('Browser.close')
            except (EOFError,OSError): pass
            cdp.sock.close()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.terminate()

if __name__=='__main__':
    main()
