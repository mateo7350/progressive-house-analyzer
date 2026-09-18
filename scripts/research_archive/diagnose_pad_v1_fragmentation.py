"""Read-only fragmentation diagnostic for frozen PAD FUNCTION V1 output.

This creates a separate listening audit and never changes PAD V1 evidence,
states, thresholds, smoothing, audio, or its existing audit.
"""
from __future__ import annotations

import csv
import html
import json
import statistics
from collections import defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "pad_v1" / "summary.csv"
OUT = ROOT / "output" / "pad_v1_fragmentation"
STATES = ("PAD_CANDIDATE", "UNCERTAIN", "NOT_PAD")
# Reporting-only definition: a small evidence crossing is <= 0.10 evidence
# change with one endpoint within 0.05 of the existing 0.65 PAD boundary.
SMALL_DELTA = 0.10
PAD_BOUNDARY = 0.65
PAD_NEAR_MARGIN = 0.05


def load() -> dict[str, list[dict]]:
    tracks: dict[str, list[dict]] = defaultdict(list)
    with SOURCE.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            for key in ("beat_index", "beat_start_seconds", "beat_end_seconds", "pad_evidence_v1"):
                row[key] = float(row[key])
            tracks[row["track"]].append(row)
    return dict(tracks)


def make_segments(rows: list[dict]) -> list[dict]:
    out, start = [], 0
    for i in range(1, len(rows) + 1):
        if i == len(rows) or rows[i]["state"] != rows[start]["state"]:
            out.append({
                "start_i": start, "end_i": i - 1, "state": rows[start]["state"],
                "start": rows[start]["beat_start_seconds"], "end": rows[i - 1]["beat_end_seconds"],
                "beats": i - start,
            })
            start = i
    return out


def boundary_rows(track: str, rows: list[dict], segments: list[dict]) -> list[dict]:
    by_start = {segment["start_i"]: n for n, segment in enumerate(segments)}
    out = []
    for i in range(1, len(rows)):
        if rows[i - 1]["state"] == rows[i]["state"]:
            continue
        left, right = segments[by_start[i] - 1], segments[by_start[i]]
        before, after = rows[i - 1]["pad_evidence_v1"], rows[i]["pad_evidence_v1"]
        delta = abs(after - before)
        near_pad_boundary = min(abs(before - PAD_BOUNDARY), abs(after - PAD_BOUNDARY)) <= PAD_NEAR_MARGIN
        small = delta <= SMALL_DELTA and near_pad_boundary
        direction = "TO_PAD_CANDIDATE" if right["state"] == "PAD_CANDIDATE" else "FROM_PAD_CANDIDATE" if left["state"] == "PAD_CANDIDATE" else "OTHER"
        out.append({
            "track": track, "boundary_seconds": rows[i]["beat_start_seconds"],
            "previous_state": left["state"], "new_state": right["state"],
            "evidence_before": before, "evidence_after": after, "evidence_delta": delta,
            "near_existing_pad_threshold": near_pad_boundary,
            "small_threshold_crossing": small,
            "left_segment_beats": left["beats"], "right_segment_beats": right["beats"],
            "adjacent_min_beats": min(left["beats"], right["beats"]),
            "direction": direction,
        })
    return out


def short_reversals(segments: list[dict]) -> list[dict]:
    patterns = {
        ("PAD_CANDIDATE", "UNCERTAIN", "PAD_CANDIDATE"),
        ("NOT_PAD", "UNCERTAIN", "NOT_PAD"),
        ("PAD_CANDIDATE", "NOT_PAD", "PAD_CANDIDATE"),
        ("NOT_PAD", "PAD_CANDIDATE", "NOT_PAD"),
    }
    return [
        {"pattern": " → ".join((a["state"], b["state"], c["state"])), "start": b["start"], "end": b["end"], "beats": b["beats"]}
        for a, b, c in zip(segments, segments[1:], segments[2:])
        if (a["state"], b["state"], c["state"]) in patterns and b["beats"] < 4
    ]


def write_audit(selected: list[dict]) -> None:
    payload = json.dumps(selected, ensure_ascii=False).replace("</", "<\\/")
    page = f"""<!doctype html><html lang=\"es\"><meta charset=\"utf-8\"><title>PAD V1 — Fragmentation listening audit</title>
<style>body{{font:16px system-ui;max-width:860px;margin:auto;padding:22px;background:#10131b;color:#eef3ff}}.warn{{color:#ffc96b}}.card{{border:1px solid #435270;border-radius:9px;padding:16px;margin:14px 0}}button{{font:inherit;padding:9px 13px;border:1px solid #536788;border-radius:7px;background:#202a3c;color:#f4f7ff;cursor:pointer;margin:5px 6px 0 0}}button.selected{{outline:3px solid white}}.local{{height:38px;background:#26354c;position:relative;margin:12px 0;border-radius:5px;overflow:hidden}}.before{{position:absolute;left:0;top:0;bottom:0;width:50%;background:#717b8c}}.after{{position:absolute;right:0;top:0;bottom:0;width:50%;background:#a17a42}}.marker{{position:absolute;left:50%;top:0;bottom:0;width:3px;background:white;box-shadow:0 0 6px white}}audio{{width:100%;margin-top:8px}}small{{color:#b8c5dd}}</style>
<h1>PAD V1 — Fragmentation listening audit</h1><p class=warn>Human sanity check only. No response changes PAD V1 or is ground truth.</p><div id=cards></div>
<script>const B={payload},K='pad_v1_fragmentation_human_sanity_check',root=document.querySelector('#cards');function saved(){{try{{return JSON.parse(localStorage.getItem(K)||'{{}}')}}catch(_){{return {{}}}}}}function render(){{root.innerHTML='';B.forEach((x,n)=>{{let d=document.createElement('section');d.className='card';d.innerHTML=`<b>${{n+1}}. ${{x.track}}</b><br><small>${{x.window_start.toFixed(3)}}–${{x.window_end.toFixed(3)}} s · frontera exacta ${{x.boundary_seconds.toFixed(3)}} s</small><p><b>${{x.previous_state}} → ${{x.new_state}}</b></p><div class=local><div class=before></div><div class=after></div><i class=marker title='Frontera exacta'></i></div><button class=play>▶ reproducir 5 s antes → 5 s después</button><audio controls preload=metadata src="${{x.audio}}"></audio><p>¿Escuchás que en ESTE punto entra o sale una capa sostenida de fondo?</p><div class=answers><button data=a>SÍ</button><button data=b>NO</button><button data=c>NO ESTOY SEGURO</button></div>`;let a=d.querySelector('audio'),stop=()=>{{if(a.currentTime>=x.window_end-x.track_start){{a.pause();a.removeEventListener('timeupdate',stop)}}}};d.querySelector('.play').onclick=()=>{{a.currentTime=x.window_start-x.track_start;a.addEventListener('timeupdate',stop);a.play().catch(()=>{{}})}};let old=saved()[x.id];d.querySelectorAll('[data]').forEach(q=>{{q.classList.toggle('selected',q.dataset.a===old);q.onclick=()=>{{let o=saved();o[x.id]={{track:x.track,boundary_seconds:x.boundary_seconds,previous_state:x.previous_state,new_state:x.new_state,answer:q.dataset.a,scope:'HUMAN_SANITY_CHECK_NOT_GROUND_TRUTH'}};localStorage.setItem(K,JSON.stringify(o));render()}}}});root.append(d)}})}}render();</script></html>"""
    (OUT / "audit.html").write_text(page, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tracks = load()
    summaries, all_boundaries, all_reversals = [], [], []
    for track, rows in tracks.items():
        segs = make_segments(rows)
        beat_seconds = [row["beat_end_seconds"] - row["beat_start_seconds"] for row in rows]
        unit = statistics.median(beat_seconds)
        durations = [s["end"] - s["start"] for s in segs]
        equivalent = [duration / unit for duration in durations]
        boundaries = boundary_rows(track, rows, segs)
        reversals = short_reversals(segs)
        all_boundaries.extend(boundaries)
        all_reversals.extend([{**r, "track": track} for r in reversals])
        summaries.append({
            "track": track, "duration_seconds": rows[-1]["beat_end_seconds"] - rows[0]["beat_start_seconds"],
            "duration_beats": len(rows), "median_beat_seconds": unit, "total_segments": len(segs),
            **{f"{state.lower()}_segments": sum(s["state"] == state for s in segs) for state in STATES},
            "median_segment_beats": statistics.median(equivalent), "median_segment_seconds": statistics.median(durations),
            "p25_segment_beats": statistics.quantiles(equivalent, n=4, method="inclusive")[0],
            "p25_segment_seconds": statistics.quantiles(durations, n=4, method="inclusive")[0],
            "minimum_segment_beats": min(equivalent), "minimum_segment_seconds": min(durations),
            "segments_lt_1_beat": sum(x < 1 for x in equivalent), "segments_lt_2_beats": sum(x < 2 for x in equivalent),
            "segments_lt_4_beats_1_bar": sum(x < 4 for x in equivalent),
            "segments_lt_2_bars": sum(x < 8 for x in equivalent), "segments_lt_4_bars": sum(x < 16 for x in equivalent),
            "state_changes_per_minute": (len(segs) - 1) / ((rows[-1]["beat_end_seconds"] - rows[0]["beat_start_seconds"]) / 60),
            "short_reversals_lt_1_bar": len(reversals),
        })
    all_boundaries.sort(key=lambda x: (x["track"], x["boundary_seconds"]))
    with (OUT / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=summaries[0].keys()); writer.writeheader(); writer.writerows(summaries)
    eligible = [b for b in all_boundaries if b["direction"] in {"TO_PAD_CANDIDATE", "FROM_PAD_CANDIDATE"}]
    selected = []
    for direction in ("TO_PAD_CANDIDATE", "FROM_PAD_CANDIDATE"):
        pool = [b for b in eligible if b["direction"] == direction]
        pool.sort(key=lambda b: (not b["small_threshold_crossing"], b["adjacent_min_beats"], b["evidence_delta"], b["track"], b["boundary_seconds"]))
        selected.extend(pool[:5])
    track_start = {track: rows[0]["beat_start_seconds"] for track, rows in tracks.items()}
    for n, item in enumerate(selected, 1):
        item["id"] = f"boundary_{n:02d}"
        item["track_start"] = track_start[item["track"]]
        item["window_start"] = max(track_start[item["track"]], item["boundary_seconds"] - 5)
        item["window_end"] = item["boundary_seconds"] + 5
        item["audio"] = f"../unified_layer_map/audio/{item['track']}.wav"
    selected_ids = {(item["track"], item["boundary_seconds"]): item["id"] for item in selected}
    for item in all_boundaries:
        item["selected_for_human_audit"] = (item["track"], item["boundary_seconds"]) in selected_ids
        item["human_audit_id"] = selected_ids.get((item["track"], item["boundary_seconds"]), "")
    fields = list(dict.fromkeys(key for item in all_boundaries for key in item))
    with (OUT / "boundaries.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(all_boundaries)
    write_audit(selected)
    total_segments = sum(row["total_segments"] for row in summaries)
    total_duration = sum(row["duration_seconds"] for row in summaries)
    short_bar = sum(row["segments_lt_4_beats_1_bar"] for row in summaries)
    short_2bar = sum(row["segments_lt_2_bars"] for row in summaries)
    short_4bar = sum(row["segments_lt_4_bars"] for row in summaries)
    small = [b for b in all_boundaries if b["small_threshold_crossing"]]
    deltas = [b["evidence_delta"] for b in all_boundaries]
    # The conclusion is descriptive: short fragments plus small existing-threshold
    # crossings diagnose discretization behavior, not a proposal to modify V1.
    decision = "B) STATE_DISCRETIZATION_FLICKER" if short_bar / total_segments >= 0.25 and len(small) / len(all_boundaries) >= 0.20 else "C) BOTH" if short_bar / total_segments >= 0.25 else "D) NO_FRAGMENTATION_PROBLEM"
    report = f"""# PAD V1 fragmentation diagnostic

Read-only analysis of frozen `output/pad_v1/summary.csv`. No PAD V1 evidence,
state, rule, thresholds, smoothing, audio, or existing audit was modified.

## Scale and definitions

One bar is four detector beat cells. Segment beat lengths are actual segment
seconds divided by that track's median beat duration. A reporting-only *small
threshold crossing* has evidence delta <= {SMALL_DELTA:.2f} and one adjacent
cell within {PAD_NEAR_MARGIN:.2f} of the existing PAD evidence threshold
{PAD_BOUNDARY:.2f}. This is not a new detector threshold.

## Aggregate

- Segments: {total_segments}; duration: {total_duration:.3f} s.
- State changes/minute: {(len(all_boundaries) / (total_duration / 60)):.3f}.
- Segments <1 bar: {short_bar}/{total_segments} ({short_bar / total_segments:.1%}).
- Segments <2 bars: {short_2bar}/{total_segments} ({short_2bar / total_segments:.1%}); <4 bars: {short_4bar}/{total_segments} ({short_4bar / total_segments:.1%}).
- Short reversals (<1 bar): {len(all_reversals)}.
- Small existing-threshold crossings: {len(small)}/{len(all_boundaries)} ({len(small) / len(all_boundaries):.1%}).
- Boundary evidence delta: median {statistics.median(deltas):.3f}; P25 {statistics.quantiles(deltas, n=4, method='inclusive')[0]:.3f}.

## Decision

**{decision}**. This result tests only whether ternary state changes fragment
the continuous evidence at the detector's beat-cell resolution. It does not
claim that any state boundary is a musical entry/exit, and the selected ten
boundaries require independent human listening.

## Short reversals

{json.dumps(all_reversals, ensure_ascii=False, indent=2)}
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"segments": total_segments, "boundaries": len(all_boundaries), "decision": decision, "selected_audit_boundaries": len(selected)}))


if __name__ == "__main__":
    main()
