"""Compare existing and Vocal-protected projection on materialized H/V/R timelines."""
from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.memory_cue_projection import project_state_runs


SOURCE = ROOT / "output" / "three_bit_timeline_v1"
OUT = ROOT / "output" / "memory_cue_projection_v1" / "vocal_protection_audit.json"


def main() -> None:
    tracks = []
    for path in sorted(SOURCE.glob("*/timeline.json")):
        timeline = json.loads(path.read_text(encoding="utf-8"))
        runs = timeline["state_runs"]
        old_removed, old_cues = project_state_runs(runs, protect_vocal_transitions=False)
        new_removed, new_cues = project_state_runs(runs, protect_vocal_transitions=True)
        tracks.append({
            "track_id": timeline["track_id"], "track": timeline["track"], "state_runs": len(runs),
            "cues_before_compression": len(runs) - 1,
            "cues_after_current_compression": len(old_cues),
            "cues_after_vocal_protection": len(new_cues),
            "current_removed_excursions": old_removed,
            "vocal_protected_removed_excursions": new_removed,
            "over_10_after_vocal_protection": len(new_cues) > 10,
        })
    result = {
        "scope": "all materialized H/V/R timelines in output/three_bit_timeline_v1",
        "tracks_evaluated": len(tracks), "tracks": tracks,
        "tracks_over_10_after_vocal_protection": [track["track"] for track in tracks if track["over_10_after_vocal_protection"]],
        "max_cues_after_vocal_protection": max((track["cues_after_vocal_protection"] for track in tracks), default=0),
        "rekordbox_db_written": False,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
