"""Compute the three frozen beat curves and the pre-frozen annotation proposal."""
import csv
import hashlib
import json
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/layer_vocal_exp1"
EPS = np.finfo(np.float64).tiny


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""): h.update(block)
    return h.hexdigest()


def mono(path, sr=None):
    y, source_sr = sf.read(path, always_2d=True, dtype="float32")
    y = np.mean(y, axis=1)
    if sr and source_sr != sr:
        y = librosa.resample(y, orig_sr=source_sr, target_sr=sr)
        source_sr = sr
    return y, source_sr


def stem(track, label, runtime):
    item = next(x for x in runtime["tracks"] if x["track"] == track)
    found = [ROOT / x["path"] for x in item["stems"] if f"_({label})_" in x["path"]]
    if len(found) != 1 or sha256(found[0]) != next(x["sha256"] for x in item["stems"] if f"_({label})_" in x["path"]):
        raise RuntimeError(f"Missing or hash-mismatched {label} stem for {track}")
    return found[0]


def persisted(mask, minimum=2):
    result = np.zeros(len(mask), dtype=bool)
    start = 0
    while start < len(mask):
        if not mask[start]:
            start += 1; continue
        end = start + 1
        while end < len(mask) and mask[end]: end += 1
        if end - start >= minimum: result[start:end] = True
        start = end
    return result


def main():
    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    runtime = json.loads((OUT / "separation_runtime.json").read_text(encoding="utf-8"))
    rule_path = OUT / "provisional_rule.json"
    rule = json.loads(rule_path.read_text(encoding="utf-8"))
    thresholds = rule["beat_candidate_all_conditions"]
    evidence_dir, proposal_dir = OUT / "evidence", OUT / "proposals"
    evidence_dir.mkdir(exist_ok=True); proposal_dir.mkdir(exist_ok=True)
    summary = {"rule_path": str(rule_path.relative_to(ROOT)).replace("\\", "/"), "rule_sha256": sha256(rule_path), "tracks": []}
    for track in manifest["tracks"]:
        if not track["vocal_eligible"]: continue
        mix, sr = librosa.load(ROOT / track["path"], sr=None, mono=True)
        vocals, _ = mono(stem(track["track"], "Vocals", runtime), sr)
        instrumental, _ = mono(stem(track["track"], "Instrumental", runtime), sr)
        n = min(len(mix), len(vocals), len(instrumental))
        mix, vocals, instrumental = mix[:n], vocals[:n], instrumental[:n]
        lattice = json.loads((ROOT / track["lattice_path"]).read_text(encoding="utf-8"))
        beats = np.asarray(lattice["beat_times"], dtype=float)
        period = float(lattice["period_seconds"])
        edges = np.r_[max(0, beats[0]-period/2), (beats[:-1]+beats[1:])/2, min(n/sr, beats[-1]+period/2)]
        rows = []
        for i, beat in enumerate(beats):
            a, b = max(0, round(edges[i]*sr)), min(n, round(edges[i+1]*sr))
            ve, me, ie = [float(np.mean(x[a:b].astype(np.float64)**2)) for x in (vocals, mix, instrumental)]
            rows.append({"beat_index":i,"beat_time_seconds":float(beat),"cell_start_seconds":float(edges[i]),"cell_end_seconds":float(edges[i+1]),
                "vocal_rms_dbfs":float(10*np.log10(max(ve,EPS))),"vocal_to_mixture_db":float(10*np.log10(max(ve,EPS)/max(me,EPS))),
                "vocal_to_instrumental_db":float(10*np.log10(max(ve,EPS)/max(ie,EPS)))})
        raw = np.array([r["vocal_rms_dbfs"]>=thresholds["vocal_rms_dbfs_gte"] and r["vocal_to_mixture_db"]>=thresholds["vocal_to_mixture_db_gte"] and r["vocal_to_instrumental_db"]>=thresholds["vocal_to_instrumental_db_gte"] for r in rows])
        keep = persisted(raw, rule["persistence"]["minimum_consecutive_candidate_beats"])
        for row, r, k in zip(rows, raw, keep): row["raw_candidate"] = bool(r); row["persisted_candidate"] = bool(k)
        slug = Path(track["track"]).stem
        csv_path = evidence_dir / f"{slug}_per_beat.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            w=csv.DictWriter(f,fieldnames=rows[0]); w.writeheader(); w.writerows(rows)
        regions=[]; i=0
        while i<len(keep):
            if not keep[i]: i+=1; continue
            j=i+1
            while j<len(keep) and keep[j]: j+=1
            regions.append({"start_beat":i,"end_beat":j,"start_time":rows[i]["cell_start_seconds"],"end_time":rows[j-1]["cell_end_seconds"]})
            i=j
        proposal_path=proposal_dir/f"{slug}.json"
        proposal_path.write_text(json.dumps({"track":track["track"],"rule_sha256":summary["rule_sha256"],"regions":regions},indent=2)+"\n",encoding="utf-8")
        summary["tracks"].append({"track":track["track"],"candidate_beats":int(keep.sum()),"region_count":len(regions),"regions":regions,
            "evidence_path":str(csv_path.relative_to(ROOT)).replace("\\","/"),"evidence_sha256":sha256(csv_path),
            "proposal_path":str(proposal_path.relative_to(ROOT)).replace("\\","/"),"proposal_sha256":sha256(proposal_path)})
    (OUT/"evidence_summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    main()
