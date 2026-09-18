"""Read-only inspection of raw M.O.S. 3-bit state runs; no compression decisions."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "three_bit_timeline_v1" / "mos" / "timeline.json"
TARGET = ROOT / "output" / "three_bit_timeline_v1" / "mos_run_inspection.json"
NAMES = ("H", "V", "R")


def changed(before: str | None, after: str | None) -> list[str]:
    if before is None or after is None:
        return []
    return [name for name, left, right in zip(NAMES, before, after) if left != right]


def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    runs = source["state_runs"]
    rows = []
    for i, run in enumerate(runs):
        previous = runs[i - 1]["state_bits"] if i else None
        following = runs[i + 1]["state_bits"] if i + 1 < len(runs) else None
        bits = run["state_bits"]
        is_single = run["quadrature_count"] == 1
        returns = previous is not None and following is not None and previous == following
        temporary = bool(is_single and returns)
        rows.append({
            "run_index": run["run"], "start_quadrature": run["start_quadrature"], "end_quadrature": run["end_quadrature"],
            "length_quadratures": run["quadrature_count"], "start_seconds": run["start_seconds"], "end_seconds": run["end_seconds"],
            "duration_seconds": run["end_seconds"] - run["start_seconds"],
            "H": int(bits[0]), "V": int(bits[1]), "R": int(bits[2]), "state_bits": bits, "color": run["color"],
            "previous_state": previous, "next_state": following,
            "bits_changed_on_entry": changed(previous, bits), "bits_changed_on_exit": changed(bits, following),
            "single_quadrature_run": is_single, "returns_to_previous_state_after_run": returns, "temporary_excursion": temporary,
        })
    lengths = np.asarray([row["length_quadratures"] for row in rows], dtype=float)
    summary = {"total_runs": len(rows), "single_quadrature_runs": sum(row["single_quadrature_run"] for row in rows), "two_quadrature_runs": sum(row["length_quadratures"] == 2 for row in rows), "temporary_excursions_A_B_A": sum(row["temporary_excursion"] for row in rows), "shortest_run_length_quadratures": int(lengths.min()), "median_run_length_quadratures": float(np.median(lengths)), "longest_run_length_quadratures": int(lengths.max())}
    result = {"status": "RAW_RUN_INSPECTION_ONLY", "track": source["track"], "source": str(SOURCE.relative_to(ROOT)).replace("\\", "/"), "runs": rows, "summary": summary, "compression": "not implemented; no state changed"}
    TARGET.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
