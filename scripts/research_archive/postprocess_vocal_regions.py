"""Derive reversible diagnostic regions from frozen native vocal scores."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INPUT = ROOT / "output/vocal_specialist_bakeoff1/candidate_a_results.json"
DEFAULT_OUTPUT = ROOT / "output/vocal_specialist_bakeoff1/temporal_postprocess.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _describe(start: float, end: float, frames: list[dict], threshold: float) -> dict:
    scores = [float(frame["vocal_score"]) for frame in frames]
    return {"start_time": start, "end_time": end, "duration": end - start,
            "mean_score": sum(scores) / len(scores), "max_score": max(scores),
            "coverage_above_threshold": sum(s >= threshold for s in scores) / len(scores)}


def postprocess_vocal_scores(native: list[dict], threshold: float = 0.5,
                             max_gap_to_merge: float = 2.0,
                             min_region_duration: float = 1.0) -> dict:
    """Threshold, bridge gaps, then drop short regions without altering input."""
    runs: list[tuple[float, float]] = []
    for frame in (f for f in native if float(f["vocal_score"]) >= threshold):
        start, end = float(frame["time_start"]), float(frame["time_end"])
        if runs and start <= runs[-1][1] + 1e-6:
            runs[-1] = (runs[-1][0], max(runs[-1][1], end))
        else:
            runs.append((start, end))

    def frames_in(start: float, end: float) -> list[dict]:
        return [f for f in native if float(f["time_end"]) > start and float(f["time_start"]) < end]

    raw = [_describe(a, b, frames_in(a, b), threshold) for a, b in runs]
    merged_spans: list[tuple[float, float]] = []
    for start, end in runs:
        if merged_spans and start - merged_spans[-1][1] <= max_gap_to_merge:
            merged_spans[-1] = (merged_spans[-1][0], end)
        else:
            merged_spans.append((start, end))
    kept = [(a, b) for a, b in merged_spans if b - a >= min_region_duration]
    merged = [_describe(a, b, frames_in(a, b), threshold) for a, b in kept]
    return {"raw_vocal_regions": raw, "merged_vocal_regions": merged,
            "summary": {"raw_micro_regions": len(raw), "merged_regions": len(merged),
                        "raw_vocal_duration_seconds": sum(r["duration"] for r in raw),
                        "merged_vocal_duration_seconds": sum(r["duration"] for r in merged),
                        "gaps_fused": len(runs) - len(merged_spans),
                        "regions_removed_by_min_duration": len(merged_spans) - len(kept)}}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--max-gap-to-merge", type=float, default=2.0)
    parser.add_argument("--min-region-duration", type=float, default=1.0)
    args = parser.parse_args()
    frozen = json.loads(args.input.read_text(encoding="utf-8"))
    tracks = []
    for track in frozen["tracks"]:
        tracks.append({"track": track["track"], **postprocess_vocal_scores(
            track["native"], args.threshold, args.max_gap_to_merge, args.min_region_duration)})
    output = {"status": "DIAGNOSTIC_DERIVED_NOT_VOCAL_V1",
              "source_raw_output": str(args.input.relative_to(ROOT)).replace("\\", "/"),
              "source_raw_sha256": sha256(args.input),
              "parameters": {"threshold": args.threshold,
                             "max_gap_to_merge_seconds": args.max_gap_to_merge,
                             "min_region_duration_seconds": args.min_region_duration},
              "tracks": tracks}
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({t["track"]: t["summary"] for t in tracks}, ensure_ascii=False))


if __name__ == "__main__":
    main()
