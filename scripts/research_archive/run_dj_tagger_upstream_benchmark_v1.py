"""Read-only benchmark harness for the audited DJ Tagger commit.

This imports DJ Tagger's upstream analyzer and classifier unchanged.  It does
not invoke tag writing, metadata lookup, Rekordbox, or any score calibration.
It is intended to run inside the isolated WSL environment described in the
benchmark provenance output.
"""

from __future__ import annotations

import csv
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "external_energy_benchmark_v1"
DATASET = ROOT / "output" / "peak_rating_reopen_model_v1" / "01_dataset.csv"
MANIFEST = OUT / "dj_tagger_benchmark_audio_manifest.csv"
RAW_JSONL = OUT / "dj_tagger_raw_results.jsonl"
TRACK_CSV = OUT / "dj_tagger_per_track_outputs.csv"
METRICS_JSON = OUT / "dj_tagger_metrics.json"

UPSTREAM_COMMIT = "ac475d15fa47572f19b41596cf326ee0bad5a048"


def to_wsl_path(path: str) -> str:
    """Translate the Windows paths stored in CSV when running under WSL."""
    if len(path) >= 3 and path[1:3] in (":/", ":\\"):
        rest = path[3:].replace("\\", "/")
        return f"/mnt/{path[0].lower()}/{rest}"
    return path.replace("\\", "/")


def as_number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def load_cache() -> dict[str, dict[str, Any]]:
    cached: dict[str, dict[str, Any]] = {}
    if not RAW_JSONL.exists():
        return cached
    with RAW_JSONL.open("r", encoding="utf-8") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("upstream_commit") == UPSTREAM_COMMIT and row.get("status") == "OK":
                cached[str(row["ContentID"])] = row
    return cached


def write_raw(row: dict[str, Any]) -> None:
    with RAW_JSONL.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        fh.flush()


def rank_pairs(rows: list[dict[str, Any]], score_key: str, target_key: str, buckets: dict[str, tuple[int, int]] | None = None) -> dict[str, Any]:
    result: dict[str, list[float]] = {"overall": []}
    if buckets:
        result.update({k: [] for k in buckets})
    for i, a in enumerate(rows):
        av, at = as_number(a.get(score_key)), as_number(a.get(target_key))
        if av is None or at is None:
            continue
        for b in rows[i + 1:]:
            bv, bt = as_number(b.get(score_key)), as_number(b.get(target_key))
            if bv is None or bt is None or at == bt:
                continue
            correct = (av > bv) == (at > bt)
            value = 0.5 if av == bv else float(correct)
            result["overall"].append(value)
            gap = int(abs(at - bt))
            if buckets:
                for name, (lo, hi) in buckets.items():
                    if lo <= gap <= hi:
                        result[name].append(value)
                        break
    return {
        name: {
            "concordance": (sum(values) / len(values)) if values else None,
            "pairs": len(values),
            "ties": sum(v == 0.5 for v in values),
        }
        for name, values in result.items()
    }


def category_pairwise(rows: list[dict[str, Any]], score_key: str) -> dict[str, Any]:
    ordered = {"Warm": 0, "Groove": 1, "Peak": 2}
    out: dict[str, list[float]] = {"overall": [], "Warm_vs_Groove": [], "Groove_vs_Peak": [], "Warm_vs_Peak": []}
    for i, a in enumerate(rows):
        av = as_number(a.get(score_key))
        if av is None or a["function_tag"] not in ordered:
            continue
        for b in rows[i + 1:]:
            bv = as_number(b.get(score_key))
            if bv is None or b["function_tag"] not in ordered or a["function_tag"] == b["function_tag"]:
                continue
            value = 0.5 if av == bv else float((av > bv) == (ordered[a["function_tag"]] > ordered[b["function_tag"]]))
            names = tuple(sorted((a["function_tag"], b["function_tag"]), key=ordered.get))
            key = {("Warm", "Groove"): "Warm_vs_Groove", ("Groove", "Peak"): "Groove_vs_Peak", ("Warm", "Peak"): "Warm_vs_Peak"}[names]
            out["overall"].append(value)
            out[key].append(value)
    return {name: {"concordance": sum(v) / len(v) if v else None, "pairs": len(v), "ties": sum(x == 0.5 for x in v)} for name, v in out.items()}


def role_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    mapping = {"Opener": "Warm", "Builder": "Groove", "Peak": "Peak"}
    scored = [r for r in rows if r.get("set_role") in mapping]
    labels = ["Warm", "Groove", "Peak"]
    matrix = {truth: {pred: 0 for pred in labels} for truth in labels}
    for row in scored:
        matrix[row["function_tag"]][mapping[row["set_role"]]] += 1
    recalls, f1s = {}, {}
    for label in labels:
        tp = matrix[label][label]
        actual = sum(matrix[label].values())
        predicted = sum(matrix[t][label] for t in labels)
        recall = tp / actual if actual else None
        precision = tp / predicted if predicted else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if recall and precision else 0.0
        recalls[label] = recall
        f1s[label] = f1
    return {
        "coverage": len(scored) / len(rows) if rows else 0.0,
        "evaluated_tracks": len(scored),
        "excluded_closer": sum(r.get("set_role") == "Closer" for r in rows),
        "balanced_accuracy": sum(x for x in recalls.values() if x is not None) / len(labels),
        "macro_f1": sum(f1s.values()) / len(labels),
        "recall": recalls,
        "confusion_matrix_rows_truth_columns_prediction": matrix,
    }


def main() -> int:
    model_dir = os.environ.get("DJTAGGER_MODEL_DIR")
    if not model_dir:
        raise RuntimeError("DJTAGGER_MODEL_DIR must point to the official model directory")
    if not MANIFEST.exists():
        raise RuntimeError(f"missing input manifest: {MANIFEST}")
    OUT.mkdir(parents=True, exist_ok=True)
    dataset = {r["ContentID"]: r for r in load_csv(DATASET)}
    manifest = load_csv(MANIFEST)
    cache = load_cache()

    # Import after DJTAGGER_MODEL_DIR is set: config reads it at import time.
    from djtagger.analyzer import analyze_track, load_models  # noqa: PLC0415
    from djtagger.classify import effective_energy  # noqa: PLC0415

    print("Loading unmodified upstream DJ Tagger models…", flush=True)
    models = load_models(model_dir)
    started = time.monotonic()
    completed = 0
    failures = 0
    output: dict[str, dict[str, Any]] = {}

    for index, item in enumerate(manifest, start=1):
        content_id = item["ContentID"]
        if item["status"].startswith("FAILED"):
            output[content_id] = {**item, "status": item["status"]}
            failures += 1
            continue
        if content_id in cache:
            output[content_id] = cache[content_id]
            completed += 1
            print(f"[{index}/{len(manifest)}] CACHE HIT | {item['artist']} - {item['title']}", flush=True)
            continue
        print(f"[{index}/{len(manifest)}] ANALYZING | {item['artist']} - {item['title']}", flush=True)
        began = time.monotonic()
        record: dict[str, Any] = {
            "ContentID": content_id, "artist": item["artist"], "title": item["title"],
            "original_path": item["original_path"], "benchmark_path": item["benchmark_path"],
            "was_transcoded": item["was_transcoded"], "upstream_commit": UPSTREAM_COMMIT,
            "upstream_version": "5.0.0", "status": "OK",
        }
        try:
            result = analyze_track(to_wsl_path(item["benchmark_path"]), models, detect_bpm_key=False)
            record.update(result)
            record["effective_energy"] = effective_energy(
                float(result["arc_level"]), float(result.get("sub_bass", 0.0)), float(result.get("drop_db", 0.0))
            )
            record["elapsed_seconds"] = round(time.monotonic() - began, 3)
            completed += 1
            print(f"DONE | role={record['set_role']} effective_energy={record['effective_energy']:.6f} | {record['elapsed_seconds']:.1f}s", flush=True)
        except Exception as exc:  # preserve per-track failure rather than hide it
            record["status"] = "FAILED_ANALYSIS"
            record["error"] = f"{type(exc).__name__}: {exc}"
            record["elapsed_seconds"] = round(time.monotonic() - began, 3)
            failures += 1
            print(f"FAILED | {record['error']}", file=sys.stderr, flush=True)
        write_raw(record)
        output[content_id] = record

    joined: list[dict[str, Any]] = []
    for content_id, label in dataset.items():
        source = output.get(content_id, {"status": "FAILED_NO_RESULT"})
        joined.append({
            **label, **source,
            "effective_energy": as_number(source.get("effective_energy")),
            "arc_level": as_number(source.get("arc_level")),
        })
    fields = sorted({key for row in joined for key in row})
    with TRACK_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(joined)

    valid = [r for r in joined if r.get("status") == "OK"]
    metrics = {
        "status": "COMPLETE" if len(valid) == len(dataset) else "INCOMPLETE",
        "upstream": {"repository": "https://github.com/Dinpo/dj-tagger", "commit": UPSTREAM_COMMIT, "version": "5.0.0"},
        "configuration": {
            "upstream_default_scoring": True,
            "role_score": "effective_energy = upstream effective_energy(arc_level, sub_bass, drop_db)",
            "genre_stats": "not used; no generated genre_energy.json was provided",
            "audio_writes": False, "rekordbox_writes": False,
        },
        "processed": len(valid), "failed": len(dataset) - len(valid),
        "transcoded_wav_copies": sum(r.get("was_transcoded") == "true" for r in valid),
        "role": role_metrics(valid),
        "macro_pairwise": category_pairwise(valid, "effective_energy"),
        "fine_ordinal_pairwise": rank_pairs(valid, "effective_energy", "ordinal_level", {"gap_1": (1, 1), "gap_2_3": (2, 3), "gap_4_6": (4, 6), "gap_7_plus": (7, 99)}),
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    METRICS_JSON.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"processed": len(valid), "failed": len(dataset) - len(valid), "elapsed_seconds": metrics["elapsed_seconds"]}), flush=True)
    return 0 if len(valid) == len(dataset) else 1


if __name__ == "__main__":
    raise SystemExit(main())
