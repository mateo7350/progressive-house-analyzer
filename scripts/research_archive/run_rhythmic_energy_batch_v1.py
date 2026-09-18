"""Batch CLI for frozen, library-relative RHYTHMIC_ENERGY V1."""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rhythmic_energy_v1 import (MINIMUM_LIBRARY_SIZE, CacheStore, analyze_audio, apply_library_ratings,
                                    deduplicate_paths, discover_audio, pipeline_signature)


DEFAULT_OUTPUT_ROOT = ROOT / "output" / "rhythmic_energy_batch_v1"


def safe_name(value: str) -> str:
    return "".join(char if char.isalnum() or char in "-_" else "_" for char in value)


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        # Rows retain internal provenance (cache/artifact path); public tables
        # expose only their documented contract.
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def listening_selection(ranked: list[dict]) -> list[dict]:
    if len(ranked) < MINIMUM_LIBRARY_SIZE:
        return []
    selected, used = [], set()
    for label, target in (("bottom", 0.0), ("low_mid", 25.0), ("median", 50.0), ("high_mid", 75.0), ("top", 100.0)):
        choices = [row for row in ranked if row["audio_sha256"] not in used]
        row = min(choices, key=lambda item: (abs(float(item["percentile"]) - target), float(item["rhythmic_energy_raw"]), item["audio_sha256"]))
        used.add(row["audio_sha256"])
        selected.append({"label": label, "track": row["track"], "path": row["path"], "sha256": row["audio_sha256"],
                         "percentile": row["percentile"], "raw": row["rhythmic_energy_raw"], "rating": row["rating_stars"]})
    return selected


def display_track(item: dict) -> str:
    title, artist = str(item.get("title", "")).strip(), str(item.get("artist", "")).strip()
    return f"{artist} - {title}" if artist and title else title or Path(item["path"]).name


def format_elapsed(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    minutes, seconds = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m {seconds}s" if hours else f"{minutes}m {seconds}s"


def print_progress(*, completed: int, total: int, started: float, cache_hits: int, cache_misses: int,
                   failures: int, analyzed_seconds: list[float]) -> None:
    elapsed = time.perf_counter() - started
    remaining = total - completed
    eta = "N/A"
    if analyzed_seconds and remaining:
        eta = "~" + format_elapsed((sum(analyzed_seconds) / len(analyzed_seconds)) * remaining)
    percent = 100.0 * completed / total if total else 100.0
    print(f"Progress: {completed}/{total} ({percent:.1f}%) | Elapsed: {format_elapsed(elapsed)} | ETA: {eta} | "
          f"Cache: {cache_hits} hit / {cache_misses} miss | Failures: {failures}", flush=True)


def explicit_input_records(manifest_path: Path) -> tuple[list[dict], list[dict]]:
    """Load already-resolved paths (e.g. read-only Rekordbox playlist output)."""
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = payload.get("entries", payload) if isinstance(payload, dict) else payload
    if not isinstance(entries, list):
        raise ValueError("paths JSON must contain an entries list")
    records, failures = [], []
    for index, item in enumerate(entries):
        if not isinstance(item, dict):
            failures.append({"path": "", "sha256": "", "stage": "explicit_input", "error": f"entry {index} is not an object"})
            continue
        raw_path = item.get("path") or item.get("folder_path")
        path = Path(raw_path) if raw_path else None
        if path is None or path.suffix.lower() not in {".wav", ".mp3"} or not path.is_file():
            failures.append({"path": str(raw_path or ""), "sha256": "", "stage": "explicit_input",
                             "error": "missing or unsupported WAV/MP3 path"})
            continue
        records.append({**item, "path": str(path.resolve())})
    return records, failures


def main() -> None:
    parser = argparse.ArgumentParser(description="Frozen RHYTHMIC_ENERGY V1 batch; never writes Rekordbox.")
    parser.add_argument("input_folder", type=Path, nargs="?")
    parser.add_argument("--paths-json", type=Path,
                        help="Explicit resolved WAV/MP3 records; preserves optional ContentID/title/artist/FolderPath metadata.")
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args()
    if (args.input_folder is None) == (args.paths_json is None):
        parser.error("provide exactly one input_folder or --paths-json")
    signature = pipeline_signature()
    run_id = args.run_id or datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%SZ")
    output_root = args.output_root.resolve()
    # A run is directly addressable as output/.../<run_id>; the cache is the
    # only persistent sibling and deliberately lives outside any run.
    run_dir = output_root / safe_name(run_id)
    if run_dir.exists():
        raise FileExistsError(f"run directory already exists: {run_dir}")
    run_dir.mkdir(parents=True)
    cache = CacheStore(output_root / "cache", signature)
    if args.paths_json is not None:
        input_records, input_failures = explicit_input_records(args.paths_json)
        discovered = [Path(record["path"]) for record in input_records]
        input_root = str(args.paths_json.resolve())
        input_mode = "explicit_paths"
    else:
        discovered = discover_audio(args.input_folder)
        input_records, input_failures = ([{"path": str(path.resolve())} for path in discovered], [])
        input_root = str(args.input_folder.resolve())
        input_mode = "folder_recursive"
    metadata_by_path = {str(Path(record["path"]).resolve()): record for record in input_records}
    unique, duplicates, hash_failures = deduplicate_paths(discovered)
    for item in unique:
        item.update(metadata_by_path[str(Path(item["path"]).resolve())])
    failures = [*input_failures, *hash_failures]
    successes, cache_hits, cache_misses = [], 0, 0
    batch_started, analyzed_seconds = time.perf_counter(), []
    for item_index, item in enumerate(unique, 1):
        total_items = len(unique)
        label = display_track(item)
        print(f"[{item_index:02d}/{total_items}] {label}", flush=True)
        artifact = cache.load(item["sha256"])
        if artifact is not None:
            cache_hits += 1
            cache_status = "HIT"
            print("CACHE HIT", flush=True)
        else:
            cache_misses += 1
            cache_status = "MISS"
            print("ANALYZING...", flush=True)
            analysis_started = time.perf_counter()
            try:
                artifact = analyze_audio(item["path"], signature)
                cache.save(artifact)
                analyzed_seconds.append(time.perf_counter() - analysis_started)
                print(f"DONE | RAW {float(artifact['rhythmic_energy_raw']):.6f} | "
                      f"{format_elapsed(analyzed_seconds[-1])}", flush=True)
            except Exception as error:
                analyzed_seconds.append(time.perf_counter() - analysis_started)
                failures.append({"path": item["path"], "sha256": item["sha256"], "stage": "analysis",
                                 "error": f"{type(error).__name__}: {error}"})
                print(f"FAILED | {type(error).__name__}: {error}", flush=True)
                print_progress(completed=item_index, total=total_items, started=batch_started, cache_hits=cache_hits,
                               cache_misses=cache_misses, failures=len(failures), analyzed_seconds=analyzed_seconds)
                continue
        if not math.isfinite(float(artifact["rhythmic_energy_raw"])) or int(artifact["complete_quadrature_count"]) < 1:
            failures.append({"path": item["path"], "sha256": item["sha256"], "stage": "artifact_validation",
                             "error": "non-finite raw or no complete quadrature"})
            print("FAILED | artifact validation", flush=True)
            print_progress(completed=item_index, total=total_items, started=batch_started, cache_hits=cache_hits,
                           cache_misses=cache_misses, failures=len(failures), analyzed_seconds=analyzed_seconds)
            continue
        title, artist = item.get("title", ""), item.get("artist", "")
        track_name = f"{artist} — {title}" if artist or title else Path(item["path"]).name
        successes.append({"track": track_name, "path": item["path"], "audio_sha256": item["sha256"],
                          "rhythmic_energy_raw": float(artifact["rhythmic_energy_raw"]),
                          "content_id": item.get("content_id", ""), "title": title, "artist": artist,
                          "folder_path": item.get("folder_path", item["path"]),
                          "cache_status": cache_status,
                          "artifact_path": str(cache.path_for(item["sha256"]))})
        print_progress(completed=item_index, total=total_items, started=batch_started, cache_hits=cache_hits,
                       cache_misses=cache_misses, failures=len(failures), analyzed_seconds=analyzed_seconds)
    ranked = apply_library_ratings(successes)
    for row in ranked:
        row["rank"] = int(row["rank"]) if float(row["rank"]).is_integer() else row["rank"]
    selections = listening_selection(ranked)
    public_ranked = [{
        "rank": row["rank"], "track": row["track"], "path": row["path"],
        "sha256": row["audio_sha256"], "rhythmic_energy_raw": row["rhythmic_energy_raw"],
        "percentile": row["percentile"], "rating_stars": row["rating_stars"],
        "rekordbox_rating_value": row["rekordbox_rating_value"], "rating_status": row["rating_status"],
        "content_id": row.get("content_id", ""), "title": row.get("title", ""),
        "artist": row.get("artist", ""), "folder_path": row.get("folder_path", row["path"]),
    } for row in ranked]
    write_csv(run_dir / "ranked_tracks.csv", ["rank", "track", "path", "sha256", "rhythmic_energy_raw", "percentile", "rating_stars", "rekordbox_rating_value", "rating_status", "content_id", "title", "artist", "folder_path"], public_ranked)
    write_csv(run_dir / "failures.csv", ["path", "sha256", "stage", "error"], failures)
    write_csv(run_dir / "duplicates.csv", ["path", "sha256", "canonical_path", "status"], duplicates)
    write_csv(run_dir / "listening_selection.csv", ["label", "track", "path", "sha256", "percentile", "raw", "rating"], selections)
    distribution = {str(star): sum(row["rating_stars"] == star for row in ranked) for star in range(1, 6)}
    raws = [row["rhythmic_energy_raw"] for row in ranked]
    summary = {"schema_version": "rhythmic_energy_batch_v1", "input_root": input_root, "input_mode": input_mode,
               "pipeline_signature": signature, "files_discovered": len(discovered), "unique_audio": len(unique),
               "duplicates_excluded": len(duplicates), "successful_tracks": len(ranked), "failed_tracks": len(failures),
               "minimum_library_size": MINIMUM_LIBRARY_SIZE, "library_rating_enabled": len(ranked) >= MINIMUM_LIBRARY_SIZE,
               "cache_hits": cache_hits, "cache_misses": cache_misses, "rating_distribution": distribution,
               "raw_min": min(raws) if raws else None, "raw_median": statistics.median(raws) if raws else None,
               "raw_max": max(raws) if raws else None, "rekordbox_written": False,
               "outputs": {"ranked_tracks": "ranked_tracks.csv", "failures": "failures.csv", "duplicates": "duplicates.csv",
                           "listening_selection": "listening_selection.csv"}}
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"run_directory": str(run_dir), **summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
