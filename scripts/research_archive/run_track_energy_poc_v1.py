"""Run separate, level-invariant Track Energy diagnostic candidates; never accesses DB6."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.audio_loader import load_audio
from src.rhythmic_energy_v1 import CacheStore, sha256_file
from src.track_energy_poc_v1 import (SCHEMA, frame_candidates, pairwise_candidates, pipeline_signature,
                                     quadrature_features, ranking_stability, summarize_quadratures)

MANIFEST = ROOT / "output" / "rhythmic_energy_batch_v1" / "playlist_rating_validation_manifest.json"
RHYTHM_CACHE = ROOT / "output" / "rhythmic_energy_batch_v1" / "cache"
OUTPUT_ROOT = ROOT / "output" / "track_energy_poc_v1"


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(rows)


def elapsed(seconds: float) -> str:
    minutes, remainder = divmod(max(0, int(round(seconds))), 60)
    return f"{minutes}m {remainder}s"


def feature_cache_path(root: Path, digest: str, signature: str) -> Path:
    return root / digest / f"{signature}.json"


def load_feature_cache(root: Path, digest: str, signature: str) -> dict | None:
    try:
        artifact = json.loads(feature_cache_path(root, digest, signature).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if (artifact.get("analysis_status") != "SUCCESS" or artifact.get("audio_sha256") != digest or
            artifact.get("pipeline_signature") != signature or not artifact.get("quadratures") or not artifact.get("features")):
        return None
    return artifact


def save_feature_cache(root: Path, artifact: dict) -> None:
    path = feature_cache_path(root, artifact["audio_sha256"], artifact["pipeline_signature"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(artifact, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    temporary.replace(path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Track Energy diagnostic POC; no score, DB, or ratings.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()
    signature = pipeline_signature()
    run_id = args.run_id or datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%SZ")
    run_dir = OUTPUT_ROOT / run_id
    if run_dir.exists(): raise FileExistsError(run_dir)
    run_dir.mkdir(parents=True)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    entries = manifest["entries"]
    rhythm_signature = __import__("src.rhythmic_energy_v1", fromlist=["pipeline_signature"]).pipeline_signature()
    rhythm_cache = CacheStore(RHYTHM_CACHE, rhythm_signature)
    feature_cache_root = OUTPUT_ROOT / "cache"
    records, failures, hits, misses, analyzed_seconds = [], [], 0, 0, []
    started = time.perf_counter()
    for index, entry in enumerate(entries, 1):
        label = f"{entry.get('artist') or ''} - {entry.get('title') or Path(entry['folder_path']).name}".strip(" -")
        print(f"[{index:02d}/{len(entries)}] {label}", flush=True)
        digest = sha256_file(entry["folder_path"])
        rhythm = rhythm_cache.load(digest)
        if rhythm is None:
            failures.append({"content_id": entry["content_id"], "path": entry["folder_path"], "stage": "timing_cache", "error": "valid frozen rhythm/timing cache unavailable"})
            print("FAILED | valid frozen timing cache unavailable", flush=True); continue
        artifact = load_feature_cache(feature_cache_root, digest, signature)
        if artifact is not None:
            hits += 1; print("CACHE HIT", flush=True)
        else:
            misses += 1; print("ANALYZING...", flush=True); track_started = time.perf_counter()
            try:
                audio, sample_rate = load_audio(entry["folder_path"])
                times, values = frame_candidates(audio, sample_rate)
                rows = quadrature_features(times, values, rhythm["quadratures"])
                artifact = {"analysis_status": "SUCCESS", "audio_sha256": digest, "pipeline_signature": signature,
                            "quadratures": rows, "features": summarize_quadratures(rows)}
                save_feature_cache(feature_cache_root, artifact)
                duration = time.perf_counter() - track_started; analyzed_seconds.append(duration)
                print(f"DONE | {elapsed(duration)}", flush=True)
            except Exception as error:
                failures.append({"content_id": entry["content_id"], "path": entry["folder_path"], "stage": "features", "error": f"{type(error).__name__}: {error}"})
                print(f"FAILED | {type(error).__name__}: {error}", flush=True); continue
        records.append({"content_id": entry["content_id"], "artist": entry.get("artist", ""), "title": entry.get("title", ""),
                        "folder_path": entry["folder_path"], "percussive_density": rhythm["rhythmic_energy_raw"], **artifact["features"]})
        remaining = len(entries) - index
        eta = "N/A" if not analyzed_seconds else "~" + elapsed(sum(analyzed_seconds) / len(analyzed_seconds) * remaining)
        print(f"Progress: {index}/{len(entries)} ({100*index/len(entries):.1f}%) | Elapsed: {elapsed(time.perf_counter()-started)} | "
              f"ETA: {eta} | Cache: {hits} hit / {misses} miss | Failures: {len(failures)}", flush=True)
    candidates = ("transient_impact", "low_frequency_ratio", "spectral_flux")
    stability = {candidate: ranking_stability(records, candidate) for candidate in candidates} if records else {}
    pairs = [pair for candidate in candidates for pair in pairwise_candidates(records, candidate)] if len(records) >= 18 else []
    rows = []
    for record in records:
        row = {"ContentID": record["content_id"], "Artist": record["artist"], "Title": record["title"], "FolderPath": record["folder_path"], "PERCUSSIVE_DENSITY": record["percussive_density"]}
        for candidate, public in (("transient_impact", "TRANSIENT_IMPACT"), ("low_frequency_ratio", "LOW_FREQUENCY_RATIO"), ("spectral_flux", "SPECTRAL_FLUX")):
            row.update({f"{public}_P{p}": record[candidate][f"p{p}"] for p in (70, 75, 80, 85, 90)})
        rows.append(row)
    fields = list(rows[0]) if rows else []
    write_csv(run_dir / "track_features.csv", fields, rows)
    for candidate in candidates:
        ranking = sorted(records, key=lambda item: (item[candidate]["p80"], item["content_id"]))
        out_rows = [{"rank": index, "ContentID": item["content_id"], "Artist": item["artist"], "Title": item["title"], "FolderPath": item["folder_path"],
                     **{f"P{p}": item[candidate][f"p{p}"] for p in (70, 75, 80, 85, 90)}} for index, item in enumerate(ranking, 1)]
        write_csv(run_dir / f"ranking_{candidate}.csv", list(out_rows[0]) if out_rows else [], out_rows)
    write_csv(run_dir / "failures.csv", ["content_id", "path", "stage", "error"], failures)
    (run_dir / "ranking_stability.json").write_text(json.dumps(stability, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    (run_dir / "pairwise_candidates.json").write_text(json.dumps(pairs, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    summary = {"schema_version": SCHEMA, "manifest": str(args.manifest.resolve()), "pipeline_signature": signature,
               "tracks": len(records), "failures": len(failures), "cache_hits": hits, "cache_misses": misses,
               "runtime_seconds": time.perf_counter()-started, "no_rekordbox_access": True,
               "definitions": {"transient_impact": "p90/median HPSS percussive frame RMS per quadrature", "low_frequency_ratio": "30-250 Hz STFT power / total STFT power, mean per quadrature", "spectral_flux": "normalized adjacent-frame magnitude L2 flux, mean per quadrature"}}
    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"run_directory": str(run_dir), **summary}, ensure_ascii=False, indent=2))

if __name__ == "__main__": main()
