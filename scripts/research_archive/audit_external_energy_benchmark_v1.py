"""Record why the requested external-system benchmark is not executable here.

This intentionally does not open audio, run analysis, write tags, or access
Rekordbox.  It produces a transparent, per-track coverage audit instead of
silently benchmarking a subset or reimplementing either upstream project.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "output" / "peak_rating_reopen_model_v1" / "01_dataset.csv"
OUT = ROOT / "output" / "external_energy_benchmark_v1"

DJ_COMMIT = "ac475d15fa47572f19b41596cf326ee0bad5a048"
TRACKSTAGE_COMMIT = "7b1f6989632f26f561821ed132062feedb6d5d0e"


def read_rows() -> list[dict[str, str]]:
    with DATASET.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    rows = read_rows()
    OUT.mkdir(parents=True, exist_ok=True)
    ext = Counter(Path(r["file_path"]).suffix.lower() for r in rows)

    repos = {
        "dj_tagger": {
            "repository": "https://github.com/Dinpo/dj-tagger",
            "commit": DJ_COMMIT,
            "upstream_version": "5.0.0",
            "default_execution_path": "djtagger tag PATH --dry-run",
            "default_dry_run_writes_audio_tags": False,
            "documented_input_support": [".mp3"],
            "internal_analyzer": "djtagger.analyzer.analyze_track",
            "internal_analyzer_requires": [
                "essentia-tensorflow",
                "required Essentia TensorFlow graph files",
                "genre label JSON cache or network access",
            ],
            "models_present": False,
            "runtime_available": False,
            "benchmark_status": "NOT_RUN_INVALID_FULL_DATASET_COVERAGE",
            "reason": (
                "Official scanner accepts only MP3; 121/210 corpus tracks are WAV. "
                "Its required essentia-tensorflow runtime and upstream model files "
                "are not available locally on this Windows environment."
            ),
        },
        "trackstage": {
            "repository": "https://github.com/velvetvex/trackstage",
            "commit": TRACKSTAGE_COMMIT,
            "upstream_version": "2.0.0",
            "default_execution_path": "trackstage --dry-run -y",
            "default_dry_run_runs_audio_analysis": False,
            "documented_input_support": [".mp3", ".flac", ".aiff", ".aif", ".m4a"],
            "internal_analyzer": "trackstage.audio_analysis.analyze",
            "internal_analyzer_requires": ["essentia"],
            "models_present": False,
            "runtime_available": False,
            "benchmark_status": "NOT_RUN_INVALID_FULL_DATASET_COVERAGE",
            "reason": (
                "Official pipeline excludes WAV and its dry-run bypasses analysis. "
                "The read-only internal analyzer needs Essentia, which is not "
                "installed and has no compatible pip distribution available for "
                "the local Windows Python runtimes."
            ),
        },
    }
    (OUT / "repo_versions_and_configs.json").write_text(
        json.dumps(repos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    per_track = []
    missing_paths = 0
    for row in rows:
        suffix = Path(row["file_path"]).suffix.lower()
        path_exists = Path(row["file_path"]).exists()
        if not path_exists:
            missing_paths += 1
        common = {
            "ContentID": row["ContentID"], "artist": row["artist"],
            "title": row["title"], "file_path": row["file_path"],
            "function_tag": row["function_tag"], "rating_stars": row["rating_stars"],
            "ordinal_level": row["ordinal_level"], "extension": suffix,
        }
        per_track.append({
            **common,
            "audio_path_exists": path_exists,
            "dj_tagger_status": (
                "MISSING_AUDIO_PATH" if not path_exists else
                "UNSUPPORTED_BY_OFFICIAL_SCANNER_WAV" if suffix == ".wav"
                else "NOT_RUN_REQUIRED_RUNTIME_AND_MODELS_UNAVAILABLE"
            ),
            "trackstage_status": (
                "MISSING_AUDIO_PATH" if not path_exists else
                "UNSUPPORTED_BY_OFFICIAL_PIPELINE_WAV" if suffix == ".wav"
                else "NOT_RUN_REQUIRED_ESSENTIA_RUNTIME_UNAVAILABLE"
            ),
        })
    write_csv(
        OUT / "per_track_outputs.csv", per_track,
        ["ContentID", "artist", "title", "file_path", "function_tag",
         "rating_stars", "ordinal_level", "extension", "audio_path_exists", "dj_tagger_status",
         "trackstage_status"],
    )

    failures = [
        {
            "system": "DJ Tagger", "scope": "official scanner", "kind": "format coverage",
            "detail": "Only .mp3 is accepted; 121 of 210 tracks are .wav.",
        },
        {
            "system": "DJ Tagger", "scope": "internal analyzer", "kind": "runtime/model",
            "detail": "essentia-tensorflow and all required upstream model graphs are absent.",
        },
        {
            "system": "Trackstage", "scope": "official dry-run", "kind": "semantic",
            "detail": "_run_analysis returns metadata immediately when dry_run=True; no score is produced.",
        },
        {
            "system": "Trackstage", "scope": "official pipeline", "kind": "format coverage",
            "detail": "AUDIO_EXTS excludes .wav; 121 of 210 tracks are .wav.",
        },
        {
            "system": "Trackstage", "scope": "internal analyzer", "kind": "runtime",
            "detail": "Essentia is absent and no compatible pip distribution was available for local Windows Python.",
        },
    ]
    write_csv(OUT / "failures_and_unsupported.csv", failures, ["system", "scope", "kind", "detail"])

    metrics = {
        "status": "NOT_COMPUTED",
        "reason": "A full-dataset, upstream-default, read-only score was unavailable for both systems.",
        "dataset_total": len(rows),
        "missing_audio_paths": missing_paths,
        "label_counts": dict(Counter(r["function_tag"] for r in rows)),
        "format_counts": dict(ext),
        "dj_tagger": {"coverage": 0, "metrics": None},
        "trackstage": {"coverage": 0, "metrics": None},
        "mert_baseline_provided_by_user": {
            "macro_balanced_accuracy": 0.459,
            "macro_f1": 0.463,
            "macro_pairwise_overall": 0.658,
            "fine_ordinal_pairwise_overall": 0.543,
        },
    }
    (OUT / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "decision": "D. COULD NOT VALIDLY BENCHMARK",
        "dataset": {
            "tracks": len(rows), "Warm": 40, "Groove": 131, "Peak": 39,
            "audio_paths_missing_at_audit": missing_paths,
        },
        "external_systems": repos,
        "guardrails_observed": {
            "audio_opened": False, "audio_modified": False, "tags_written": False,
            "rekordbox_opened": False, "rekordbox_modified": False,
            "metadata_modified": False, "labels_used_for_tuning": False,
        },
        "why_no_partial_benchmark": (
            "Benchmarking only the 89 MP3 files, using a different subset per system, "
            "or reimplementing their features would violate the requested same-210-track "
            "and upstream-default comparison."
        ),
    }
    (OUT / "comparison_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
