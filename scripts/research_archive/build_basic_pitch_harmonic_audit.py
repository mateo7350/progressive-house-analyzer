"""Build a standalone file:// human-audit page for raw Basic Pitch activity."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "basic_pitch_harmonic_poc_v1"


def main() -> None:
    data = json.loads((OUT / "audit_data.json").read_text(encoding="utf-8"))
    embedded = json.dumps(data, separators=(",", ":"))
    html = f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Basic Pitch — harmonic register audit</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#10131a;color:#e9edf4;font:14px system-ui,sans-serif}}main{{max-width:1500px;margin:auto;padding:24px}}h1{{font-size:21px;margin:0 0 6px}}p{{color:#aab4c3;margin:6px 0 16px}}button{{background:#283244;border:1px solid #506078;color:#fff;border-radius:5px;padding:7px 12px;cursor:pointer}}#current{{font-variant-numeric:tabular-nums;margin-left:10px;color:#cbd6e8}}#scroll{{overflow-x:auto;border:1px solid #2c3544;background:#161b25;margin-top:16px}}#timeline{{position:relative;min-width:100%;height:460px;cursor:crosshair}}canvas{{position:absolute;left:0;width:100%;pointer-events:none}}#wave{{top:34px;height:104px}}#low{{top:176px;height:92px}}#high{{top:304px;height:92px}}.lane-label{{position:absolute;left:8px;z-index:5;font-size:12px;font-weight:650;background:#10131ad9;padding:3px 6px;border-radius:3px}}#wl{{top:38px}}#ll{{top:180px;color:#f8bc66}}#hl{{top:308px;color:#78cbf6}}#playhead{{position:absolute;top:0;bottom:0;width:2px;background:#fff;z-index:10;pointer-events:none;box-shadow:0 0 5px #fff}}.q{{position:absolute;top:0;bottom:0;border-left:1px solid #6f7c94aa;z-index:3;pointer-events:none}}.q b{{position:absolute;top:5px;left:4px;font-size:11px;color:#c7d0dd;white-space:nowrap}}#summary{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:8px;margin-top:14px}}.card{{background:#1a202b;border:1px solid #2e394a;border-radius:6px;padding:9px;font-variant-numeric:tabular-nums}}.card strong{{display:block;font-size:12px;color:#b8c5d7;margin-bottom:4px}}small{{color:#8f9caf}}.legend{{display:flex;gap:16px;margin-top:10px;color:#aab4c3}}.swatch{{display:inline-block;width:10px;height:10px;margin-right:4px;border-radius:2px}}.low{{background:#f8bc66}}.high{{background:#78cbf6}}
</style><body><main>
<h1>Basic Pitch — raw pitch activation register audit</h1>
<p>Diagnostic only: no ON/OFF state, product score, or threshold. LOW = A0–B2; MID/HIGH = C3–C8. The split is solely a visualization aid.</p>
<audio id="audio" controls preload="metadata" src="{data['audio_relative_path']}"></audio> <button id="reset">RESET ZOOM</button><span id="current">0:00.0</span>
<div class="legend"><span><i class="swatch low"></i>LOW pitch activation</span><span><i class="swatch high"></i>MID/HIGH pitch activation</span><span>Wheel: horizontal zoom; Shift+wheel: horizontal scroll; click: seek</span></div>
<div id="scroll"><div id="timeline"><canvas id="wave"></canvas><canvas id="low"></canvas><canvas id="high"></canvas><div id="wl" class="lane-label">WAVEFORM</div><div id="ll" class="lane-label">LOW — RAW NOTE ACTIVATION</div><div id="hl" class="lane-label">MID/HIGH — RAW NOTE ACTIVATION</div><div id="playhead"></div></div></div>
<div id="summary"></div>
</main><script>const D={embedded}; const dur=D.duration_seconds, scroll=document.querySelector('#scroll'), tl=document.querySelector('#timeline'), audio=document.querySelector('#audio'), ph=document.querySelector('#playhead'), timeEl=document.querySelector('#current'); let zoom=1;
function fmt(t){{let m=Math.floor(t/60),s=(t%60).toFixed(1).padStart(4,'0');return m+':'+s}}
function width(){{return Math.max(scroll.clientWidth,Math.round(scroll.clientWidth*zoom))}}
function canvas(id,vals,color,fill){{let c=document.getElementById(id),r=c.getBoundingClientRect(),d=devicePixelRatio||1,w=Math.round(r.width*d),h=Math.round(r.height*d);c.width=w;c.height=h;let x=c.getContext('2d');x.clearRect(0,0,w,h);let mx=Math.max(...vals,1e-12);x.beginPath(); vals.forEach((v,i)=>{{let px=i/(vals.length-1)*w,py=h-(v/mx)*(h-8)-4;i?x.lineTo(px,py):x.moveTo(px,py)}});if(fill){{x.lineTo(w,h);x.lineTo(0,h);x.closePath();x.fillStyle=color+'55';x.fill();}}x.beginPath();vals.forEach((v,i)=>{{let px=i/(vals.length-1)*w,py=h-(v/mx)*(h-8)-4;i?x.lineTo(px,py):x.moveTo(px,py)}});x.strokeStyle=color;x.lineWidth=1.5*d;x.stroke()}}
function render(){{tl.style.width=width()+'px';document.querySelectorAll('.q').forEach(e=>e.remove());D.quadrature_starts_seconds.forEach((t,i)=>{{let e=document.createElement('div');e.className='q';e.style.left=(t/dur*100)+'%';e.innerHTML='<b>Q'+String(i+1).padStart(2,'0')+'</b>';tl.append(e)}});canvas('wave',D.waveform_abs_mean,'#9aa6b8',true);canvas('low',D.low_overview,'#f8bc66',true);canvas('high',D.mid_high_overview,'#78cbf6',true);update()}}
function update(){{let t=Math.min(audio.currentTime||0,dur);ph.style.left=(t/dur*100)+'%';timeEl.textContent=fmt(t)}}
audio.addEventListener('timeupdate',update);audio.addEventListener('seeked',update);audio.addEventListener('loadedmetadata',update);audio.addEventListener('play',()=>{{let f=()=>{{update();if(!audio.paused)requestAnimationFrame(f)}};requestAnimationFrame(f)}});
tl.addEventListener('click',e=>{{let r=tl.getBoundingClientRect();audio.currentTime=Math.max(0,Math.min(dur,(e.clientX-r.left)/r.width*dur));update()}});
scroll.addEventListener('wheel',e=>{{if(e.shiftKey){{scroll.scrollLeft+=e.deltaY; e.preventDefault();return}}e.preventDefault();let before=(scroll.scrollLeft+e.clientX-scroll.getBoundingClientRect().left)/tl.clientWidth;zoom=Math.max(1,Math.min(8,zoom*(e.deltaY<0?1.22:1/1.22)));render();scroll.scrollLeft=before*tl.clientWidth-(e.clientX-scroll.getBoundingClientRect().left)}} ,{{passive:false}});document.querySelector('#reset').onclick=()=>{{zoom=1;render();scroll.scrollLeft=0}};
let summary=document.querySelector('#summary');D.quadrature_summaries.forEach(q=>{{let e=document.createElement('div');e.className='card';e.innerHTML='<strong>Q'+String(q.quadrature).padStart(2,'0')+' — '+fmt(q.start_seconds)+'–'+fmt(q.end_seconds)+'</strong><small>LOW mean '+q.low_mean_note_activation.toFixed(4)+' · p90 '+q.low_p90_note_activation.toFixed(4)+'<br>MID/HIGH mean '+q.mid_high_mean_note_activation.toFixed(4)+' · p90 '+q.mid_high_p90_note_activation.toFixed(4)+'</small>';e.onclick=()=>{{audio.currentTime=q.start_seconds;update()}};summary.append(e)}});new ResizeObserver(render).observe(scroll);render();</script></body></html>"""
    (OUT / "audit.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()
