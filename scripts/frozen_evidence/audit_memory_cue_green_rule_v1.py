"""Read-only transition audit under frozen GREEN-start and Vocal protections."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.rekordbox_memorycue_colors import MEMORY_CUE_COLOR_BY_LABEL, PRODUCT_STATE_COLOR_BY_BITS


SOURCE = ROOT / "output" / "three_bit_timeline_v1"
OUT = ROOT / "output" / "memory_cue_projection_v1" / "green_rule_audit_v1"
COLOR_LABEL_BY_VALUE = {value: label for label, value in MEMORY_CUE_COLOR_BY_LABEL.items()}
BITS = ("H", "V", "R")


def changed(previous: str, current: str) -> list[str]:
    return [name for name, left, right in zip(BITS, previous, current) if left != right]


def tier(previous: str, current: str, new_run: dict) -> tuple[int, str]:
    changes = changed(previous, current)
    if "V" in changes:
        return 1, "PROTECTED"
    if current == "000":
        return 2, "VERY IMPORTANT"
    if len([bit for bit in changes if bit in {"H", "R"}]) > 1 or new_run["quadrature_count"] > 1:
        return 3, "IMPORTANT"
    return 4, "COMPRESSION CANDIDATE"


def transitions(timeline: dict) -> list[dict]:
    runs = timeline["state_runs"]
    result = []
    # The first run is intentionally absent, including an initial 000.
    for index, run in enumerate(runs[1:], start=1):
        previous = runs[index - 1]
        following = runs[index + 1] if index + 1 < len(runs) else None
        changes = changed(previous["state_bits"], run["state_bits"])
        tier_number, tier_name = tier(previous["state_bits"], run["state_bits"], run)
        color_value = int(PRODUCT_STATE_COLOR_BY_BITS[run["state_bits"]])
        result.append({
            "cue_number": len(result) + 1,
            "timestamp_seconds": run["start_seconds"],
            "quadrature_index": run["start_quadrature"],
            "previous_state_bits": previous["state_bits"],
            "new_state_bits": run["state_bits"],
            "bits_changed": "/".join(changes) or "NONE",
            "resulting_color": COLOR_LABEL_BY_VALUE[color_value],
            "resulting_djmdcue_color": color_value,
            "new_run_duration_quadratures": run["quadrature_count"],
            "next_state_bits": following["state_bits"] if following else None,
            "forms_aba_excursion": bool(following and previous["state_bits"] == following["state_bits"]),
            "vocal_changes": "V" in changes,
            "enters_000": run["state_bits"] == "000",
            "exits_000": previous["state_bits"] == "000",
            "multiple_bits_change_simultaneously": len(changes) > 1,
            "tier": tier_number,
            "tier_name": tier_name,
        })
    return result


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    timelines = []
    for path in sorted(SOURCE.glob("*/timeline.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        items = transitions(data)
        timelines.append({
            "track_id": data["track_id"], "track": data["track"],
            "first_run": data["state_runs"][0]["state_bits"], "initial_green_cue": False,
            "total_cues_after_green_start_rule": len(items), "transitions": items,
        })
    mos = next(item for item in timelines if item["track_id"] == "mos")
    general = {
        "tracks_evaluated": len(timelines),
        "tracks_whose_first_run_is_000": [item["track"] for item in timelines if item["first_run"] == "000"],
        "green_cues_removed_solely_because_they_were_at_track_start": 0,
        "tracks_over_10_before_any_new_compression": [item["track"] for item in timelines if item["total_cues_after_green_start_rule"] > 10],
        "max_cues_before_any_new_compression": max(item["total_cues_after_green_start_rule"] for item in timelines),
    }
    payload = {"policy": {"green": "000 represents a later drop into no active H/V/R state; an initial 000 is implicit", "vocal_protection": "every V-bit boundary is protected", "compression_applied": False}, "without_you": mos, "general_rule_audit": general, "rekordbox_db_written": False}
    (OUT / "summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fields = list(mos["transitions"][0])
    with (OUT / "without_you_transitions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields); writer.writeheader(); writer.writerows(mos["transitions"])
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
