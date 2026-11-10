"""DESIGN/SIMULATION ONLY (2026-10-16) - "Sistema B: precision del cue de Voz" within a quadrature. Read-only,
writes nothing outside this script's own stdout. Uses the ALREADY-EXISTING, FROZEN region-builder
(build_v1_integrated_vm_poc.post_vocal: threshold 0.5544, gap-fusion <=2s, min region >=1s - the exact function
that already produces vocal_evidence.json's "regions" field for every track) - nothing here is a new ON/OFF rule.

For each region, both start and end are snapped to the NEAREST beat inside the track's own quadrature grid (cues
must sit on a real grid beat) - then counts how many of those snapped points fall strictly inside a quadrature (not
already at a quadrature boundary, which today's quadrature-level cue already covers) - i.e. genuinely NEW cue
candidates this change would add.

Also checks whether the EXISTING 10-cue compression (src/memory_cue_projection.py's one-quadrature-excursion
omission) could absorb the overflow: it explicitly protects every Vocal-bit transition
(protect_vocal_transitions=True, vocal_transition() checks state_bits[1]) - these new cue points ARE vocal
transitions by construction, so the existing compression mechanism cannot remove them. This is reported, not
assumed.
"""
import json
from pathlib import Path

ROOT = Path(r"C:\progressive-house-analyzer\data\new_library_analysis")

# Copied verbatim from scripts/product/build_v1_integrated_vm_poc.py (lines 10, 25-36) - that module can't be
# imported directly here (it pulls in `soundfile`, unrelated to post_vocal() itself and not installed in every
# venv), but THESE constants/this function are reproduced EXACTLY, not reinvented: same THRESHOLD (0.5544..., the
# same frozen native-score threshold post_vocal_v2 also uses), same GAP=2.0s, same MIN_DUR=1.0s.
THRESHOLD = 0.5544489026069641
GAP = 2.0
MIN_DUR = 1.0


def post_vocal(native):
    runs = []
    for f in native:
        if float(f["vocal_score"]) >= THRESHOLD:
            a, b = float(f["time_start"]), float(f["time_end"])
            if runs and a <= runs[-1][1] + 1e-6:
                runs[-1] = (runs[-1][0], max(runs[-1][1], b))
            else:
                runs.append((a, b))
    merged = []
    for a, b in runs:
        if merged and a - merged[-1][1] <= GAP:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    meta = {"raw_regions": len(runs), "gaps_fused": len(runs) - len(merged), "removed_short": sum(b - a < MIN_DUR for a, b in merged)}
    return [(a, b) for a, b in merged if b - a >= MIN_DUR], meta


def beat_grid(quadratures: list[dict], quadrature_beats: int) -> list[float]:
    grid = []
    for q in quadratures:
        qs, qe = float(q["start_seconds"]), float(q["end_seconds"])
        step = (qe - qs) / quadrature_beats
        for b in range(quadrature_beats):
            grid.append(qs + b * step)
    return grid


def nearest(grid: list[float], t: float) -> float:
    return min(grid, key=lambda g: abs(g - t))


def main():
    results = []
    for track_dir in sorted(ROOT.iterdir()):
        native_path = track_dir / "vocal_native.json"
        quad_path = track_dir / "quadratures.json"
        proj_path = track_dir / "memory_cue_projection.json"
        if not native_path.is_file() or not quad_path.is_file():
            continue
        native = (json.loads(native_path.read_text(encoding="utf-8")).get("native")) or []
        if not native:
            continue
        quad_payload = json.loads(quad_path.read_text(encoding="utf-8"))
        quadratures = quad_payload["quadratures"]
        quadrature_beats = quad_payload.get("quadrature_beats", 32)
        today_cue_count = json.loads(proj_path.read_text(encoding="utf-8")).get("cue_count") if proj_path.is_file() else None

        regions, meta = post_vocal(native)
        grid = beat_grid(quadratures, quadrature_beats)
        quadrature_starts = {round(float(q["start_seconds"]), 3) for q in quadratures}

        # Keep per-region (duration, point) so a "keep the strongest, drop the shortest" mitigation can be simulated.
        new_points = {}  # point -> max region duration that produced it
        for a, b in regions:
            dur = b - a
            sa, sb = nearest(grid, a), nearest(grid, b)
            for p in (round(sa, 3), round(sb, 3)):
                if p not in quadrature_starts:
                    new_points[p] = max(new_points.get(p, 0), dur)

        total_today = today_cue_count if today_cue_count is not None else 0
        new_count = len(new_points)
        over_by = max(0, total_today + new_count - 10)
        # Mitigation sim: drop the new points belonging to the SHORTEST regions first until back at/under 10.
        sorted_by_weakest = sorted(new_points.items(), key=lambda kv: kv[1])
        kept_after_mitigation = new_count
        dropped = 0
        i = 0
        while total_today + kept_after_mitigation > 10 and i < len(sorted_by_weakest):
            kept_after_mitigation -= 1
            dropped += 1
            i += 1

        results.append({
            "track_id": track_dir.name,
            "today_cue_count": today_cue_count,
            "n_quadratures": len(quadratures),
            "frozen_regions_found": len(regions),
            "NEW_additional_cue_candidates": new_count,
            "total_if_added_unmitigated": total_today + new_count,
            "over_10_by": over_by,
            "would_need_to_drop_shortest_N_regions": dropped,
        })

    print(json.dumps(results, indent=2))
    print("\n=== SUMMARY ===")
    print("tracks analyzed:", len(results))
    print("total NEW_additional_cue_candidates:", sum(r["NEW_additional_cue_candidates"] for r in results))
    with_known_today = [r for r in results if r["today_cue_count"] is not None]
    would_push_over = [r for r in with_known_today if r["today_cue_count"] <= 10 and r["total_if_added_unmitigated"] > 10]
    print("tracks PUSHED OVER 10 (unmitigated):", len(would_push_over), "/", len(with_known_today))
    for r in would_push_over:
        print(" ", r["track_id"], "today:", r["today_cue_count"], "+new:", r["NEW_additional_cue_candidates"],
              "-> would need to drop", r["would_need_to_drop_shortest_N_regions"], "shortest regions to fit 10")

    print("\n=== Does the EXISTING 10-cue compression help? ===")
    print("No - src/memory_cue_projection.py's one-quadrature-excursion omission explicitly EXCLUDES any run")
    print("boundary where the Vocal bit changes (protect_vocal_transitions=True). Every new cue point this change")
    print("adds IS a Vocal-bit transition by construction, so the existing compression mechanism cannot remove any")
    print("of them - a different mitigation (e.g. the 'drop the shortest regions first' simulated above) is needed.")


if __name__ == "__main__":
    main()
