"""Read-only audit (2026-10-26, Task B step 3): for every real track with a stored unified_phase, checks whether
it carries a real code_hash/generated_at (code_provenance_v1) and whether that hash matches the CURRENT
unified_phase_v1.py/phase_anchors_v1.py. Never writes anything, never regenerates anything - this is purely
diagnostic, to decide what the next (separate) regeneration step needs to cover.

Usage: python scripts/product/audit_code_provenance_v1.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import code_provenance_v1 as cpv  # noqa: E402

SUMMARY = ROOT / "output" / "memory_cue_library_preparation_v1" / "full_frozen_hvr_v1" / "summary.json"


def main() -> None:
    data = json.loads(SUMMARY.read_text(encoding="utf-8"))
    rows = [r for r in data["tracks"] if r.get("unified_phase")]
    print(f"rows with a stored unified_phase: {len(rows)} (of {len(data['tracks'])} total)")

    missing_field: list[dict] = []
    mismatched_hash: list[dict] = []
    current: list[dict] = []
    for r in rows:
        up = r["unified_phase"]
        if not up.get("code_hash"):
            missing_field.append(r)
        elif not cpv.unified_phase_is_current(up):
            mismatched_hash.append(r)
        else:
            current.append(r)

    print(f"missing code_hash/generated_at entirely (old format, never stamped): {len(missing_field)}")
    print(f"has a code_hash, but it does NOT match the current code: {len(mismatched_hash)}")
    print(f"current (hash present and matches today's code): {len(current)}")
    print()

    short_format = [r for r in missing_field if "origin" not in r["unified_phase"]]
    print(f"of the 'missing field' bucket, how many are the OLD SHORT format (no 'origin' either - the exact "
          f"'Test Armonia' case that motivated this step): {len(short_format)}")
    for r in short_format:
        print(f"  {r['content_id']}  {r['track']}")

    print()
    full_format_but_unstamped = [r for r in missing_field if "origin" in r["unified_phase"]]
    print(f"of the 'missing field' bucket, full-format (has 'origin') but still never stamped "
          f"(e.g. my own later Sistema A rollout, pre-dating this mechanism): {len(full_format_but_unstamped)}")

    out = ROOT / "output" / "code_provenance_audit_v1" / "result.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({
        "missing_field": [{"content_id": r["content_id"], "track": r["track"]} for r in missing_field],
        "mismatched_hash": [{"content_id": r["content_id"], "track": r["track"]} for r in mismatched_hash],
        "current": [{"content_id": r["content_id"], "track": r["track"]} for r in current],
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nfull list saved: {out}")


if __name__ == "__main__":
    main()
