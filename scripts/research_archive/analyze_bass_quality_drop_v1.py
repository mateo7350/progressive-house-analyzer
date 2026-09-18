"""Drop-localization pass over the existing bass-quality diagnostic v1 data.

Read-only follow-up: consumes
output/bass_quality_diagnostic_v1/timelines/<track>.json (already
materialized by scripts/run_bass_quality_diagnostic_v1.py) and does not
re-run audio analysis, does not touch any frozen component, and does not
modify any prior output. It only locates, per track, quadratures where a
band level drops sharply relative to that same track's own active median,
and labels each such event descriptively.

Scope (explicit, per user instruction):
    - No new bands, no new features.
    - No classifier, no score, no productive detector. The A/B/C label
      below is a fixed, documented, descriptive triage rule for reading
      the events, not a detector to integrate anywhere.
    - Bands and features are exactly those already in the diagnostic:
      30-60 Hz, 60-150 Hz, 30-150 Hz, broadband, crest 30-150, envelope
      CV 30-150, mono-fold loss 30-150.

Drop detection rule (fixed, per-track, robust, documented):
    For a given band and track, z = (median - value) / (1.4826 * MAD)
    using only that track's own active quadratures (no cross-track
    normalization). A quadrature is flagged for that band if z >= 2.0.
    This mirrors "falls strongly relative to the track's own active
    median" literally - it is a threshold for *locating events to read*,
    not a threshold proposed for production use.

Event classification rule (fixed, documented):
    broadband_drop_db = track_median_broadband - broadband_value (event quadrature)
    low_drop_db = max drop_db among the bands that triggered the event
    A. full-arrangement breakdown: broadband_drop_db >= 0.6 * low_drop_db
    B. low-end-specific weakening: broadband_drop_db <= 0.25 * low_drop_db
       (or broadband z < 1.0, i.e. broadband barely moved)
    C. ambiguous: everything in between
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DIAG_DIR = ROOT / "output" / "bass_quality_diagnostic_v1"
TIMELINES_DIR = DIAG_DIR / "timelines"
OUT_DIR = DIAG_DIR / "drop_analysis"

TRACKS = {
    "closure": "weak_broken",
    "coaster": "weak_broken",
    "running_in_circles": "good_solid",
    "escape_velocity": "good_solid",
}

Z_FLAG_THRESHOLD = 2.0
BROADBAND_TRACKS_RATIO = 0.6
BROADBAND_INDEPENDENT_RATIO = 0.25
BROADBAND_BARE_Z = 1.0

BAND_LEVEL_KEYS = {
    "b_30_60": "b_30_60_rms",
    "b_60_150": "b_60_150_rms",
    "b_30_150": "b_30_150_rms",
}


def db(power_ratio, floor=1e-12):
    return float(10 * np.log10(max(power_ratio, floor)))


def level_dbfs(rms_value):
    return db(float(rms_value) ** 2)


def robust_z(values, value):
    values = np.asarray(values, dtype=np.float64)
    med = float(np.median(values))
    mad = float(np.median(np.abs(values - med)))
    scale = 1.4826 * mad
    if scale < 1e-9:
        return 0.0, med
    return float((med - value) / scale), med


def load_track(track_id):
    payload = json.loads((TIMELINES_DIR / f"{track_id}.json").read_text(encoding="utf-8"))
    return payload["quadratures"]


def build_rows(track_id, label, quadratures):
    broadband_levels = [q["broadband_dbfs"] for q in quadratures]
    band_levels = {
        band: [level_dbfs(q[key]) for q in quadratures] for band, key in BAND_LEVEL_KEYS.items()
    }
    ratio_keys = {
        "b_30_60": "b_30_60_energy_ratio_db_vs_broadband",
        "b_60_150": "b_60_150_energy_ratio_db_vs_broadband",
        "b_30_150": "b_30_150_energy_ratio_db_vs_broadband",
    }

    rows = []
    for i, q in enumerate(quadratures):
        row = {
            "track_id": track_id,
            "label": label,
            "quadrature": q["quadrature"],
            "start_seconds": q["start_seconds"],
            "end_seconds": q["end_seconds"],
            "level_30_60_db": band_levels["b_30_60"][i],
            "level_60_150_db": band_levels["b_60_150"][i],
            "level_30_150_db": band_levels["b_30_150"][i],
            "level_broadband_db": broadband_levels[i],
            "ratio_30_60_vs_broadband_db": q[ratio_keys["b_30_60"]],
            "ratio_60_150_vs_broadband_db": q[ratio_keys["b_60_150"]],
            "ratio_30_150_vs_broadband_db": q[ratio_keys["b_30_150"]],
            "crest_30_150_db": q["low_30_150_crest_db"],
            "envelope_cv_30_150": q["low_30_150_envelope_cv"],
            "mono_fold_loss_30_150_db": (q.get("stereo_integrity", {}).get("b_30_150") or {}).get("mono_fold_loss_db"),
        }
        rows.append(row)

    z_tables = {}
    for band, levels in {**band_levels, "broadband": broadband_levels}.items():
        z_tables[band] = [robust_z(levels, v) for v in levels]

    for i, row in enumerate(rows):
        for band in BAND_LEVEL_KEYS:
            z, med = z_tables[band][i]
            row[f"z_drop_{band}"] = z
            row[f"track_median_{band}_db"] = med
        z_bb, med_bb = z_tables["broadband"][i]
        row["z_drop_broadband"] = z_bb
        row["track_median_broadband_db"] = med_bb
        row["flagged"] = any(row[f"z_drop_{band}"] >= Z_FLAG_THRESHOLD for band in BAND_LEVEL_KEYS)

    return rows


def classify_event(row):
    triggered = [band for band in BAND_LEVEL_KEYS if row[f"z_drop_{band}"] >= Z_FLAG_THRESHOLD]
    level_field = {"b_30_60": "level_30_60_db", "b_60_150": "level_60_150_db", "b_30_150": "level_30_150_db"}
    drop_by_band = {band: row[f"track_median_{band}_db"] - row[level_field[band]] for band in BAND_LEVEL_KEYS}
    low_drop_db = max(drop_by_band[band] for band in triggered)
    broadband_drop_db = row["track_median_broadband_db"] - row["level_broadband_db"]
    z_bb = row["z_drop_broadband"]

    if broadband_drop_db >= BROADBAND_TRACKS_RATIO * low_drop_db:
        classification = "A"
        classification_label = "full_arrangement_breakdown"
    elif broadband_drop_db <= BROADBAND_INDEPENDENT_RATIO * low_drop_db or z_bb < BROADBAND_BARE_Z:
        classification = "B"
        classification_label = "low_end_specific_weakening"
    else:
        classification = "C"
        classification_label = "ambiguous"

    return {
        "quadrature": row["quadrature"],
        "start_seconds": row["start_seconds"],
        "end_seconds": row["end_seconds"],
        "bands_triggered": triggered,
        "drop_db_by_band": drop_by_band,
        "max_low_drop_db": low_drop_db,
        "broadband_drop_db": broadband_drop_db,
        "broadband_z": z_bb,
        "broadband_also_dropped": z_bb >= Z_FLAG_THRESHOLD,
        "classification": classification,
        "classification_label": classification_label,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "plots").mkdir(exist_ok=True)

    all_rows = []
    all_events = {}
    for track_id, label in TRACKS.items():
        quadratures = load_track(track_id)
        rows = build_rows(track_id, label, quadratures)
        all_rows.extend(rows)
        events = [classify_event(row) for row in rows if row["flagged"]]
        all_events[track_id] = events

    import csv

    per_q_fields = list(all_rows[0].keys())
    with (OUT_DIR / "per_quadrature_drop_analysis.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=per_q_fields)
        writer.writeheader()
        writer.writerows(all_rows)

    summary_rows = []
    for track_id, label in TRACKS.items():
        events = all_events[track_id]
        total_q = sum(1 for r in all_rows if r["track_id"] == track_id)
        by_class = {c: sum(1 for e in events if e["classification"] == c) for c in ("A", "B", "C")}
        by_band = {
            band: sum(1 for e in events if band in e["bands_triggered"]) for band in BAND_LEVEL_KEYS
        }
        summary_rows.append(
            {
                "track_id": track_id,
                "label": label,
                "active_quadratures": total_q,
                "drop_events_total": len(events),
                "drop_events_rate": len(events) / total_q if total_q else None,
                "events_A_full_arrangement": by_class["A"],
                "events_B_low_end_specific": by_class["B"],
                "events_C_ambiguous": by_class["C"],
                "events_triggering_30_60": by_band["b_30_60"],
                "events_triggering_60_150": by_band["b_60_150"],
                "events_triggering_30_150": by_band["b_30_150"],
            }
        )

    with (OUT_DIR / "weak_vs_good_drop_summary.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary_rows[0].keys()))
        writer.writeheader()
        writer.writerows(summary_rows)

    events_payload = {
        track_id: {"label": TRACKS[track_id], "events": events} for track_id, events in all_events.items()
    }
    (OUT_DIR / "drop_events.json").write_text(json.dumps(events_payload, indent=2), encoding="utf-8")

    # plots: per-track band levels across quadrature index with flagged events marked
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    for track_id in TRACKS:
        track_rows = [r for r in all_rows if r["track_id"] == track_id]
        track_rows.sort(key=lambda r: r["quadrature"])
        qs = [r["quadrature"] for r in track_rows]
        fig, ax = plt.subplots(figsize=(10, 4))
        ax.plot(qs, [r["level_broadband_db"] for r in track_rows], label="broadband", color="black", linewidth=1)
        ax.plot(qs, [r["level_30_60_db"] for r in track_rows], label="30-60 Hz", color="tab:red")
        ax.plot(qs, [r["level_60_150_db"] for r in track_rows], label="60-150 Hz", color="tab:orange")
        ax.plot(qs, [r["level_30_150_db"] for r in track_rows], label="30-150 Hz", color="tab:blue", linestyle="--")
        flagged_qs = [e["quadrature"] for e in all_events[track_id]]
        for fq in flagged_qs:
            ax.axvline(fq, color="grey", alpha=0.3, linewidth=1)
        ax.set_title(f"{track_id} ({TRACKS[track_id]}) - band levels per quadrature, flagged drops shaded")
        ax.set_xlabel("quadrature")
        ax.set_ylabel("dBFS")
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(OUT_DIR / "plots" / f"{track_id}_band_levels.png", dpi=130)
        plt.close(fig)

    print(json.dumps({tid: {"active_quadratures": r["active_quadratures"], "drop_events_total": r["drop_events_total"], "A": r["events_A_full_arrangement"], "B": r["events_B_low_end_specific"], "C": r["events_C_ambiguous"]} for tid, r in zip(TRACKS, summary_rows)}, indent=2))


if __name__ == "__main__":
    main()
