"""Read-only export: PSSI (Rekordbox Song Structure) phrase boundaries,
snapped to our real quadrature grid, for New Official Library tracks (Mix
Trainer Games 1/2's EASY/MEDIUM Quadrature Count questions).

Generalizes the closed-research-only 2-track POC export
(scripts/research_archive/export_pssi_boundaries_for_trainer_v1.py), reusing
its Rekordbox-reading helpers (load_analysis_data_path/anlz_dat_path/
anlz_ext_path) and its phrase-label tables (PHRASE_LABELS/MOOD_TO_BANK/
BANK_TO_TABLE) UNCHANGED, imported not copied. The only change: quadrature
starts to snap against come from
export_quadrature_grid_for_new_library_v1.py's own output
(frontend/public/quadrature-grid/<track_id>.json) instead of the CLOSED
output/bass_quality_diagnostic_v1/timelines/ research byproduct - so this
never reopens or depends on the closed low-end-quality research, and works
for any track that already has a real quadrature-grid export, not just the
4 tracks that research happened to cover.

Scope / guardrails (identical to the legacy script):
    - Read-only. Never writes to master.db or any ANLZ file.
    - Does not correct or nudge PSSI data. A boundary is only used if it
      already lands within MAX_SNAP_BEATS of one of our own real quadrature
      starts; otherwise it is discarded, not snapped-and-kept.
    - kind -> phrase label mapping is exactly the legacy script's table
      (Deep Symmetry's documented, explicitly best-guess mapping).

Usage:
    python scripts/product/export_pssi_boundaries_for_new_library_v1.py --track-id <track_id>
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.rekordbox_db6_readonly import normalize_folder_path  # noqa: E402
from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402

QUADRATURE_GRID_DIR = ROOT / "frontend" / "public" / "quadrature-grid"
OUT_DIR = ROOT / "frontend" / "public" / "pssi-boundaries"
MAX_SNAP_BEATS = 2.0


def _load_legacy_pssi_module():
    """Imports export_pssi_boundaries_for_trainer_v1.py as a module
    (unmodified) to reuse its Rekordbox-reading helpers and phrase-label
    tables verbatim, without executing its own main()."""
    spec = importlib.util.spec_from_file_location(
        "export_pssi_boundaries_for_trainer_v1",
        ROOT / "scripts" / "research_archive" / "export_pssi_boundaries_for_trainer_v1.py",
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_quadrature_starts(track_id: str) -> list[float]:
    grid_path = QUADRATURE_GRID_DIR / f"{track_id}.json"
    if not grid_path.is_file():
        raise FileNotFoundError(
            f"No quadrature-grid export for track_id={track_id!r} at {grid_path} - "
            "run export_quadrature_grid_for_new_library_v1.py for this track first."
        )
    payload = json.loads(grid_path.read_text(encoding="utf-8"))
    return [q["start_seconds"] for q in payload["quadratures"]]


def export_track(track_id: str, folder_path: str, legacy) -> dict:
    from pyrekordbox.anlz import AnlzFile

    analysis_data_path = legacy.load_analysis_data_path(folder_path)
    dat = AnlzFile.parse_file(str(legacy.anlz_dat_path(analysis_data_path)))
    ext = AnlzFile.parse_file(str(legacy.anlz_ext_path(analysis_data_path)))

    pqtz = dat.get_tag("PQTZ")
    beat_times = pqtz.get_times()

    pssi = ext.get_tag("PSSI")
    c = pssi.content
    mood = int(c.mood)
    bank = legacy.MOOD_TO_BANK.get(mood, "unknown")
    label_table = legacy.BANK_TO_TABLE.get(bank, {})

    quad_starts = load_quadrature_starts(track_id)
    quad_period = quad_starts[1] - quad_starts[0] if len(quad_starts) > 1 else None
    bpm_beat_seconds = None
    if len(beat_times) > 1:
        bpm_beat_seconds = float((beat_times[-1] - beat_times[0]) / (len(beat_times) - 1))

    boundaries = []
    discarded = []
    for entry in c.entries:
        beat_1indexed = int(entry.beat)
        beat_idx0 = beat_1indexed - 1
        if not (0 <= beat_idx0 < len(beat_times)):
            discarded.append({"index": int(entry.index), "reason": "beat_out_of_range"})
            continue
        t = float(beat_times[beat_idx0])
        if not quad_starts or bpm_beat_seconds is None:
            discarded.append({"index": int(entry.index), "reason": "no_quadrature_grid"})
            continue
        diffs = [abs(t - qs) for qs in quad_starts]
        nearest_i = min(range(len(quad_starts)), key=lambda i: diffs[i])
        nearest_err_beats = diffs[nearest_i] / bpm_beat_seconds
        kind = int(entry.kind)
        if nearest_err_beats <= MAX_SNAP_BEATS:
            boundaries.append(
                {
                    "pssi_index": int(entry.index),
                    "quadrature_index": nearest_i + 1,
                    "snapped_time_seconds": quad_starts[nearest_i],
                    "pssi_time_seconds": t,
                    "snap_error_beats": nearest_err_beats,
                    "kind": kind,
                    "label": label_table.get(kind, "Unknown"),
                }
            )
        else:
            discarded.append(
                {"index": int(entry.index), "reason": "beyond_max_snap_beats", "snap_error_beats": nearest_err_beats, "kind": kind}
            )

    return {
        "track_id": track_id,
        "source": "pssi_snapped_to_quadrature_grid_new_library_v1",
        "mood": mood,
        "mood_bank": bank,
        "max_snap_beats": MAX_SNAP_BEATS,
        "total_pssi_entries": len(c.entries),
        "valid_boundaries": boundaries,
        "discarded": discarded,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track-id", required=True, help="analysis.trackId (Track Registry key), not registryTrackId.")
    parser.add_argument("--registry-path", default=str(DEFAULT_REGISTRY_PATH), type=Path)
    args = parser.parse_args()

    registry = TrackRegistry.load(args.registry_path)
    entry = registry.find_by_analysis_track_id(args.track_id)
    if entry is None:
        raise FileNotFoundError(f"No Track Registry entry with analysis.trackId={args.track_id!r} - register it first.")
    folder_path = normalize_folder_path(entry.path.current_audio_path)

    legacy = _load_legacy_pssi_module()
    payload = export_track(args.track_id, folder_path, legacy)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = OUT_DIR / f"{args.track_id}.json"
    out_path.write_text(json.dumps(payload), encoding="utf-8")
    print(f"{args.track_id}: {len(payload['valid_boundaries'])}/{payload['total_pssi_entries']} valid boundaries -> {out_path}")


if __name__ == "__main__":
    main()
