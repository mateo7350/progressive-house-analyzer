"""READ-ONLY dry-run: what would post_vocal_v2 (real-coverage V rule) change in the old frozen H/V/R library?

Nothing is regenerated or written outside output/vocal_rule_v2_dryrun_v1/. Inputs are the stored summary.json and the
stored raw native vocal scores (the model is never run). The projection uses the unchanged
``src.memory_cue_projection.project_state_runs`` and the canonical colour map.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from post_vocal_v2 import MIN_REAL_COVERAGE, VOCAL_RULE_VERSION, post_vocal_v2  # noqa: E402
from src.memory_cue_projection import project_state_runs  # noqa: E402
from src.rekordbox_memorycue_colors import MEMORY_CUE_COLOR_BY_LABEL, PRODUCT_STATE_COLOR_BY_BITS, state_color  # noqa: E402

LIB = ROOT / "output" / "memory_cue_library_preparation_v1" / "full_frozen_hvr_v1"
OUT = ROOT / "output" / "vocal_rule_v2_dryrun_v1"
LABEL_BY_INT = {v: k for k, v in MEMORY_CUE_COLOR_BY_LABEL.items()}


def label(bits: str, scheme: str | None = None) -> str:
    """Colour label of ``bits``: H/V/R table by default, the Melody V1 table for scheme "MVR"."""
    return LABEL_BY_INT[PRODUCT_STATE_COLOR_BY_BITS[bits] if scheme in (None, "HVR") else state_color(bits, scheme)]


def state_runs(rows: list[dict]) -> list[dict]:
    """Same run construction as the frozen preparation script (copied logic, not imported). Rows of a Melody V1 track
    carry ``state_scheme`` "MVR" (colour from that table) and ``protected`` (Evidencia breve: never compressed)."""
    result, i = [], 0
    while i < len(rows):
        j = i + 1
        while j < len(rows) and rows[j]["state_bits"] == rows[i]["state_bits"]:
            j += 1
        run = {"run": len(result) + 1, "start_quadrature": rows[i]["quadrature"], "end_quadrature": rows[j - 1]["quadrature"],
               "start_seconds": rows[i]["start_seconds"], "end_seconds": rows[j - 1]["end_seconds"], "state_bits": rows[i]["state_bits"],
               "color": label(rows[i]["state_bits"], rows[i].get("state_scheme")), "quadrature_count": j - i}
        if any(r.get("protected") for r in rows[i:j]):
            run["protected"] = True
        result.append(run)
        i = j
    return result


def project(rows: list[dict]) -> list[dict]:
    cues = project_state_runs(state_runs(rows), protect_vocal_transitions=True)[1]
    scheme = rows[0].get("state_scheme") if rows else None
    if scheme and scheme != "HVR":
        cues = [{**c, "state_scheme": scheme} for c in cues]
    return cues


def compare_cues(old: list[dict], new: list[dict]) -> dict:
    o = {c["quadrature"]: c["state_bits"] for c in old}
    n = {c["quadrature"]: c["state_bits"] for c in new}
    added = [q for q in n if q not in o]
    removed = [q for q in o if q not in n]
    recolored = [q for q in n if q in o and label(n[q]) != label(o[q])]
    return {"cues_added": len(added), "cues_removed": len(removed), "cues_recolored": len(recolored),
            "cues_unchanged": sum(1 for q in n if q in o and n[q] == o[q]), "cue_changes_total": len(added) + len(removed) + len(recolored)}


def main() -> dict:
    summary = json.loads((LIB / "summary.json").read_text(encoding="utf-8"))
    OUT.mkdir(parents=True, exist_ok=True)
    rows_out, baseline_mismatch = [], 0
    for tr in summary["tracks"]:
        raw = LIB / "vocal" / f"{tr['audio_sha256']}.json"
        if not raw.is_file():
            continue
        native = json.loads(raw.read_text(encoding="utf-8"))["native"]
        quads = tr["quadratures"]
        old_cues = project(quads)
        if [(c["quadrature"], c["state_bits"]) for c in old_cues] != [(c["quadrature"], c["state_bits"]) for c in tr["projected_cues"]]:
            baseline_mismatch += 1  # the re-projection with the stored bits must reproduce the stored cues
        bits, meta = post_vocal_v2(native, quads)
        new_rows = []
        for q, v in zip(quads, bits):
            state = f"{q['harmonic']}{v}{q['rhythm_loaded']}"
            new_rows.append({**q, "vocal": v, "state_bits": state})
        new_cues = project(new_rows)
        to1 = sum(1 for q, v in zip(quads, bits) if q["vocal"] == 0 and v == 1)
        to0 = sum(1 for q, v in zip(quads, bits) if q["vocal"] == 1 and v == 0)
        rows_out.append({"track": tr["track"], "content_id": tr["content_id"], "quadratures": len(quads), "v1_old": sum(q["vocal"] for q in quads), "v1_new": sum(bits),
                         "v_bits_1_to_0": to0, "v_bits_0_to_1": to1, "cues_old": len(old_cues), "cues_new": len(new_cues), "cue_count_delta": len(new_cues) - len(old_cues),
                         "over_10_old": len(old_cues) > 10, "over_10_new": len(new_cues) > 10, **compare_cues(old_cues, new_cues)})
    with (OUT / "tracks.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows_out[0]))
        w.writeheader()
        w.writerows(rows_out)
    changed = [r for r in rows_out if r["cue_changes_total"] or r["v_bits_1_to_0"] or r["v_bits_0_to_1"]]
    top = sorted(rows_out, key=lambda r: (-r["cue_changes_total"], -(r["v_bits_1_to_0"] + r["v_bits_0_to_1"]), r["track"]))[:10]
    result = {
        "rule": VOCAL_RULE_VERSION, "min_real_coverage": MIN_REAL_COVERAGE, "tracks": len(rows_out), "baseline_reprojection_mismatches": baseline_mismatch,
        "v_bits_1_to_0": sum(r["v_bits_1_to_0"] for r in rows_out), "v_bits_0_to_1": sum(r["v_bits_0_to_1"] for r in rows_out),
        "v1_total_old": sum(r["v1_old"] for r in rows_out), "v1_total_new": sum(r["v1_new"] for r in rows_out), "quadratures_total": sum(r["quadratures"] for r in rows_out),
        "tracks_with_any_v_change": sum(1 for r in rows_out if r["v_bits_1_to_0"] or r["v_bits_0_to_1"]), "tracks_with_cue_changes": sum(1 for r in rows_out if r["cue_changes_total"]),
        "cues_old_total": sum(r["cues_old"] for r in rows_out), "cues_new_total": sum(r["cues_new"] for r in rows_out),
        "cues_added": sum(r["cues_added"] for r in rows_out), "cues_removed": sum(r["cues_removed"] for r in rows_out), "cues_recolored": sum(r["cues_recolored"] for r in rows_out),
        "tracks_cue_count_changes": sum(1 for r in rows_out if r["cue_count_delta"]), "tracks_over_10_old": sum(r["over_10_old"] for r in rows_out), "tracks_over_10_new": sum(r["over_10_new"] for r in rows_out),
        "top10_most_cue_changes": [{k: r[k] for k in ("track", "v_bits_1_to_0", "v_bits_0_to_1", "cues_old", "cues_new", "cues_added", "cues_removed", "cues_recolored", "cue_changes_total")} for r in top],
        "nothing_written_outside": str(OUT),
    }
    (OUT / "summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


if __name__ == "__main__":
    r = main()
    print(json.dumps({k: v for k, v in r.items() if k != "top10_most_cue_changes"}, ensure_ascii=False))
    for t in r["top10_most_cue_changes"]:
        print(t)
