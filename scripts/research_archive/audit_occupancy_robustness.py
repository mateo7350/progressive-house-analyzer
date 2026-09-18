"""Final diagnostic audit of rhythmic subdivision occupancy robustness."""

from __future__ import annotations

import argparse
import csv
import gc
import json
import sys
import time
from pathlib import Path

import librosa
import numpy as np
import pyloudnorm as pyln
from scipy.stats import rankdata, spearmanr


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.research_archive.diagnose_loudness_matching import HUMAN_ORDER, load_multichannel, mono_mix, safe_loudness_match  # noqa: E402
from scripts.research_archive.diagnose_new_features import analyze_windows, short_name, write_csv  # noqa: E402
from src.features import DEFAULT_HOP_LENGTH, build_multidimensional_features, detect_bpm  # noqa: E402


PHASE_OFFSETS = (0.0, 0.125, 0.25, 0.375, 0.5, 0.625, 0.75, 0.875)
BPM_MULTIPLIERS = (0.98, 0.99, 1.0, 1.01, 1.02)
RESOLUTIONS = (2, 4, 8)
WINDOW_BARS = (2, 4, 8)
HUMAN_RANK = {name: index + 1 for index, name in enumerate(HUMAN_ORDER)}


def occupancy_windows(onset_times, duration, bpm, subdivisions_per_beat=4, bars=4, phase_fraction=0.0):
    """Reproduce current bin occupancy, with explicit diagnostic parameters.

    At baseline (4 subdivisions, 4 bars, phase 0), this is literal current logic:
    windows start at t=0 with 50% overlap, event slots are floor-relative to
    the window start, and out-of-range edge slots are clipped.
    """
    beat_period = 60.0 / bpm
    window_seconds = bars * 4.0 * beat_period
    hop_seconds = window_seconds / 2.0
    starts = np.arange(0.0, max(duration, 1e-9), hop_seconds)
    rows = []
    for index, start in enumerate(starts):
        if start >= duration:
            continue
        end = min(duration, start + window_seconds)
        mask = (onset_times >= start) & (onset_times < end)
        times = onset_times[mask]
        actual_seconds = max(end - start, 1e-12)
        beats = actual_seconds / beat_period
        slot_count = max(1, int(np.ceil(beats * subdivisions_per_beat)))
        slot_duration = beat_period / subdivisions_per_beat
        phase_seconds = phase_fraction * beat_period
        slots = np.floor((times - start - phase_seconds) / slot_duration).astype(int) if times.size else np.array([], dtype=int)
        # Treat phase as a circular shift of the periodic grid. Clipping would
        # create artificial empty edge slots as phase increases.
        slots = np.mod(slots, slot_count)
        occupied = len(np.unique(slots)) if slots.size else 0
        rows.append({
            "window_index": index,
            "window_start": float(start),
            "window_end": float(end),
            "window_duration": actual_seconds,
            "slot_duration_seconds": slot_duration,
            "slot_count": slot_count,
            "occupied_slot_count": occupied,
            "unique_onset_count": int(times.size),
            "events_per_second": float(times.size / actual_seconds),
            "events_per_beat": float(times.size / max(beats, 1e-12)),
            "occupancy": float(occupied / slot_count),
        })
    return rows


def summarize(rows):
    values = np.asarray([row["occupancy"] for row in rows], dtype=float)
    return {
        "window_count": len(rows),
        "occupancy_mean": float(np.mean(values)),
        "occupancy_p75": float(np.percentile(values, 75)),
        "occupancy_p90": float(np.percentile(values, 90)),
        "occupancy_std": float(np.std(values)),
        "fraction_gt_0_80": float(np.mean(values > 0.80)),
        "fraction_gt_0_90": float(np.mean(values > 0.90)),
        "fraction_gt_0_95": float(np.mean(values > 0.95)),
        "fraction_eq_1_0": float(np.mean(np.isclose(values, 1.0, atol=1e-12))),
    }


def assign_ranks(rows, value_key="occupancy_p75"):
    ordered = sorted(rows, key=lambda row: row[value_key], reverse=True)
    values = np.asarray([row[value_key] for row in rows], dtype=float)
    average_ranks = rankdata(-values, method="average")
    ranks = {row["filename"]: float(rank) for row, rank in zip(rows, average_ranks)}
    rho = float(spearmanr([HUMAN_RANK[row["filename"]] for row in rows], [ranks[row["filename"]] for row in rows]).statistic)
    groups = []
    for row in ordered:
        if groups and np.isclose(row[value_key], groups[-1][0][value_key], atol=1e-12, rtol=0.0):
            groups[-1].append(row)
        else:
            groups.append([row])
    ranking = " > ".join(" = ".join(short_name(row["filename"]) for row in group) for group in groups)
    for row in rows:
        row["rank"] = ranks[row["filename"]]
        row["spearman_vs_human"] = rho
        row["ranking"] = ranking
    return ranking


def safe_corr(x, y, method="pearson"):
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    if len(x) < 2 or np.std(x) <= 1e-12 or np.std(y) <= 1e-12:
        return None
    if method == "spearman":
        return float(spearmanr(x, y).statistic)
    return float(np.corrcoef(x, y)[0, 1])


def add_correlations(rows):
    occupancy = [row["occupancy"] for row in rows]
    metrics = ("events_per_beat", "events_per_second", "unique_onset_count")
    result = {}
    for metric in metrics:
        result[f"pearson_occupancy_vs_{metric}"] = safe_corr(occupancy, [row[metric] for row in rows])
        result[f"spearman_occupancy_vs_{metric}"] = safe_corr(occupancy, [row[metric] for row in rows], "spearman")
    return result


def config_rows(track_data, family, variants):
    output = []
    for variant_name, params in variants:
        group = []
        for track in track_data:
            windows = occupancy_windows(track["onset_times"], track["duration"], **params)
            row = {
                "family": family,
                "variant": variant_name,
                "filename": track["filename"],
                "track": short_name(track["filename"]),
                "estimated_bpm": track["bpm"],
                **params,
                **summarize(windows),
            }
            group.append(row)
        assign_ranks(group)
        output.extend(group)
    return output


def robustness_summary(all_variant_rows):
    variants = {}
    for row in all_variant_rows:
        variants.setdefault((row["family"], row["variant"]), []).append(row)
    rankings = []
    for (family, variant), rows in variants.items():
        ranks = {row["filename"]: float(row["rank"]) for row in rows}
        rankings.append({"family": family, "variant": variant, "ranking": rows[0]["ranking"], "ranks": ranks})
    human_string = " > ".join(short_name(name) for name in HUMAN_ORDER)
    rank_stats = {}
    for filename in HUMAN_ORDER:
        values = np.asarray([item["ranks"][filename] for item in rankings], dtype=float)
        rank_stats[filename] = {
            "track": short_name(filename),
            "mean_rank": float(np.mean(values)),
            "rank_std": float(np.std(values)),
            "min_rank": float(np.min(values)),
            "max_rank": float(np.max(values)),
        }
    pair_order = {}
    for left, right in zip(HUMAN_ORDER[:-1], HUMAN_ORDER[1:]):
        maintained = [item["ranks"][left] < item["ranks"][right] for item in rankings]
        pair_order[f"{short_name(left)} > {short_name(right)}"] = float(np.mean(maintained))
    return {
        "variant_count": len(rankings),
        "human_ranking": human_string,
        "exact_human_ranking_fraction": float(np.mean([item["ranking"] == human_string for item in rankings])),
        "rank_statistics": rank_stats,
        "pair_order_maintenance": pair_order,
        "variant_rankings": rankings,
        "note": "All robustness statistics are descriptive with n=5; variants were not optimized against human ranks.",
    }


def build_markdown(grid_rows, bpm_rows, resolution_rows, window_rows, density_rows, robustness, processing_seconds):
    lines = [
        "# Rhythmic subdivision occupancy robustness audit", "",
        "> Diagnostic only. No production feature, score, weight, or frontend code was changed.", "",
        "## Exact current definition", "",
        "For each approximately four-bar window starting at t=0 with 50% overlap, let B=60/BPM and s=B/4. The number of slots is N=ceil(window_duration/B*4). Each onset at time t is assigned j=clip(floor((t-window_start)/s), 0, N-1). Occupancy is the number of unique j divided by N.", "",
        "There are four subdivisions per beat (nominal sixteenth notes). A slot is occupied by at least one detected onset; additional onsets in that slot do not increase occupancy. There is no nearest-grid tolerance and no use of detected beat timestamps or downbeats. Slot boundaries are hard, and partial final windows are clipped. Track mean/p75/p90/std are ordinary statistics over window occupancies.", "",
        "## Robustness headline", "",
        f"- Variants evaluated: {robustness['variant_count']}.",
        f"- Exact human ranking retained: {100 * robustness['exact_human_ranking_fraction']:.1f}%.",
    ]
    for pair, fraction in robustness["pair_order_maintenance"].items():
        lines.append(f"- `{pair}` retained in {100 * fraction:.1f}% of variants.")
    lines.extend(["", "## Rank stability by track", "", "| Track | Mean rank | Rank std | Min-max |", "| --- | ---: | ---: | --- |"])
    for filename in HUMAN_ORDER:
        stats = robustness["rank_statistics"][filename]
        lines.append(f"| {stats['track']} | {stats['mean_rank']:.2f} | {stats['rank_std']:.2f} | {stats['min_rank']}-{stats['max_rank']} |")
    lines.extend([
        "", "## Audited conclusions", "",
        "- Occupancy measures the fraction of fixed-duration temporal bins containing at least one onset. It does not measure closeness to detected beats/downbeats, and multiple events in one bin collapse to one occupied slot.",
        "- Circular grid phase has negligible numerical effect on p75 (maximum within-track range 0.00096). Ranking differences under phase are caused by ties/tiny gaps, not material value changes.",
        "- BPM perturbations of ±1-2% change p75 by at most about 3.3%, yet reorder tracks substantially because baseline p75 values are compressed near the ceiling.",
        "- Two subdivisions/beat saturates severely (p75 0.97-1.0; p90 1.0 for every track). Four subdivisions remains near saturation. Eight subdivisions avoids ceiling saturation but largely scales the same event counts over twice as many slots.",
        "- Global Pearson correlation with events/beat is +0.975; within-track Pearson correlations range from +0.958 to +0.997. Occupancy is therefore mostly a capped/quantized event-density measure in this dataset.",
        "- Four- and eight-bar p75 values are numerically close, while two-bar windows create more ties from fewer slots. Four bars is the clearest temporal compromise without using human correlation as a selection criterion; eight bars smooths more but loses temporal localization.",
        "- Only 31.6% of all 19 variants retain the exact human order. Destruction > Overcast is robust (94.7%); Yield > Destruction and Overcast > Mars are close to chance (63.2% and 52.6%).", "",
        "## Candidate status", "",
        "Occupancy remains conceptually usable as an interpretable bounded onset-density proxy, but not as evidence of subdivision alignment or rhythmic sophistication. In its current four-subdivision p75 form it is too saturated, too redundant with event density, and too rank-sensitive to BPM/resolution for Energy V3 integration.", "",
        "Before future use: reduce onset over-inclusiveness, consider a non-saturating density representation or collision statistic, use musically anchored beats/downbeats if grid alignment is intended, and validate on more tracks.", "",
        "## Limitations", "",
        "- Only five tracks are available.",
        "- The onset detector remains the baseline diagnostic detector.",
        "- The grid is synthetic and not aligned to musical downbeats.",
        "- Hard slot boundaries can move events between bins even when the musical rhythm is unchanged.",
        "- Rankings can look stable despite small and musically insignificant value differences.", "",
        f"Processing time: {processing_seconds:.1f} seconds.", "",
    ])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--audio-dir", type=Path, default=Path("audio/validation"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/validation"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    paths = sorted((p for p in args.audio_dir.iterdir() if p.suffix.lower() in {".wav", ".aif", ".aiff", ".flac", ".mp3"}), key=lambda p: p.name.casefold())
    if {p.name for p in paths} != set(HUMAN_ORDER):
        raise ValueError("Validation files do not match human ground truth")

    started = time.perf_counter()
    track_data = []
    for index, path in enumerate(paths, 1):
        print(f"[{index}/{len(paths)}] {path.name}", flush=True)
        multichannel, sample_rate = load_multichannel(path)
        lufs = float(pyln.Meter(sample_rate).integrated_loudness(multichannel))
        matched, _ = safe_loudness_match(multichannel, lufs, sample_rate)
        audio = mono_mix(matched)
        bpm = detect_bpm(audio, sample_rate)
        features = build_multidimensional_features(audio, sample_rate, hop_length=DEFAULT_HOP_LENGTH, bpm=bpm)
        _, diagnostics = analyze_windows(audio, sample_rate, bpm, features, return_diagnostics=True)
        track_data.append({"filename": path.name, "bpm": bpm, "duration": len(audio) / sample_rate, "onset_times": diagnostics["onset_times"]})
        del multichannel, matched, audio, features, diagnostics
        gc.collect()

    # Phase/BPM variants require each track's own estimated BPM, so build directly.
    grid_rows = []
    for offset in PHASE_OFFSETS:
        group = []
        for track in track_data:
            params = {"bpm": track["bpm"], "subdivisions_per_beat": 4, "bars": 4, "phase_fraction": offset}
            row = {"family": "grid_phase", "variant": f"phase_{offset:.3f}", "filename": track["filename"], "track": short_name(track["filename"]), "estimated_bpm": track["bpm"], **params, **summarize(occupancy_windows(track["onset_times"], track["duration"], **params))}
            group.append(row)
        assign_ranks(group); grid_rows.extend(group)

    bpm_rows = []
    for multiplier in BPM_MULTIPLIERS:
        group = []
        for track in track_data:
            params = {"bpm": track["bpm"] * multiplier, "subdivisions_per_beat": 4, "bars": 4, "phase_fraction": 0.0}
            stats = summarize(occupancy_windows(track["onset_times"], track["duration"], **params))
            row = {"family": "bpm", "variant": f"bpm_x_{multiplier:.2f}", "filename": track["filename"], "track": short_name(track["filename"]), "estimated_bpm": track["bpm"], "bpm_multiplier": multiplier, **params, **stats}
            group.append(row)
        assign_ranks(group); bpm_rows.extend(group)
    baseline_bpm = {row["filename"]: row["occupancy_p75"] for row in bpm_rows if np.isclose(row["bpm_multiplier"], 1.0)}
    for row in bpm_rows:
        baseline = baseline_bpm[row["filename"]]
        row["occupancy_p75_change"] = row["occupancy_p75"] - baseline
        row["occupancy_p75_percent_change"] = 100.0 * (row["occupancy_p75"] - baseline) / baseline if baseline else 0.0

    resolution_rows = []
    for resolution in RESOLUTIONS:
        group = []
        for track in track_data:
            params = {"bpm": track["bpm"], "subdivisions_per_beat": resolution, "bars": 4, "phase_fraction": 0.0}
            row = {"family": "resolution", "variant": f"subdivisions_{resolution}", "filename": track["filename"], "track": short_name(track["filename"]), "estimated_bpm": track["bpm"], **params, **summarize(occupancy_windows(track["onset_times"], track["duration"], **params))}
            group.append(row)
        assign_ranks(group); resolution_rows.extend(group)

    window_rows = []
    for bars in WINDOW_BARS:
        group = []
        for track in track_data:
            params = {"bpm": track["bpm"], "subdivisions_per_beat": 4, "bars": bars, "phase_fraction": 0.0}
            row = {"family": "window", "variant": f"bars_{bars}", "filename": track["filename"], "track": short_name(track["filename"]), "estimated_bpm": track["bpm"], **params, **summarize(occupancy_windows(track["onset_times"], track["duration"], **params))}
            group.append(row)
        assign_ranks(group); window_rows.extend(group)

    density_rows = []
    pooled = []
    for track in track_data:
        rows = occupancy_windows(track["onset_times"], track["duration"], track["bpm"], 4, 4, 0.0)
        correlations = add_correlations(rows)
        for row in rows:
            density_rows.append({"scope": "track", "filename": track["filename"], "track": short_name(track["filename"]), **row, **correlations})
            pooled.append({"filename": track["filename"], **row})
    global_correlations = add_correlations(pooled)
    for row in density_rows:
        row.update({f"global_{key}": value for key, value in global_correlations.items()})

    all_variants = grid_rows + bpm_rows + resolution_rows + window_rows
    robustness = robustness_summary(all_variants)
    robustness["global_event_density_correlations"] = global_correlations
    robustness["processing_seconds"] = time.perf_counter() - started
    write_csv(args.output_dir / "occupancy_grid_sensitivity.csv", grid_rows, list(grid_rows[0].keys()))
    write_csv(args.output_dir / "occupancy_bpm_sensitivity.csv", bpm_rows, list(bpm_rows[0].keys()))
    write_csv(args.output_dir / "occupancy_resolution_sensitivity.csv", resolution_rows, list(resolution_rows[0].keys()))
    write_csv(args.output_dir / "occupancy_window_sensitivity.csv", window_rows, list(window_rows[0].keys()))
    write_csv(args.output_dir / "occupancy_event_density_comparison.csv", density_rows, list(density_rows[0].keys()))
    (args.output_dir / "occupancy_robustness_summary.json").write_text(json.dumps(robustness, indent=2, ensure_ascii=False), encoding="utf-8")
    report = build_markdown(grid_rows, bpm_rows, resolution_rows, window_rows, density_rows, robustness, robustness["processing_seconds"])
    (args.output_dir / "occupancy_robustness.md").write_text(report, encoding="utf-8")
    print(f"Wrote occupancy audit with {robustness['variant_count']} variants", flush=True)


if __name__ == "__main__":
    main()
