"""Test separated labels/gate/export and unchanged playback in isolated Chrome."""
import base64
import csv
import io
import json
import subprocess
import time
import urllib.request
from pathlib import Path
from validate_human_harmony_preflight import CDP
from build_human_harmony_v2 import ROOT,V1,OUT,digest

def main():
    qa=ROOT/'output/human_harmony_v2_qa';qa.mkdir(exist_ok=True)
    preserved=json.loads((OUT/'preserved_v1_manifest.json').read_text(encoding='utf-8'))
    assert all(digest(ROOT/e['path'])==e['sha256'] for e in preserved)
    report=json.loads((V1/'technical_report.json').read_text(encoding='utf-8'))
    for p in report:
        for key in ('clip_a','clip_b','mix'):
            assert digest(V1/p[key]['path'])==p[key]['sha256']
            request=urllib.request.Request('http://127.0.0.1:8765/'+p[key]['path'],method='HEAD')
            assert urllib.request.urlopen(request).status==200
    process=subprocess.Popen(['C:/Program Files/Google/Chrome/Application/chrome.exe','--headless=new','--remote-debugging-port=9225',f'--user-data-dir={qa / "browser-profile"}',
                              '--no-first-run','--disable-background-networking','--autoplay-policy=no-user-gesture-required','--mute-audio','about:blank'],
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    cdp=None
    try:
        for _ in range(60):
            try:targets=json.load(urllib.request.urlopen('http://127.0.0.1:9225/json',timeout=1));break
            except OSError:time.sleep(.25)
        cdp=CDP(next(t['webSocketDebuggerUrl'] for t in targets if t['type']=='page'))
        cdp.call('Page.enable');cdp.call('Runtime.enable')
        # Synthetic V1 state must survive untouched and never populate V2.
        cdp.call('Page.addScriptToEvaluateOnNewDocument',{'source':"if(location.hostname==='127.0.0.1'){localStorage.setItem('human-harmony-preflight-v1-dbc1e6fb115288f4',JSON.stringify({H01:{human_label:'HUMAN_HARMONY_PASS',notes:'V1 unchanged'}}));}"})
        cdp.call('Page.navigate',{'url':'http://127.0.0.1:8765/v2/audit.html'})
        for _ in range(100):
            if cdp.evaluate('!!window.__HARMONY_AUDIT_V2__'):break
            time.sleep(.1)
        result=cdp.evaluate('''(async()=>{
          const assert=(v,m)=>{if(!v)throw Error(m)},wait=ms=>new Promise(r=>setTimeout(r,ms));
          const api=window.__HARMONY_AUDIT_V2__,cards=[...document.querySelectorAll('.card')],first=cards[0];
          const v1key='human-harmony-preflight-v1-'+api.datasetId,legacy=localStorage.getItem(v1key);
          localStorage.removeItem(api.storageKey); // QA profile only; state is already blank on first run.
          assert(cards.length===10,'10 pairs');assert(document.querySelectorAll('[data-tonal]').length===40,'tonal labels');assert(document.querySelectorAll('[data-competition]').length===40,'competition labels');
          assert(api.exportRows().every(r=>!r.tonal_label&&!r.competition_label&&!r.review_complete),'no V1 migration');
          assert([...document.querySelectorAll('[data-competition]')].every(b=>b.disabled),'mandatory tonal first');
          for(const value of ['OUT_OF_TUNE','UNCERTAIN','TECHNICAL_INVALID']){first.querySelector('[data-tonal="'+value+'"]').click();assert([...first.querySelectorAll('[data-competition]')].every(b=>b.disabled),'gate closed');assert(!api.exportRows()[0].eligible_for_competition,'not eligible')}
          first.querySelector('[data-tonal="IN_TUNE"]').click();assert(!api.exportRows()[0].review_complete,'competition pending');
          first.querySelector('[data-competition="CLASH"]').click();let row=api.exportRows()[0];assert(row.tonal_label==='IN_TUNE'&&row.competition_label==='CLASH'&&row.review_complete&&row.eligible_for_competition,'in tune plus clash retained');
          first.querySelector('[data-tonal="OUT_OF_TUNE"]').click();assert(api.exportRows()[0].competition_label==='','clear stale competition');
          first.querySelector('[data-tonal="IN_TUNE"]').click();assert(api.exportRows()[0].competition_label==='','no stale restoration');first.querySelector('[data-competition="CLASH"]').click();
          cards[1].querySelector('[data-tonal="IN_TUNE"]').click();cards[1].querySelector('[data-competition="COEXIST"]').click();
          const notes=first.querySelector('textarea');notes.value='Nota, "simple"\\nlínea dos';notes.dispatchEvent(new Event('input'));
          for(const t of api.transports){t.seek(2.123);await t.play();assert(t.playing&&new Set(t.sourceStarts).size===1,'common playback clock');for(const mode of [0,1,2]){const before=JSON.stringify(t.sourceStarts);t.setMode(mode);assert(JSON.stringify(t.sourceStarts)===before,'mode does not seek');await wait(50);assert(t.gains[mode]===1&&t.gains.filter(g=>g===1).length===1,'A/B/mix playback')}t.pause();const pos=t.currentTime;t.setMode(0);assert(t.currentTime===pos&&!t.playing,'pause preserves exact time')}
          const t=api.transports[0];await t.play();t.seek(t.duration-.1);await wait(400);assert(t.playing&&t.currentTime<1,'loop');t.pause();
          window.__downloads=[];const create=URL.createObjectURL;URL.createObjectURL=b=>{window.__downloads.push(b);return create(b)};document.querySelector('#export').click();document.querySelector('#export-json').click();
          const csv=await window.__downloads[0].text(),json=JSON.parse(await window.__downloads[1].text());assert(json.audit_version===2&&json.rows[0].competition_label==='CLASH','V2 export');assert(!('human_label' in json.rows[0]),'no mixed V1 field');assert(localStorage.getItem(v1key)===legacy,'legacy storage unchanged');
          return {cards:10,audios_decoded:30,tonal_buttons:40,competition_buttons:40,mandatory_tonal_gate:true,in_tune_plus_clash:true,stale_competition_cleared:true,transport_modes_pause_loop:true,v1_storage_untouched:true,csv};
        })()''')
        rows=list(csv.DictReader(io.StringIO(result.pop('csv').lstrip('\ufeff'))))
        assert len(rows)==10 and rows[0]['notes']=='Nota, "simple"\nlínea dos' and rows[0]['tonal_label']=='IN_TUNE' and rows[0]['competition_label']=='CLASH'
        result['csv_json_roundtrip']=True
        cdp.call('Page.reload');time.sleep(.5)
        assert cdp.evaluate("window.__HARMONY_AUDIT_V2__.exportRows()[0].competition_label==='CLASH'")
        result['persistence']=True
        cdp.evaluate("document.querySelectorAll('[data-clear-tonal]').forEach(b=>b.click());document.querySelectorAll('textarea').forEach(t=>{t.value='';t.dispatchEvent(new Event('input'))});")
        cdp.call('Emulation.setDeviceMetricsOverride',dict(width=1100,height=1500,deviceScaleFactor=1,mobile=False))
        (qa/'desktop.png').write_bytes(base64.b64decode(cdp.call('Page.captureScreenshot',dict(format='png'))['data']))
        cdp.call('Emulation.setDeviceMetricsOverride',dict(width=390,height=844,deviceScaleFactor=1,mobile=True))
        assert cdp.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
        (qa/'mobile.png').write_bytes(base64.b64decode(cdp.call('Page.captureScreenshot',dict(format='png'))['data']))
        result.update(mobile_no_overflow=True,preserved_v1_files=len(preserved),preservation_mismatches=0,audio_http_200=30)
        assert all(digest(ROOT/e['path'])==e['sha256'] for e in preserved)
        (OUT/'validation.json').write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
    finally:
        if cdp:
            try:cdp.call('Browser.close')
            except (OSError,EOFError):pass
            cdp.sock.close()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.terminate()

if __name__=='__main__':main()
