"""PAD FUNCTION V1.1 temporal-stability candidate.

Consumes frozen V1 states/evidence only.  It writes a separate diagnostic
output and does not alter PAD V1, its evidence, rule, features, or audio.
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "pad_v1" / "summary.csv"
OUT = ROOT / "output" / "pad_v1_1_temporal"
STATES = ("PAD_CANDIDATE", "UNCERTAIN", "NOT_PAD")
PERSISTENCE_BEATS = 4  # One fixed musical bar; not tuned or varied.


def load() -> dict[str, list[dict]]:
    tracks: dict[str, list[dict]] = defaultdict(list)
    with SOURCE.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            for key in ("beat_index", "beat_start_seconds", "beat_end_seconds", "pad_evidence_v1"):
                row[key] = float(row[key])
            tracks[row["track"]].append(row)
    return dict(tracks)


def stable_states(v1: list[str]) -> list[str]:
    """Confirm state changes only after four contiguous new-state beat cells.

    On confirmation, the confirmed state is assigned back to the true start of
    its source run, so no boundary is delayed.  Short candidate runs remain the
    previous confirmed state.  This is symmetric for all three states.
    """
    out = [v1[0]] * len(v1)
    current, pos = v1[0], 1
    while pos < len(v1):
        end = pos + 1
        while end < len(v1) and v1[end] == v1[pos]:
            end += 1
        candidate = v1[pos]
        if candidate == current:
            out[pos:end] = [current] * (end - pos)
        elif end - pos >= PERSISTENCE_BEATS:
            out[pos:end] = [candidate] * (end - pos)
            current = candidate
        else:
            out[pos:end] = [current] * (end - pos)
        pos = end
    return out


def segments(rows: list[dict], states: list[str]) -> list[dict]:
    out, start = [], 0
    for i in range(1, len(states) + 1):
        if i == len(states) or states[i] != states[start]:
            out.append({"start_index": start, "end_index": i - 1, "state": states[start],
                        "start_seconds": rows[start]["beat_start_seconds"], "end_seconds": rows[i - 1]["beat_end_seconds"],
                        "duration_seconds": rows[i - 1]["beat_end_seconds"] - rows[start]["beat_start_seconds"],
                        "duration_beats": i - start})
            start = i
    return out


def short_reversals(segs: list[dict]) -> int:
    patterns = {
        ("PAD_CANDIDATE", "UNCERTAIN", "PAD_CANDIDATE"),
        ("NOT_PAD", "UNCERTAIN", "NOT_PAD"),
        ("PAD_CANDIDATE", "NOT_PAD", "PAD_CANDIDATE"),
        ("NOT_PAD", "PAD_CANDIDATE", "NOT_PAD"),
    }
    return sum((a["state"], b["state"], c["state"]) in patterns and b["duration_beats"] < PERSISTENCE_BEATS
               for a, b, c in zip(segs, segs[1:], segs[2:]))


def metrics(track: str, rows: list[dict], version: str, state: list[str]) -> tuple[dict, list[dict]]:
    segs = segments(rows, state)
    duration = rows[-1]["beat_end_seconds"] - rows[0]["beat_start_seconds"]
    durations_s = [s["duration_seconds"] for s in segs]
    # Match the pre-existing fragmentation diagnostic: express a segment in
    # beat-equivalent time using the track's median beat duration.  This keeps
    # the V1/V1.1 <1-bar comparison on the same reported scale.
    median_beat_seconds = statistics.median(row["beat_end_seconds"] - row["beat_start_seconds"] for row in rows)
    durations_b = [duration / median_beat_seconds for duration in durations_s]
    totals = {name: sum(s["duration_seconds"] for s in segs if s["state"] == name) for name in STATES}
    result = {
        "version": version, "track": track, "duration_seconds": duration, "duration_beats": len(rows),
        "segments": len(segs), "median_segment_seconds": statistics.median(durations_s),
        "median_segment_beats": statistics.median(durations_b), "segments_lt_1_bar": sum(x < PERSISTENCE_BEATS for x in durations_b),
        "pct_segments_lt_1_bar": sum(x < PERSISTENCE_BEATS for x in durations_b) / len(segs),
        "changes_per_minute": (len(segs) - 1) / (duration / 60), "short_reversals": short_reversals(segs),
        **{f"{name.lower()}_duration_seconds": totals[name] for name in STATES},
        **{f"{name.lower()}_segments": sum(s["state"] == name for s in segs) for name in STATES},
    }
    return result, segs


def boundary_candidates(track: str, segs: list[dict]) -> list[dict]:
    result = []
    for left, right in zip(segs, segs[1:]):
        direction = "TO_PAD_CANDIDATE" if right["state"] == "PAD_CANDIDATE" else "FROM_PAD_CANDIDATE" if left["state"] == "PAD_CANDIDATE" else "OTHER"
        if direction != "OTHER":
            result.append({"track": track, "boundary_seconds": right["start_seconds"], "previous_state": left["state"],
                           "new_state": right["state"], "direction": direction,
                           "adjacent_min_beats": min(left["duration_beats"], right["duration_beats"])})
    return result


def make_audit(tracks: list[dict], selected: list[dict]) -> str:
    payload = json.dumps({"tracks": tracks, "boundaries": selected}, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html><html lang=\"es\"><meta charset=\"utf-8\"><title>PAD V1.1 temporal stability audit</title>
<style>body{{font:16px system-ui;max-width:980px;margin:auto;padding:22px;background:#10131b;color:#eef3ff}}select,audio{{width:100%;margin:9px 0}}button{{font:inherit;padding:9px 13px;border:1px solid #536788;border-radius:7px;background:#202a3c;color:#f4f7ff;cursor:pointer;margin:4px}}button.active{{outline:3px solid #fff}}.timeline{{height:82px;display:flex;position:relative;border:1px solid #435270;border-radius:8px;overflow:hidden;cursor:crosshair;margin-top:12px}}.seg{{border:0;border-right:1px solid #10131b;min-width:2px}}.pad{{background:#81e5b1}}.unc{{background:#ffd27c}}.not{{background:#ee8a8a}}.head{{position:absolute;z-index:3;top:0;bottom:0;width:3px;background:white;box-shadow:0 0 6px white;pointer-events:none;transform:translateX(-50%)}}.axis{{display:flex;justify-content:space-between;font-size:12px;color:#b8c5dd}}.time{{font-weight:bold;margin:7px 0}}.card{{border:1px solid #435270;border-radius:9px;padding:14px;margin:12px 0}}.mini{{height:34px;position:relative;background:#36465a;margin:9px 0}}.before{{position:absolute;left:0;top:0;bottom:0;width:50%;background:#7c8796}}.after{{position:absolute;right:0;top:0;bottom:0;width:50%;background:#a37a42}}.mark{{position:absolute;left:50%;top:0;bottom:0;width:3px;background:#fff}}small{{color:#b8c5dd}}details{{margin-top:18px}}canvas{{width:100%;height:130px;background:#0d111a}}</style>
<h1>PAD V1.1 — temporal stability candidate</h1><p><small>Visual/auditory diagnostic only. Evidence remains original V1; V1.1 changes only the displayed discrete state.</small></p><label>Track <select id=track></select></label><audio id=audio controls preload=metadata></audio><p><button id=v1>V1 original</button><button id=v11 class=active>V1.1 stable</button></p><div id=timeline class=timeline></div><div class=axis><span id=start></span><span id=end></span></div><div class=time>Tiempo actual: <span id=time>0:00.0</span></div><h2>Fronteras V1.1 para audición</h2><div id=boundaries></div>
<details><summary>Technical evidence: original V1</summary><small>Original `pad_evidence_v1`; unchanged by V1.1.</small><canvas id=evidence width=900 height=130></canvas></details>
<script>const D={payload},$=q=>document.querySelector(q),sel=$('#track'),a=$('#audio'),line=$('#timeline');let mode='v11',frame=null;D.tracks.forEach((t,i)=>sel.add(new Option(t.track,i)));function t(){{return D.tracks[+sel.value]}}function b(){{let x=t();return {{start:x.start,end:x.end}}}}function fmt(x){{let m=Math.floor(x/60),s=x-m*60;return `${{m}}:${{s.toFixed(1).padStart(4,'0')}}`}}function evidence(){{let x=t(),c=$('#evidence'),g=c.getContext('2d');g.clearRect(0,0,c.width,c.height);g.strokeStyle='#fff';g.beginPath();x.evidence_original_v1.forEach((v,i)=>{{let X=14+(c.width-28)*i/(x.evidence_original_v1.length-1),Y=12+(c.height-24)*(1-v);i?g.lineTo(X,Y):g.moveTo(X,Y)}});g.stroke()}}function render(){{let x=t(),z=b(),states=mode==='v11'?x.v11:x.v1;line.innerHTML='';let start=0;for(let i=1;i<=states.length;i++)if(i===states.length||states[i]!==states[start]){{let q=document.createElement('i'),d=x.ends[i-1]-x.starts[start];q.className='seg '+(states[start]==='PAD_CANDIDATE'?'pad':states[start]==='UNCERTAIN'?'unc':'not');q.style.flexGrow=d;line.append(q);start=i}}let h=document.createElement('i');h.className='head';h.id='head';line.append(h);$('#start').textContent=z.start.toFixed(3)+' s';$('#end').textContent=z.end.toFixed(3)+' s';sync();renderBoundaries();evidence()}}function sync(){{let z=b(),master=z.start+(a.currentTime||0),p=Math.max(0,Math.min(1,(master-z.start)/(z.end-z.start)));let h=$('#head');if(h)h.style.left=`${{p*100}}%`;$('#time').textContent=fmt(master)}}function tick(){{sync();if(!a.paused&&!a.ended)frame=requestAnimationFrame(tick);else frame=null}}function playLoop(){{if(frame)cancelAnimationFrame(frame);frame=requestAnimationFrame(tick)}}function renderBoundaries(){{let x=t(),root=$('#boundaries');root.innerHTML='';D.boundaries.filter(q=>q.track===x.track).forEach(q=>{{let d=document.createElement('section');d.className='card';d.innerHTML=`<b>${{q.previous_state}} → ${{q.new_state}}</b><br><small>frontera ${{q.boundary_seconds.toFixed(3)}} s · ±5 s</small><div class=mini><i class=before></i><i class=after></i><i class=mark></i></div><button>▶ reproducir</button>`;d.querySelector('button').onclick=()=>{{a.currentTime=Math.max(0,q.boundary_seconds-x.start-5);a.play().catch(()=>{{}});let stop=()=>{{if(a.currentTime>=q.boundary_seconds-x.start+5){{a.pause();a.removeEventListener('timeupdate',stop)}}}};a.addEventListener('timeupdate',stop)}};root.append(d)}})}}$('#v1').onclick=()=>{{mode='v1';$('#v1').classList.add('active');$('#v11').classList.remove('active');render()}};$('#v11').onclick=()=>{{mode='v11';$('#v11').classList.add('active');$('#v1').classList.remove('active');render()}};line.onclick=e=>{{let r=line.getBoundingClientRect(),z=b(),p=Math.max(0,Math.min(1,(e.clientX-r.left)/r.width));a.currentTime=p*(z.end-z.start);sync()}};a.addEventListener('play',playLoop);a.addEventListener('pause',sync);a.addEventListener('seeking',sync);a.addEventListener('timeupdate',sync);a.addEventListener('loadedmetadata',sync);sel.onchange=()=>{{a.src=t().audio;a.currentTime=0;render()}};a.src=t().audio;render();</script></html>"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    source = load()
    all_summary, v1_csv, v11_csv, tracks, boundaries = [], [], [], [], []
    for track, rows in source.items():
        v1 = [row["state"] for row in rows]
        v11 = stable_states(v1)
        one, one_segments = metrics(track, rows, "V1", v1)
        eleven, eleven_segments = metrics(track, rows, "V1_1", v11)
        all_summary.extend((one, eleven))
        for segment in one_segments: v1_csv.append({"track": track, "version": "V1", **segment})
        for segment in eleven_segments: v11_csv.append({"track": track, "version": "V1_1", **segment})
        tracks.append({"track": track, "audio": f"../unified_layer_map/audio/{track}.wav", "start": rows[0]["beat_start_seconds"], "end": rows[-1]["beat_end_seconds"],
                       "starts": [r["beat_start_seconds"] for r in rows], "ends": [r["beat_end_seconds"] for r in rows], "v1": v1, "v11": v11,
                       "evidence_original_v1": [r["pad_evidence_v1"] for r in rows]})
        boundaries.extend(boundary_candidates(track, eleven_segments))
    for direction in ("TO_PAD_CANDIDATE", "FROM_PAD_CANDIDATE"):
        pool = [x for x in boundaries if x["direction"] == direction]
        pool.sort(key=lambda x: (x["adjacent_min_beats"], x["track"], x["boundary_seconds"]))
        for x in pool[:5]: x["selected_for_audit"] = True
    selected = [x for x in boundaries if x.get("selected_for_audit")]
    with (OUT / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=all_summary[0].keys()); writer.writeheader(); writer.writerows(all_summary)
    for path, rows in ((OUT / "state_segments_v1.csv", v1_csv), (OUT / "state_segments_v1_1.csv", v11_csv)):
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
    (OUT / "audit.html").write_text(make_audit(tracks, selected), encoding="utf-8")
    v1_rows = [x for x in all_summary if x["version"] == "V1"]
    v11_rows = [x for x in all_summary if x["version"] == "V1_1"]
    total_duration = sum(x["duration_seconds"] for x in v1_rows)
    agg = lambda xs, key: sum(x[key] for x in xs)
    v1_segments, v11_segments = agg(v1_rows, "segments"), agg(v11_rows, "segments")
    v1_changes, v11_changes = v1_segments - len(source), v11_segments - len(source)
    v1_short, v11_short = agg(v1_rows, "segments_lt_1_bar"), agg(v11_rows, "segments_lt_1_bar")
    state_lines = "\n".join(f"- {name}: V1 {agg(v1_rows, name.lower() + '_duration_seconds'):.3f} s → V1.1 {agg(v11_rows, name.lower() + '_duration_seconds'):.3f} s" for name in STATES)
    surviving = {name: agg(v11_rows, name.lower() + "_duration_seconds") for name in STATES}
    collapsed = any(value == 0 for value in surviving.values())
    reduction = 1 - v11_segments / v1_segments
    decision = "A) TEMPORAL_STABILITY_IMPROVED" if reduction >= .30 and not collapsed else "C) OVER_SMOOTHED" if collapsed else "B) PARTIAL_IMPROVEMENT" if reduction > 0 else "D) NO_IMPROVEMENT"
    report = f"""# PAD FUNCTION V1.1 — temporal stability candidate

V1.1 is a separate display-state diagnostic. It reads frozen V1 states and
applies only the fixed one-bar (four beat-cell) persistence rule. It preserves
the exact original V1 evidence array; no feature, weight, threshold, training,
or feedback adjustment was made.

## Aggregate comparison

- V1 segments: {v1_segments}; V1.1 segments: {v11_segments}; reduction {reduction:.1%}.
- V1 changes/min: {v1_changes / (total_duration / 60):.3f}; V1.1 changes/min: {v11_changes / (total_duration / 60):.3f}.
- V1 <1 bar: {v1_short}/{v1_segments} ({v1_short/v1_segments:.1%}); V1.1 <1 bar: {v11_short}/{v11_segments} ({v11_short/v11_segments:.1%}).
- V1 short reversals: {agg(v1_rows, 'short_reversals')}; V1.1 short reversals: {agg(v11_rows, 'short_reversals')}.
- Boundaries eliminated: {v1_changes - v11_changes}; displaced: 0 (confirmed boundaries are retrospectively placed at the original run start).

## State occupancy

{state_lines}

No state category collapsed: **{not collapsed}**.

## Decision

**{decision}**. This speaks only to temporal representation coherence, not
PAD detection accuracy or musical ground truth.  The audit defaults to V1.1,
can toggle V1/V1.1, and exposes up to five stable PAD entries and exits for
±5-second listening.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"v1_segments": v1_segments, "v11_segments": v11_segments, "decision": decision, "audit_boundaries": len(selected)}))


if __name__ == "__main__":
    main()
