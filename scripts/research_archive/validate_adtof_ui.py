import json,sys,time,subprocess,urllib.request,base64
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "frozen_evidence"))
from validate_human_harmony_preflight import CDP
from prepare_unified_layer_map import ROOT,dump,sha
OUT=ROOT/'output/unified_layer_map/adtof_poc'
def main():
    qa=ROOT/'output/adtof_qa';qa.mkdir(exist_ok=True)
    proc=subprocess.Popen(['C:/Program Files/Google/Chrome/Application/chrome.exe','--headless=new','--remote-debugging-port=9229',f'--user-data-dir={qa / "browser-profile"}','--autoplay-policy=no-user-gesture-required','--mute-audio','--no-first-run','about:blank'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    cdp=None
    try:
        for _ in range(60):
            try:targets=json.load(urllib.request.urlopen('http://127.0.0.1:9229/json',timeout=1));break
            except OSError:time.sleep(.25)
        cdp=CDP(next(t['webSocketDebuggerUrl'] for t in targets if t['type']=='page'))
        cdp.call('Page.enable');cdp.call('Runtime.enable');cdp.call('Page.navigate',dict(url='http://127.0.0.1:8766/adtof_poc/audit.html'))
        for _ in range(100):
            if cdp.evaluate('!!window.__ADTOF__'):break
            time.sleep(.1)
        result=cdp.evaluate('''(async()=>{const check=(v,m)=>{if(!v)throw Error(m)},wait=ms=>new Promise(r=>setTimeout(r,ms)),api=window.__ADTOF__,audio=document.querySelector('audio');
        const ready=async()=>{for(let j=0;j<100&&audio.readyState<2;j++)await wait(30);check(audio.readyState>=2,'audio ready');await wait(30)};
        check(api.DATA.length===3&&document.querySelectorAll('canvas').length===5,'three tracks five classes');
        for(let i=0;i<3;i++){await api.load(i);await ready();await audio.play();const t=audio.currentTime;await wait(150);check(!audio.paused&&audio.currentTime>t,'play');audio.pause();check(audio.paused,'pause');
        for(const v of ['rms','activity']){document.querySelector('#compare').value=v;api.draw()}
        const zoom=document.querySelector('#zoom');zoom.value='8';zoom.dispatchEvent(new Event('change'));const[a,b]=api.bounds();check(b>a,'bounds');audio.currentTime=b-api.current.offset-.08;await audio.play();await wait(450);check(!audio.paused&&audio.currentTime+api.current.offset<a+1,'loop');audio.pause();zoom.value='0';zoom.dispatchEvent(new Event('change'))}
        await api.jump('lane8',111.86823129251701);await ready();check(Math.abs(audio.currentTime-37)<.025,'event clock');
        const c=document.querySelector('canvas'),r=c.getBoundingClientRect();c.dispatchEvent(new MouseEvent('mousemove',{clientX:r.left+r.width/2}));check(document.querySelector('#inspect').textContent.includes('ADTOF media'),'raw inspector');
        return {masters_played:3,classes:5,comparisons:2,loop:true,play_pause:true,source_clock:true,raw_inspector:true};})()''')
        for name,w,h,mob in [('desktop',1280,1250,False),('mobile',390,844,True)]:
            cdp.call('Emulation.setDeviceMetricsOverride',dict(width=w,height=h,deviceScaleFactor=1,mobile=mob));cdp.evaluate('window.__ADTOF__.draw()')
            assert cdp.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
            (qa/f'{name}.png').write_bytes(base64.b64decode(cdp.call('Page.captureScreenshot',dict(format='png'))['data']))
        protected=json.loads((OUT/'preserved_inputs.json').read_text(encoding='utf-8'));assert all(sha(ROOT/p['path'])==p['sha256'] for p in protected)
        result.update(protected_files=len(protected),mismatches=0,mobile_no_overflow=True,browser_muted=True)
        dump(OUT/'ui_validation.json',result);print(json.dumps(result))
    finally:
        if cdp:
            try:cdp.call('Browser.close')
            except (EOFError,OSError):pass
            cdp.sock.close()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:proc.terminate()
if __name__=='__main__':main()
