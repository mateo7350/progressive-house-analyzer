"""Technical QA for activity comparison, without perceptual claims."""
import base64
import json
import subprocess
import time
import urllib.request
from validate_human_harmony_preflight import CDP
from percussive_activity_poc import ROOT,OUT,verify,dump

def main():
    qa=ROOT/'output/percussive_activity_qa';qa.mkdir(exist_ok=True)
    proc=subprocess.Popen(['C:/Program Files/Google/Chrome/Application/chrome.exe','--headless=new','--remote-debugging-port=9228',f'--user-data-dir={qa / "browser-profile"}','--no-first-run','--disable-background-networking','--autoplay-policy=no-user-gesture-required','--mute-audio','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    cdp=None
    try:
        for _ in range(80):
            try:targets=json.load(urllib.request.urlopen('http://127.0.0.1:9228/json',timeout=1));break
            except OSError:time.sleep(.25)
        cdp=CDP(next(t['webSocketDebuggerUrl'] for t in targets if t['type']=='page'))
        cdp.call('Page.enable');cdp.call('Runtime.enable')
        cdp.call('Page.navigate',dict(url='http://127.0.0.1:8766/activity_poc/audit.html'))
        for _ in range(100):
            if cdp.evaluate('!!window.__ACTIVITY__ && !!window.__ACTIVITY__.track'):break
            time.sleep(.1)
        result=cdp.evaluate('''(async()=>{
          const check=(v,m)=>{if(!v)throw Error(m)},wait=ms=>new Promise(r=>setTimeout(r,ms)),api=window.__ACTIVITY__,audio=document.querySelector('audio');
          const ready=async()=>{for(let j=0;j<200&&audio.readyState<2;j++)await wait(25);check(audio.readyState>=2,'audio loaded');await wait(40)};
          let played=0,methods=0,delta=0;
          check(document.querySelectorAll('[data-solo]').length===6,'six percussion solos');
          for(let i=0;i<3;i++){
            await api.load(i);await ready();
            const frozen=await(await fetch('../'+api.track.id+'.json')).json();
            for(const [comp,data] of Object.entries(api.track.components))check(JSON.stringify(data.curves.rms_original)===JSON.stringify(frozen.signals[comp+'_rms']),'original RMS '+comp);
            for(const method of api.METHODS){document.querySelector('#metric').value=method[0];api.draw();check(document.querySelector('#method').textContent===method[4],'method explanation');methods++}
            for(const mode of ['master','kick','hh','ride','crash','snare','toms','bass']){
              audio.pause();audio.currentTime=10.125;await api.source(mode);await ready();delta=Math.max(delta,Math.abs(audio.currentTime-10.125));check(delta<.025,'paused position preserved');
              check(audio.paused&&audio.volume===1&&audio.playbackRate===1,'pause gain speed');await audio.play();const at=audio.currentTime;await wait(140);check(!audio.paused&&audio.currentTime>at,'play advances');audio.pause();played++;
            }
            await audio.play();const before=audio.currentTime;await api.source('kick');await ready();check(!audio.paused&&Math.abs(audio.currentTime-before)<.6,'switch playing');audio.pause();
            const ws=document.querySelector('#window');ws.value='8';ws.dispatchEvent(new Event('change'));check(api.count===8,'8 beats');
            for(const c of document.querySelectorAll('canvas')){const r=c.getBoundingClientRect();c.dispatchEvent(new MouseEvent('mousemove',{clientX:r.left+r.width/2}));check(document.querySelector('#inspect').textContent.includes('RMS original'),'inspector');c.dispatchEvent(new MouseEvent('click',{clientX:r.left+r.width/2}));check(Math.abs(audio.currentTime+api.track.offset-(api.bounds()[0]+api.bounds()[1])/2)<.025,'click aligned')}
            const [a,b]=api.bounds();audio.currentTime=b-api.track.offset-.08;await audio.play();await wait(500);check(!audio.paused&&audio.currentTime+api.track.offset<a+1,'loop');audio.pause();ws.value='0';ws.dispatchEvent(new Event('change'));
          }
          await api.jump('lane8',111.86823129251701);await ready();check(Math.abs(audio.currentTime-37)<.025,'confirmed event time');await api.source('snare');await ready();
          document.querySelector('#metric').value='onset_max';api.draw();
          check(document.querySelectorAll('audio').length===1,'one exclusive player');
          return {tracks:3,percussion_stems:18,playback:played,method_track_checks:methods,paused_switch_max_delta_seconds:delta,playing_switch:true,play_pause:true,loop:true,click_alignment:true,event_position:true,original_rms_unchanged:true};
        })()''')
        for name,w,h,mobile in [('desktop',1280,1400,False),('mobile',390,844,True)]:
            cdp.call('Emulation.setDeviceMetricsOverride',dict(width=w,height=h,deviceScaleFactor=1,mobile=mobile))
            cdp.evaluate('window.__ACTIVITY__.draw()');assert cdp.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            (qa/f'{name}.png').write_bytes(base64.b64decode(cdp.call('Page.captureScreenshot',dict(format='png'))['data']))
        result.update(protected_files=verify(),mismatches=0,mobile_no_overflow=True,browser_audio_muted=True)
        dump(OUT/'ui_validation.json',result);print(json.dumps(result))
    finally:
        if cdp:
            try:cdp.call('Browser.close')
            except (EOFError,OSError):pass
            cdp.sock.close()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:proc.terminate()

if __name__=='__main__':main()
