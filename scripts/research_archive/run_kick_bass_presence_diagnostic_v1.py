"""KICK/BASS PRESENCE diagnostic V1. Development-only; no model inference."""
from __future__ import annotations

import csv
import html
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import median_filter, uniform_filter1d


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "kick_bass_presence_diagnostic_v1"
ACTIVITY = ROOT / "output" / "unified_layer_map" / "activity_poc"
RHYTHMIC = ROOT / "output" / "rhythmic_layers_bakeoff1"

TRACKS = {
    "deadly_valentine": {"offset": 57.576848072562356, "audio": "../unified_layer_map/audio/deadly_valentine.wav"},
    "neurotransmitter": {"offset": 123.37553287981859, "audio": "../unified_layer_map/audio/neurotransmitter.wav"},
    "lane8": {"offset": 74.86823129251701, "audio": "../unified_layer_map/audio/lane8.wav"},
}

# Documented development sanity windows, never GT and never used for tuning.
WINDOWS = [
    ("neurotransmitter", "kick", "known_kick_active_pre_shared", 140.98529496345847, 156.59506692460863, "active"),
    ("neurotransmitter", "kick", "known_shared_low_after_kick_drop", 156.59506692460863, 172.2048388857588, "inactive"),
    ("lane8", "kick", "documented_low_end_before_break", 154.868231292517, 158.868231292517, "active"),
    ("lane8", "kick", "documented_low_end_break", 158.868231292517, 162.868231292517, "inactive"),
    ("lane8", "bass", "documented_low_end_before_break", 154.868231292517, 158.868231292517, "active"),
    ("lane8", "bass", "documented_low_end_break", 158.868231292517, 162.868231292517, "inactive"),
    ("deadly_valentine", "bass", "documented_pre_divergence", 111.67361405017414, 115.39481201427182, "active"),
    ("deadly_valentine", "bass", "documented_divergence_low_bass", 115.39481201427182, 119.11600997836949, "inactive"),
]


def resample_100ms(times, values, start, end):
    centers = np.arange(start + 0.05, end, 0.1)
    return centers, np.interp(centers, times, np.nan_to_num(values, nan=0.0))


def load_kick(track):
    z = np.load(ACTIVITY / f"{track}_kick_native.npz")
    t = z["times"]
    start, end = TRACKS[track]["offset"] + 2.0, t[-1]
    c, rms = resample_100ms(t, z["short_rms"], start, end)
    _, onset = resample_100ms(t, z["onset"], start, end)
    _, flux_low = resample_100ms(t, z["flux_low"], start, end)
    # Fixed 5 s median floor; contrast is descriptive, not a decision cutoff.
    local_floor = median_filter(rms, size=51, mode="nearest")
    contrast_db = 20 * np.log10((rms + 1e-8) / (local_floor + 1e-8))
    return {"track": track, "element": "kick", "time": c, "rms": rms,
            "onset": onset, "low_frequency_transient": flux_low,
            "local_contrast_db": contrast_db}


def load_bass(track):
    path = RHYTHMIC / "evidence" / "native" / f"{track}_bass.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    times = np.asarray([(r["time_start"] + r["time_end"]) / 2 for r in rows])
    # Source stems begin at track time zero; Unified Layer Map uses original track seconds.
    start = TRACKS[track]["offset"] + 2.0
    end = min(times[-1], {"deadly_valentine": 119.116, "neurotransmitter": 187.815, "lane8": 199.748}[track])
    c, rms = resample_100ms(times, np.asarray([r["rms"] for r in rows]), start, end)
    _, low = resample_100ms(times, np.asarray([r["lowband_energy"] for r in rows]), start, end)
    _, onset = resample_100ms(times, np.asarray([r["onset_strength"] for r in rows]), start, end)
    floor = median_filter(rms, size=51, mode="nearest")
    above_floor_db = 20 * np.log10((rms + 1e-8) / (floor + 1e-8))
    # Fixed 2 s continuity fraction; deliberately no attack/onset requirement for bass.
    persistence = uniform_filter1d((rms >= 0.5 * np.maximum(floor, 1e-8)).astype(float), size=21, mode="nearest")
    return {"track": track, "element": "bass", "time": c, "rms": rms,
            "onset": onset, "low_band_energy": low,
            "energy_above_floor_db": above_floor_db, "persistence_2s": persistence}


def robust_unit(values):
    all_values = np.concatenate([x[np.isfinite(x)] for x in values])
    lo, hi = np.percentile(all_values, [5, 95])
    return lo, hi


def scale(x, lo, hi):
    return np.clip((x - lo) / max(hi - lo, 1e-12), 0, 1)


def mean_in(data, start, end, key):
    mask = (data["time"] >= start) & (data["time"] < end)
    return float(np.mean(data[key][mask])) if mask.any() else float("nan")


def metrics(active, inactive):
    ratio = inactive / max(active, 1e-12)
    return {"active_mean": active, "inactive_mean": inactive,
            "relative_drop_pct": 100 * (1 - ratio), "contrast_ratio_active_inactive": active / max(inactive, 1e-12)}


def audit_html(payload):
    title = "KICK/BASS PRESENCE — Diagnostic V1"
    safe = json.dumps(payload, separators=(",", ":"))
    return f"""<!doctype html><meta charset=utf-8><title>{title}</title>
<style>body{{font:14px system-ui;background:#101217;color:#edf0f4;max-width:1100px;margin:auto;padding:20px}}select,audio{{width:100%;margin:8px 0}}.row{{height:48px;position:relative;background:#20242d;margin:10px 0;border-radius:5px;overflow:hidden}}.label{{position:absolute;z-index:3;left:8px;top:4px;text-shadow:0 1px #000}}canvas{{position:absolute;inset:0;width:100%;height:100%}}.mark{{position:absolute;top:0;bottom:0;width:2px;background:#ffd166;z-index:2}}small{{color:#bac3d1}}</style>
<h1>{title}</h1><p>Descriptivo: presencia provisional frente a RMS; no detector ni ground truth.</p>
<select id=track></select><audio id=audio controls></audio><div id=range></div><div id=rows></div>
<script>const D={safe},sel=document.querySelector('#track'),audio=document.querySelector('#audio'),rows=document.querySelector('#rows'),range=document.querySelector('#range');Object.keys(D).forEach(k=>sel.add(new Option(k,k)));function draw(canvas,a,color){{let x=canvas.getContext('2d'),w=canvas.width=canvas.clientWidth*devicePixelRatio,h=canvas.height=canvas.clientHeight*devicePixelRatio;x.scale(devicePixelRatio,devicePixelRatio);w=canvas.clientWidth;h=canvas.clientHeight;x.clearRect(0,0,w,h);x.strokeStyle=color;x.lineWidth=1.4;x.beginPath();a.forEach((v,i)=>{{let px=i*w/(a.length-1),py=h-6-v*(h-12);i?x.lineTo(px,py):x.moveTo(px,py)}});x.stroke()}}function render(){{let t=D[sel.value];audio.src=t.audio;range.textContent=`Timeline: ${{t.start.toFixed(3)}}–${{t.end.toFixed(3)}} s (original)`;rows.innerHTML='';[['KICK RMS','kick_rms','#9ab7ff'],['KICK PRESENCE','kick_presence','#46e0a8'],['BASS RMS','bass_rms','#ffb36b'],['BASS PRESENCE','bass_presence','#ff65a3']].forEach(([name,key,color])=>{{let r=document.createElement('div');r.className='row';r.innerHTML=`<span class=label>${{name}}</span><canvas></canvas>`;let c=r.querySelector('canvas');r.onclick=e=>{{let q=e.offsetX/r.clientWidth;audio.currentTime=(t.start+q*(t.end-t.start))-t.offset;}};rows.append(r);draw(c,t[key],color);t.windows.forEach(w=>{{let m=document.createElement('i');m.className='mark';m.title=w.label; m.style.left=((w.start-t.start)/(t.end-t.start)*100)+'%';r.append(m)}})}})}}sel.onchange=render;render();</script>"""


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    data = [load_kick(t) for t in TRACKS] + [load_bass(t) for t in TRACKS]
    kicks, basses = [d for d in data if d["element"] == "kick"], [d for d in data if d["element"] == "bass"]
    for key in ("onset", "low_frequency_transient", "local_contrast_db"):
        lo, hi = robust_unit([d[key] for d in kicks])
        for d in kicks: d[key + "_unit"] = scale(d[key], lo, hi)
    for d in kicks: d["presence"] = (d["onset_unit"] + d["low_frequency_transient_unit"] + d["local_contrast_db_unit"]) / 3
    for key in ("low_band_energy", "energy_above_floor_db", "persistence_2s"):
        lo, hi = robust_unit([d[key] for d in basses])
        for d in basses: d[key + "_unit"] = scale(d[key], lo, hi)
    for d in basses: d["presence"] = (d["low_band_energy_unit"] + d["energy_above_floor_db_unit"] + d["persistence_2s_unit"]) / 3
    by_key = {(d["track"], d["element"]): d for d in data}
    rows = []
    for d in data:
        for i, time in enumerate(d["time"]):
            row = {"track": d["track"], "element": d["element"], "time_s": float(time), "stem_rms": float(d["rms"][i]), "presence_evidence": float(d["presence"][i])}
            for key in ("onset", "low_frequency_transient", "local_contrast_db", "low_band_energy", "energy_above_floor_db", "persistence_2s"):
                if key in d: row[key] = float(d[key][i])
            rows.append(row)
    fields = sorted({k for row in rows for k in row})
    with (OUT / "signals.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    comparisons, win_rows = [], []
    for track in TRACKS:
        for element in ("kick", "bass"):
            pair = [w for w in WINDOWS if w[0] == track and w[1] == element]
            d = by_key[(track, element)]
            for w in pair:
                vals = {"track": track, "element": element, "window": w[2], "start_s": w[3], "end_s": w[4], "role": w[5],
                        "stem_rms_mean": mean_in(d, w[3], w[4], "rms"), "presence_mean": mean_in(d, w[3], w[4], "presence")}
                win_rows.append(vals)
            if len(pair) == 2:
                a, b = pair
                comparisons.append({"track": track, "element": element, "active_window": a[2], "inactive_window": b[2],
                                    "rms": metrics(mean_in(d,a[3],a[4],"rms"), mean_in(d,b[3],b[4],"rms")),
                                    "presence": metrics(mean_in(d,a[3],a[4],"presence"), mean_in(d,b[3],b[4],"presence")),
                                    "pearson_presence_rms": float(np.corrcoef(d["rms"], d["presence"])[0,1]),
                                    "rms_dynamic_range_p95_p5": float(np.percentile(d["rms"],95)/max(np.percentile(d["rms"],5),1e-12)),
                                    "presence_dynamic_range_p95_p5": float(np.percentile(d["presence"],95)/max(np.percentile(d["presence"],5),1e-12))})
    with (OUT / "diagnostic_windows.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(win_rows[0])); w.writeheader(); w.writerows(win_rows)
    payload = {}
    for track, info in TRACKS.items():
        k, b = by_key[(track,"kick")], by_key[(track,"bass")]
        start, end = max(k["time"][0], b["time"][0]), min(k["time"][-1], b["time"][-1])
        grid = np.arange(start, end, 0.1)
        payload[track] = {"audio": info["audio"], "offset": info["offset"], "start": float(start), "end": float(end),
          "kick_rms": np.interp(grid,k["time"],k["rms"]).tolist(), "kick_presence": np.interp(grid,k["time"],k["presence"]).tolist(),
          "bass_rms": np.interp(grid,b["time"],b["rms"]).tolist(), "bass_presence": np.interp(grid,b["time"],b["presence"]).tolist(),
          "windows": [{"label":x[2],"start":x[3],"end":x[4]} for x in WINDOWS if x[0]==track]}
    (OUT / "audit.html").write_text(audit_html(payload), encoding="utf-8")
    lines = ["# KICK/BASS PRESENCE — Diagnostic V1", "", "Development diagnostic only. No separators or models were rerun; no thresholds were chosen.", "", "## Fixed representation", "- Resolution: 100 ms, using existing native stem evidence.", "- Local context: 5 s median RMS floor (51 frames).", "- KICK presence: equal mean of globally robust-normalized onset, low-band spectral flux, and RMS/floor contrast.", "- BASS presence: equal mean of globally robust-normalized low-band energy, RMS/floor contrast, and 2 s continuity; onset is recorded but not required.", "- Global robust normalization is p5–p95 over all three tracks per component; no per-track normalization or sweep.", "", "## Window comparisons"]
    for c in comparisons:
        lines += [f"### {c['track']} / {c['element']}", f"- RMS drop: {c['rms']['relative_drop_pct']:.1f}% (contrast {c['rms']['contrast_ratio_active_inactive']:.2f}x)", f"- Presence drop: {c['presence']['relative_drop_pct']:.1f}% (contrast {c['presence']['contrast_ratio_active_inactive']:.2f}x)", f"- Pearson presence vs RMS: {c['pearson_presence_rms']:.3f}; dynamic range p95/p5 RMS {c['rms_dynamic_range_p95_p5']:.2f}x vs presence {c['presence_dynamic_range_p95_p5']:.2f}x."]
    lines += ["", "## Interpretation", "- Neuro KICK is the known shared-low-tone sanity case; contrast is descriptive and does not certify a physical source.", "- Lane8 break and Deadly divergence are documented development references, not independent perceptual ground truth.", "- A high RMS / low perceptual-presence Lane8 timestamp is not independently documented in the existing artifacts; this POC does not invent one.", "- Any residual shared low-band material is a stem limitation candidate, not proof that postprocessing can repair it."]
    (OUT / "report.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    print(json.dumps(comparisons, indent=2))


if __name__ == "__main__":
    main()
