"""Finalize provenance and comparison artifacts for the completed benchmark."""

from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "external_energy_benchmark_v1"


def main() -> None:
    metrics = json.loads((OUT / "dj_tagger_metrics.json").read_text(encoding="utf-8"))
    raw_rows = [json.loads(line) for line in (OUT / "dj_tagger_raw_results.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    total_inference = round(sum(float(row.get("elapsed_seconds", 0.0)) for row in raw_rows), 3)
    with (OUT / "dj_tagger_per_track_outputs.csv").open(encoding="utf-8", newline="") as fh:
        tracks = list(csv.DictReader(fh))

    configs = {
        "dj_tagger": {
            "repository": "https://github.com/Dinpo/dj-tagger",
            "commit": "ac475d15fa47572f19b41596cf326ee0bad5a048",
            "upstream_version": "5.0.0",
            "environment": {
                "method": "WSL2 Ubuntu isolated uv environment",
                "python": "3.11.15",
                "essentia_tensorflow": "2.1-beta6-dev",
                "runtime_loader_adjustment": "LD_LIBRARY_PATH points to the package-provided essentia_tensorflow.libs",
            },
            "execution": {
                "upstream_function": "djtagger.analyzer.analyze_track",
                "role_logic": "unmodified upstream compute_arc/classify path",
                "score_evaluated": "unmodified upstream effective_energy(arc_level, sub_bass, drop_db)",
                "thresholds_changed": False,
                "genre_stats": "absent; upstream default global-band fallback used",
                "optional_tempo_model": "deepsquare-k16-3.pb absent; upstream fallback retained",
            },
            "audio_handling": {
                "original_audio_modified": False,
                "wav_to_temporary_mp3_320k_cbr": 121,
                "existing_mp3_direct": 89,
                "tag_writes": False,
                "rekordbox_writes": False,
            },
        },
        "trackstage": {"status": "NOT_EVALUATED_BY_THIS_REQUEST"},
    }
    (OUT / "repo_versions_and_configs.json").write_text(json.dumps(configs, indent=2) + "\n", encoding="utf-8")

    failures = [
        {"system": "DJ Tagger", "scope": "inference", "kind": "failure", "count": 0, "detail": "210/210 completed."},
        {"system": "DJ Tagger", "scope": "optional TempoCNN", "kind": "upstream fallback", "count": 1, "detail": "deepsquare-k16-3.pb absent; upstream fallback was used without substitution."},
        {"system": "Trackstage", "scope": "benchmark", "kind": "not evaluated", "count": 0, "detail": "Excluded by the current request."},
    ]
    with (OUT / "failures_and_unsupported.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(failures[0]))
        writer.writeheader()
        writer.writerows(failures)

    macro = metrics["macro_pairwise"]
    role = metrics["role"]
    comparison = {
        "decision": "B. SIMILAR TO MERT",
        "decision_rule": {
            "dj_tagger_interesting_if_macro_pairwise_at_least": 0.70,
            "and_groove_vs_peak_at_least": 0.63,
            "or_balanced_accuracy_at_least": 0.55,
        },
        "dj_tagger": {
            "processed": metrics["processed"], "failed": metrics["failed"],
            "cumulative_inference_seconds": total_inference,
            "role_balanced_accuracy": role["balanced_accuracy"], "role_macro_f1": role["macro_f1"],
            "macro_pairwise_overall": macro["overall"]["concordance"],
            "warm_vs_groove": macro["Warm_vs_Groove"]["concordance"],
            "groove_vs_peak": macro["Groove_vs_Peak"]["concordance"],
            "warm_vs_peak": macro["Warm_vs_Peak"]["concordance"],
            "fine_ordinal_overall": metrics["fine_ordinal_pairwise"]["overall"]["concordance"],
        },
        "mert_baseline": {
            "macro_balanced_accuracy": 0.459, "macro_f1": 0.463,
            "macro_pairwise_overall": 0.658, "warm_vs_groove": 0.693,
            "groove_vs_peak": 0.593, "warm_vs_peak": 0.753,
            "fine_ordinal_overall": 0.543,
        },
        "interpretation": (
            "DJ Tagger slightly exceeds MERT on overall, Groove-vs-Peak, and fine ordinal "
            "concordance, but misses both predefined clear-interest conditions and is weaker "
            "on macro classification and Warm-vs-Groove/Warm-vs-Peak concordance."
        ),
        "safety": {
            "audio_originals_modified": False, "tag_writes": False,
            "rekordbox_accessed": False, "rekordbox_modified": False,
            "labels_used_for_calibration_or_tuning": False,
        },
        "artifacts": {
            "per_track_outputs": str(OUT / "dj_tagger_per_track_outputs.csv"),
            "raw_results": str(OUT / "dj_tagger_raw_results.jsonl"),
            "metrics": str(OUT / "dj_tagger_metrics.json"),
        },
    }
    (OUT / "comparison_summary.json").write_text(json.dumps(comparison, indent=2) + "\n", encoding="utf-8")
    (OUT / "metrics.json").write_text(json.dumps({"dj_tagger": metrics, "comparison": comparison}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
