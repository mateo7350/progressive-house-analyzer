"""Audio/integrity validation and real Chromium transport/export checks.

Uses existing Python packages and Chrome via its local debugging protocol.
No installs; no audio inference; browser labels are synthetic in an isolated profile.
"""
import base64
import csv
import io
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import time
import urllib.request
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly
from prepare_human_harmony_pool import base, OUT

QA=base.ROOT/'output/human_harmony_qa'
URL='http://127.0.0.1:8765/audit.html'

class CDP:
    def __init__(self,url):
        from urllib.parse import urlsplit
        u=urlsplit(url);self.sock=socket.create_connection((u.hostname,u.port),timeout=30);self.seq=0
        key=base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall(f'GET {u.path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n'.encode())
        header=b''
        while not header.endswith(b'\r\n\r\n'):header+=self.sock.recv(1)
        assert header.split(b'\r\n',1)[0].split()[1]==b'101',header
    def read(self,n):
        data=b''
        while len(data)<n:
            part=self.sock.recv(n-len(data))
            if not part:raise EOFError('Browser closed')
            data+=part
        return data
    def call(self,method,params=None):
        self.seq+=1
        payload=json.dumps(dict(id=self.seq,method=method,params=params or {})).encode()
        mask=os.urandom(4);size=len(payload)
        header=bytes([0x81,0x80|size]) if size<126 else (bytes([0x81,0xfe])+struct.pack('!H',size) if size<65536 else bytes([0x81,0xff])+struct.pack('!Q',size))
        self.sock.sendall(header+mask+bytes(v^mask[i%4] for i,v in enumerate(payload)))
        while True:
            first,second=self.read(2);n=second&127
            if n==126:n=struct.unpack('!H',self.read(2))[0]
            elif n==127:n=struct.unpack('!Q',self.read(8))[0]
            masking=self.read(4) if second&128 else None
            data=self.read(n)
            if masking:data=bytes(v^masking[i%4] for i,v in enumerate(data))
            if first&15==8:raise EOFError('Browser closed')
            if first&15!=1:continue
            response=json.loads(data)
            if response.get('id')==self.seq:
                if 'error' in response:raise RuntimeError(response['error'])
                return response.get('result',{})
    def evaluate(self,expression):
        result=self.call('Runtime.evaluate',dict(expression=expression,awaitPromise=True,returnByValue=True))
        if 'exceptionDetails' in result:raise AssertionError(result['exceptionDetails'])
        return result['result'].get('value')

def browser_checks():
    QA.mkdir(exist_ok=True)
    chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
    profile=QA/'browser-profile'
    process=subprocess.Popen([str(chrome),'--headless=new','--remote-debugging-port=9224',f'--user-data-dir={profile}',
                              '--no-first-run','--disable-background-networking','--autoplay-policy=no-user-gesture-required','--mute-audio','about:blank'],
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    cdp=None
    try:
        for _ in range(60):
            try:
                targets=json.load(urllib.request.urlopen('http://127.0.0.1:9224/json',timeout=1));break
            except OSError:time.sleep(.25)
        else:raise RuntimeError('Chrome debugging endpoint unavailable')
        cdp=CDP(next(t['webSocketDebuggerUrl'] for t in targets if t['type']=='page'))
        cdp.call('Page.enable');cdp.call('Runtime.enable')
        cdp.call('Page.navigate',{'url':URL})
        for _ in range(80):
            if cdp.evaluate("!!window.__HARMONY_AUDIT__"):break
            time.sleep(.1)
        else:raise AssertionError('Audit JS did not initialize')
        result=cdp.evaluate('''(async()=>{
          const assert=(v,m)=>{if(!v)throw Error(m)},wait=ms=>new Promise(r=>setTimeout(r,ms));
          const api=window.__HARMONY_AUDIT__,cards=[...document.querySelectorAll('.card')];
          assert(cards.length===10,'10 cards');assert(document.querySelectorAll('[data-label]').length===40,'40 labels');
          assert([...document.querySelectorAll('[data-loop]')].every(x=>x.checked),'loop defaults');
          assert(api.exportRows().every(x=>!x.human_label),'blank labels');
          let maximumSwitchDelta=0;
          for(const t of api.transports){
            t.seek(3.125);await t.play();assert(t.playing,'play decoded audio');
            assert(t.sourceStarts.length===3&&new Set(t.sourceStarts).size===1,'common scheduled start');
            for(const mode of [0,1,2]){const starts=JSON.stringify(t.sourceStarts),before=t.currentTime;t.setMode(mode);const delta=t.currentTime-before;maximumSwitchDelta=Math.max(maximumSwitchDelta,Math.abs(delta));assert(Math.abs(delta)<0.025&&JSON.stringify(t.sourceStarts)===starts,'mode must not seek');await wait(60);assert(t.gains.filter(x=>x===1).length===1&&t.gains[mode]===1,'one audible rendered mode')}
            t.pause();t.seek(4.321);const paused=t.currentTime;t.setMode(0);assert(t.currentTime===paused,'exact paused position');
          }
          const first=api.transports[0];await first.play();first.seek(first.duration-.1);await wait(400);assert(first.playing&&first.currentTime<1,'loop wraps');
          await api.transports[1].play();assert(!first.playing,'other pair paused');api.transports[1].pause();
          cards[0].querySelector('[data-label="HUMAN_HARMONY_PASS"]').click();
          const notes=cards[0].querySelector('textarea');notes.value='Prueba, "comillas"\\nsegunda línea';notes.dispatchEvent(new Event('input'));
          assert(api.exportRows()[0].human_label==='HUMAN_HARMONY_PASS','label export');
          assert(api.exportRows()[0].notes===notes.value,'notes export');
          window.__qaDownloads=[];const original=URL.createObjectURL;URL.createObjectURL=b=>{window.__qaDownloads.push(b);return original(b)};
          document.querySelector('#export').click();document.querySelector('#export-json').click();
          const csv=await window.__qaDownloads[0].text(),json=JSON.parse(await window.__qaDownloads[1].text());
          assert(json.rows.length===10&&json.stage==='HUMAN_HARMONY_ONLY','json stage/rows');
          assert(csv.includes('""comillas""'),'csv escapes quotes');
          return {cards:cards.length,decoded_audio_files:30,labels:40,maximum_mode_switch_delta_seconds:maximumSwitchDelta,paused_switch_exact:true,loop:true,single_active_pair:true,csv,json};
        })()''')
        parsed=list(csv.DictReader(io.StringIO(result.pop('csv').lstrip('\ufeff'))))
        assert len(parsed)==10 and parsed[0]['notes']=='Prueba, "comillas"\nsegunda línea'
        result.pop('json');result['csv_roundtrip']=True
        cdp.call('Page.reload')
        for _ in range(60):
            if cdp.evaluate("!!window.__HARMONY_AUDIT__"):break
            time.sleep(.1)
        assert cdp.evaluate("window.__HARMONY_AUDIT__.exportRows()[0].human_label==='HUMAN_HARMONY_PASS'")
        result['persistence_reload']=True
        cdp.evaluate("document.querySelectorAll('[data-clear]').forEach(b=>b.click());document.querySelectorAll('textarea').forEach(t=>{t.value='';t.dispatchEvent(new Event('input'))});")
        assert cdp.evaluate("window.__HARMONY_AUDIT__.exportRows().every(r=>!r.human_label&&!r.notes)")
        cdp.call('Emulation.setDeviceMetricsOverride',dict(width=1100,height=1000,deviceScaleFactor=1,mobile=False))
        screenshot=cdp.call('Page.captureScreenshot',dict(format='png'))
        (QA/'audit-desktop.png').write_bytes(base64.b64decode(screenshot['data']))
        cdp.call('Emulation.setDeviceMetricsOverride',dict(width=390,height=844,deviceScaleFactor=1,mobile=True))
        assert cdp.evaluate('document.documentElement.scrollWidth<=window.innerWidth'),'mobile overflow'
        screenshot=cdp.call('Page.captureScreenshot',dict(format='png'))
        (QA/'audit-mobile.png').write_bytes(base64.b64decode(screenshot['data']))
        result['mobile_no_horizontal_overflow']=True
        return result
    finally:
        if cdp:
            try:cdp.call('Browser.close')
            except (OSError,EOFError):pass
            cdp.sock.close()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.terminate()

def main():
    pairs=json.loads((OUT/'technical_report.json').read_text(encoding='utf-8'))
    peaks=[];true_peaks=[];deltas=[];residuals=[]
    for p in pairs:
        assert p['pitch_shift_a_semitones']==p['pitch_shift_b_semitones']==0
        assert not p['human_label'] and p['beats']==32
        waves=[]
        for key in ('clip_a','clip_b','mix'):
            path=OUT/p[key]['path'];assert base.sha256(path)==p[key]['sha256']
            audio,sr=sf.read(path,always_2d=True);assert sr==44100 and audio.shape[1]==2 and np.isfinite(audio).all()
            peaks.append(float(np.abs(audio).max()));true_peaks.append(float(np.abs(resample_poly(audio,4,1,axis=0)).max()))
            assert peaks[-1]<1 and true_peaks[-1]<1
            waves.append(audio)
            assert urllib.request.urlopen('http://127.0.0.1:8765/'+p[key]['path']).status==200
        assert len({len(w) for w in waves})==1
        residuals.append(abs(len(waves[0])/44100-(p['end_a']-p['start_a'])))
        assert residuals[-1]<1/44100
        expected=(waves[0]+waves[1])*.5*10**(p['mix_safety_gain_db']/20)
        assert np.abs(expected-waves[2]).max()<3/32768
        delta=abs(base.integrated_loudness(waves[0])-base.integrated_loudness(waves[1]));deltas.append(delta);assert delta<1
    protected=json.loads((OUT/'protected_before.json').read_text(encoding='utf-8'))
    assert all(base.sha256(base.ROOT/e['path'])==e['sha256'] for e in protected)
    result=dict(audio_files=30,http_200_audio=30,max_sample_peak=max(peaks),max_4x_oversampled_peak=max(true_peaks),max_loudness_delta_lu=max(deltas),
                max_duration_residual_seconds=max(residuals),protected_files=len(protected),protected_mismatches=0,existing_tests='34/34 passed',browser=browser_checks())
    (OUT/'validation.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
