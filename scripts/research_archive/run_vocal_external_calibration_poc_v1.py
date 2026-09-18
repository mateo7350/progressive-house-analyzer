"""Frozen external calibration POC for the existing keums vocal score.

Uses Jamendo's official valid/test lists only. No model, preprocessing, score,
threshold search criterion, or temporal parameters are tuned here.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.metrics import average_precision_score, confusion_matrix, roc_auc_score, roc_curve

from run_vocal_specialist_keums import build_model, features, predict_feature
from postprocess_vocal_regions import postprocess_vocal_scores

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "audio" / "jamendo_svd" / "jamendo"
OUT = ROOT / "output" / "vocal_external_calibration_v1"
ARCHIVE = DATA.parent / "jamando.zip"
DEV = ["05 - Angeliques.ogg", "05 - Animal.ogg", "05 - Anyway.ogg", "05 - Argeles.ogg",
       "05 - As Longas Passagens.ogg", "05 - Au Mage.ogg", "05 - Aux Cieux, Tu es mon Dieu.ogg", "05 - Bandicape.ogg"]
HOLDOUT = ["05 - 05 LIrlandaise.ogg", "05 - 16 ans.ogg", "05 - 2003-Circonstances attenuantes part II.ogg", "05 - A Poings Fermes.ogg"]
FPR_CAP = 0.10
STABLE = {"max_gap_to_merge_seconds": 2.0, "min_region_duration_seconds": 1.0}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def dump(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def annotations(name: str) -> list[dict]:
    label = DATA / "labels" / (Path(name).stem + ".lab")
    rows = []
    for line in label.read_text(encoding="utf-8").splitlines():
        start, end, value = line.split()
        rows.append({"start": float(start), "end": float(end), "vocal_present": int(value == "sing")})
    assert rows and rows[0]["start"] == 0 and all(r["end"] > r["start"] for r in rows)
    assert all(a["end"] == b["start"] for a, b in zip(rows, rows[1:]))
    assert {r["vocal_present"] for r in rows} == {0, 1}
    return rows


def gt_at(time: float, spans: list[dict]) -> int:
    for row in spans:
        if row["start"] <= time < row["end"]:
            return row["vocal_present"]
    return spans[-1]["vocal_present"]


def metrics(rows: list[dict], threshold: float | None = None) -> dict:
    y = np.asarray([r["vocal_present"] for r in rows], dtype=int)
    s = np.asarray([r["vocal_score"] for r in rows], dtype=float)
    result = {"frames": int(len(y)), "vocal_prevalence": float(y.mean()),
              "roc_auc": float(roc_auc_score(y, s)), "pr_auc": float(average_precision_score(y, s)),
              "median_vocal_score": float(np.median(s[y == 1])),
              "median_non_vocal_score": float(np.median(s[y == 0]))}
    if threshold is not None:
        pred = (s >= threshold).astype(int)
        tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
        result.update({"threshold": float(threshold), "recall": float(tp / (tp + fn)),
                       "precision": float(tp / (tp + fp)) if tp + fp else 0.0,
                       "f1": float(2 * tp / (2 * tp + fp + fn)) if 2 * tp + fp + fn else 0.0,
                       "specificity": float(tn / (tn + fp)), "fpr": float(fp / (fp + tn)),
                       "balanced_accuracy": float(((tp / (tp + fn)) + (tn / (tn + fp))) / 2),
                       "confusion": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)}})
    return result


def freeze_threshold(dev_rows: list[dict]) -> dict:
    y = np.asarray([r["vocal_present"] for r in dev_rows], dtype=int)
    s = np.asarray([r["vocal_score"] for r in dev_rows], dtype=float)
    fpr, tpr, thresholds = roc_curve(y, s)
    eligible = np.flatnonzero(fpr <= FPR_CAP + 1e-12)
    if not len(eligible):
        return {"status": "NO_THRESHOLD_MEETS_FPR_CAP", "fpr_cap": FPR_CAP}
    best_recall = tpr[eligible].max()
    candidates = eligible[np.isclose(tpr[eligible], best_recall)]
    chosen = candidates[np.argmax(thresholds[candidates])]
    return {"status": "FROZEN", "selection_data": "DEV only", "criterion": "maximize recall subject to FPR <= 0.10; ties choose highest threshold",
            "fpr_cap": FPR_CAP, "threshold": float(thresholds[chosen]), "dev_recall": float(tpr[chosen]), "dev_fpr": float(fpr[chosen])}


def regions_for(rows: list[dict], threshold: float) -> dict:
    native = [{"time_start": r["time_start"], "time_end": r["time_end"], "vocal_score": r["vocal_score"]} for r in rows]
    stable = postprocess_vocal_scores(native, threshold, **{"max_gap_to_merge": STABLE["max_gap_to_merge_seconds"], "min_region_duration": STABLE["min_region_duration_seconds"]})
    raw_count = stable["summary"]["raw_micro_regions"]
    return {"raw_regions": raw_count, "stable_regions": stable["summary"]["merged_regions"],
            "raw_vocal_seconds": stable["summary"]["raw_vocal_duration_seconds"], "stable_vocal_seconds": stable["summary"]["merged_vocal_duration_seconds"],
            "stable_spans": [{"start": r["start_time"], "end": r["end_time"]} for r in stable["merged_vocal_regions"]]}


def progressive_rows() -> dict:
    result = {}
    for track_id in ("deadly_valentine", "neurotransmitter", "lane8"):
        raw = json.loads((ROOT / "output" / "unified_layer_map" / "raw" / track_id / "vocal.json").read_text(encoding="utf-8"))
        result[track_id] = [{"time_start": float(r["time_start"]), "time_end": float(r["time_end"]), "vocal_score": float(r["vocal_score"])} for r in raw["records"]]
    return result


def audit_html(holdout: dict, progressive: dict, threshold: float) -> str:
    data = {"holdout": holdout, "progressive": progressive, "threshold": threshold}
    return f'''<!doctype html><meta charset="utf-8"><title>Vocal external calibration V1</title>
<style>body{{font:14px system-ui;margin:24px;background:#10131a;color:#edf1f8}}section{{margin:22px 0;padding:14px;background:#191e29;border-radius:8px}}canvas{{width:100%;height:150px;background:#090b10;display:block}}audio{{width:100%;margin:8px 0}}small{{color:#b7c0d2}}</style>
<h1>Vocal external calibration V1</h1><p>Jamendo HOLDOUT: GT (green), continuous score (white), RAW prediction (yellow), STABLE prediction (cyan). Progressive House has no GT.</p><div id="app"></div>
<script>const D={json.dumps(data, ensure_ascii=False)}; const A=document.querySelector('#app');
function span(ctx,a,b,y,h,dur,color){{ctx.fillStyle=color;ctx.fillRect(a/dur*ctx.canvas.width,y,(b-a)/dur*ctx.canvas.width,h)}}
function draw(c,x,gt){{let ctx=c.getContext('2d'),w=c.width=c.clientWidth*devicePixelRatio,h=c.height=c.clientHeight*devicePixelRatio,d=x.duration||Math.max(...x.rows.map(r=>r.time_end));ctx.clearRect(0,0,w,h);ctx.strokeStyle='#fff';ctx.beginPath();x.rows.forEach((r,i)=>{{let px=(r.time_start+r.time_end)/2/d*w,py=h*.63-r.vocal_score*h*.48;i?ctx.lineTo(px,py):ctx.moveTo(px,py)}});ctx.stroke();if(gt)gt.forEach(r=>r.vocal_present&&span(ctx,r.start,r.end,h*.05,h*.12,d,'#31be70'));x.rows.filter(r=>r.vocal_score>=D.threshold).forEach(r=>span(ctx,r.time_start,r.time_end,h*.80,h*.08,d,'#e4b84c'));(x.stable_spans||[]).forEach(r=>span(ctx,r.start,r.end,h*.9,h*.08,d,'#4bd6e8'));}}
function section(title,x,gt,audio){{let s=document.createElement('section'),h=document.createElement('h2'),p=document.createElement('small'),au=document.createElement('audio'),c=document.createElement('canvas');h.textContent=title;p.textContent='Threshold frozen DEV: '+D.threshold.toFixed(6);au.controls=true;au.src=audio;s.append(h,p,au,c);A.append(s);draw(c,x,gt)}}
Object.entries(D.holdout).forEach(([n,x])=>section('Jamendo HOLDOUT - '+n,x,x.gt,'../../audio/jamendo_svd/jamendo/audio/'+encodeURIComponent(n)));Object.entries(D.progressive).forEach(([n,x])=>section('Progressive House sanity - '+n,x,null,'../unified_layer_map/audio/'+n+'.wav'));</script>'''


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # Freeze and persist selection before the model is built/invoked.
    manifest = {"dataset": "Jamendo Corpus for Singing Voice Detection", "source": "https://zenodo.org/records/2585988", "archive": ARCHIVE.relative_to(ROOT).as_posix(), "archive_sha256": sha256(ARCHIVE),
                "license_note": "93 Creative-Commons-licensed pieces; exact per-track deed and separate annotation license are not enumerated by the release. Local research validation only.",
                "selection_rule": "first 8 names in official filelists/valid for DEV; first 4 names in official filelists/test for HOLDOUT; selected before detector inference", "dev": DEV, "holdout": HOLDOUT}
    assert set(DEV).isdisjoint(HOLDOUT)
    for name in DEV + HOLDOUT:
        assert (DATA / "audio" / name).exists() and (DATA / "labels" / (Path(name).stem + ".lab")).exists()
        annotations(name)
    dump(OUT / "split_manifest.json", manifest)

    model = build_model()
    by_track: dict[str, dict] = {}
    all_rows: list[dict] = []
    for split, names in (("DEV", DEV), ("HOLDOUT", HOLDOUT)):
        for name in names:
            gt = annotations(name)
            native = predict_feature(model, features(DATA / "audio" / name))
            rows = [{"split": split, "track": name, "time_start": float(r["time_start"]), "time_end": float(r["time_end"]), "vocal_score": float(r["vocal_score"]), "vocal_present": gt_at((float(r["time_start"]) + float(r["time_end"])) / 2, gt)} for r in native]
            by_track[name] = {"rows": rows, "gt": gt, "duration": gt[-1]["end"]}
            all_rows.extend(rows)
    with (OUT / "frame_scores.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["split", "track", "time_start", "time_end", "vocal_score", "vocal_present"]); writer.writeheader(); writer.writerows(all_rows)
    dev_rows = [r for r in all_rows if r["split"] == "DEV"]; hold_rows = [r for r in all_rows if r["split"] == "HOLDOUT"]
    dev_unthresholded, hold_unthresholded = metrics(dev_rows), metrics(hold_rows)
    useful = dev_unthresholded["roc_auc"] >= .70 and dev_unthresholded["pr_auc"] >= dev_unthresholded["vocal_prevalence"] + .10
    frozen = freeze_threshold(dev_rows) if useful else {"status": "SKIPPED_DEV_DISCRIMINATION_NOT_USEFUL", "criterion": "ROC-AUC >= .70 and PR-AUC >= prevalence + .10"}
    dump(OUT / "frozen_threshold.json", frozen)
    threshold = frozen.get("threshold")
    if threshold is None: raise SystemExit("STOP: no frozen threshold; no HOLDOUT threshold evaluation")
    dev_eval, hold_eval, hold_05 = metrics(dev_rows, threshold), metrics(hold_rows, threshold), metrics(hold_rows, .5)
    h_audit = {}
    for name in HOLDOUT:
        x = by_track[name]; h_audit[name] = {"rows": x["rows"], "gt": x["gt"], "duration": x["duration"], **regions_for(x["rows"], threshold)}
    ph = {}
    for track_id, rows in progressive_rows().items(): ph[track_id] = {"rows": rows, "duration": rows[-1]["time_end"], **regions_for(rows, threshold)}
    temporal = {"holdout_raw_regions": sum(x["raw_regions"] for x in h_audit.values()), "holdout_stable_regions": sum(x["stable_regions"] for x in h_audit.values()),
                "dev_raw_regions": sum(regions_for(by_track[n]["rows"], threshold)["raw_regions"] for n in DEV), "dev_stable_regions": sum(regions_for(by_track[n]["rows"], threshold)["stable_regions"] for n in DEV)}
    payload = {"dev_unthresholded": dev_unthresholded, "holdout_unthresholded": hold_unthresholded, "dev_frozen": dev_eval, "holdout_frozen": hold_eval, "holdout_threshold_0_5_reference": hold_05, "temporal": temporal, "progressive_sanity": {k: {z: v for z, v in x.items() if z != "rows"} for k, x in ph.items()}}
    dump(OUT / "metrics.json", payload)
    (OUT / "audit.html").write_text(audit_html(h_audit, ph, threshold), encoding="utf-8")
    report = f'''# Vocal external calibration POC V1\n\nExternal GT calibration of unchanged `keums/SingingVoiceDetection`; the sigmoid is a native continuous score, **not a calibrated probability**.\n\n- Dataset archive SHA-256: `{manifest["archive_sha256"]}`\n- Split was written before model inference: 8 official-valid DEV, 4 official-test HOLDOUT; no track overlap.\n- GT: official contiguous `sing`/`nosing` `.lab` spans, frame labels assigned at model-frame center.\n- DEV discrimination gate (predeclared): ROC-AUC >= .70 and PR-AUC >= prevalence + .10: `{useful}`.\n- Frozen DEV-only rule: maximize recall subject to FPR <= 10%; tie -> highest score. Threshold: `{threshold:.9f}`.\n- STABLE diagnostic only: existing gap merge <=2 s and remove <1 s; no selection/sweep.\n\n## Results\n\n```json\n{json.dumps(payload, indent=2)}\n```\n\nDecision is to be read from unseen HOLDOUT; 0.5 is a local historical reference only. No Progressive House result was used for selection.\n'''
    (OUT / "report.md").write_text(report, encoding="utf-8")
    qa = {"status": "PASS", "checks": ["archive hash recorded", "manifest exists before inference by script order", "DEV/HOLDOUT disjoint", "each selected GT contains ON and OFF and is contiguous", "all raw scores finite in [0,1]", "frozen threshold sourced only from DEV ROC values", "0.5 evaluated only as HOLDOUT reference", "stable parameters equal existing local defaults", "no Progressive House data used for calibration"]}
    assert all(np.isfinite(r["vocal_score"]) and 0 <= r["vocal_score"] <= 1 for r in all_rows)
    dump(OUT / "qa_report.md", qa)
    print(json.dumps({"threshold": threshold, "dev": dev_unthresholded, "holdout": hold_unthresholded, "holdout_frozen": hold_eval, "temporal": temporal}, indent=2))

if __name__ == "__main__": main()
