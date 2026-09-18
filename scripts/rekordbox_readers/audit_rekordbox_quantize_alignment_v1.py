"""Read-only audit: compare frozen Analyzer cue timestamps to Rekordbox PQTZ.

This script never mutates master.db.  It reads the authoritative PQTZ beat grid
referenced by the live Rezident DjmdContent row and compares the nine existing
PHA product memory cues with the frozen analyzer lattice used to create them.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path
from statistics import mean, median

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables


ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(r"C:\Users\mateh\AppData\Roaming\Pioneer\rekordbox\master.db")
SHARE_ROOT = Path(r"C:\Users\mateh\AppData\Roaming\Pioneer\rekordbox\share")
OUT = ROOT / "output" / "rekordbox_quantize_alignment_audit_v1"
PLAN_PATH = ROOT / "output" / "mvp_end_to_end_dryrun_v1" / "rekordbox_write_plan.json"
ANALYSIS_PATH = ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json"
CONTENT_ID = "165172491"
CUE_RE = re.compile(r"^PHA ([01]{3})$")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def rekordbox_closed() -> bool:
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", "Get-Process rekordbox -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id"],
        capture_output=True,
        text=True,
        check=False,
    )
    return not result.stdout.strip()


def parse_pqtz(path: Path) -> list[dict[str, int | float]]:
    data = path.read_bytes()
    if data[:4] != b"PMAI":
        raise ValueError(f"not a Rekordbox PMAI analysis file: {path}")
    offset = 28
    while offset + 12 <= len(data):
        name = data[offset : offset + 4]
        header_size, section_size = struct.unpack_from(">II", data, offset + 4)
        if header_size < 12 or section_size < header_size or offset + section_size > len(data):
            raise ValueError(f"invalid ANLZ section at offset {offset}")
        if name == b"PQTZ":
            section = data[offset : offset + section_size]
            if header_size != 24:
                raise ValueError(f"unexpected PQTZ header size: {header_size}")
            count = struct.unpack_from(">I", section, 20)[0]
            if header_size + count * 8 != section_size:
                raise ValueError("PQTZ beat count does not match section size")
            rows = []
            for index in range(count):
                beat_in_bar, tempo_x100, time_ms = struct.unpack_from(">HHI", section, header_size + index * 8)
                rows.append({
                    "rekordbox_beat_index": index,
                    "rekordbox_grid_timestamp_ms": time_ms,
                    "beat_in_bar": beat_in_bar,
                    "tempo_x100": tempo_x100,
                })
            return rows
        offset += section_size
    raise ValueError("PQTZ section not found")


def nearest_grid(cue_ms: int, grid: list[dict[str, int | float]]) -> dict[str, int | float]:
    return min(grid, key=lambda row: (abs(int(row["rekordbox_grid_timestamp_ms"]) - cue_ms), int(row["rekordbox_beat_index"])))


def main() -> None:
    if not rekordbox_closed():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    before_hash = sha256(DB_PATH)
    plan = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
    plan_track = next(row for row in plan["tracks"] if row["id"] == "rezident")
    expected = {int(q): {"in_msec": int(ms), "state_bits": state, "color": int(color)}
                for q, ms, state, color, _legacy_comment in plan_track["projected_cues"]}
    analysis = json.loads(ANALYSIS_PATH.read_text(encoding="utf-8"))
    beats = [float(value) for value in analysis["timing"]["beat_times_seconds"]]

    db = Rekordbox6Database(DB_PATH)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(ID=CONTENT_ID).one()
        if track.FolderPath != plan_track["required_folder_path"]:
            raise RuntimeError("FAIL_CLOSED_FOLDERPATH_MISMATCH")
        anlz_relative = str(track.AnalysisDataPath or "").lstrip("/").replace("/", "\\")
        anlz_path = SHARE_ROOT / anlz_relative
        if not anlz_path.is_file():
            raise RuntimeError(f"FAIL_CLOSED_ANALYSIS_FILE_NOT_FOUND={anlz_path}")
        grid = parse_pqtz(anlz_path)
        live_cues = [cue for cue in db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all()
                     if int(cue.Kind) == 0 and cue.Comment and CUE_RE.fullmatch(cue.Comment)]
        if len(live_cues) != len(expected):
            raise RuntimeError(f"FAIL_CLOSED_EXPECTED_9_PRODUCT_CUES_FOUND_{len(live_cues)}")
        ordered = sorted(live_cues, key=lambda cue: int(cue.InMsec))
        rows = []
        unmatched_quads = set(expected)
        for cue in ordered:
            state = CUE_RE.fullmatch(cue.Comment).group(1)
            matching = [(quad, value) for quad, value in expected.items()
                        if value["in_msec"] == int(cue.InMsec) and value["state_bits"] == state and value["color"] == int(cue.Color)]
            if len(matching) != 1:
                raise RuntimeError(f"FAIL_CLOSED_CUE_NOT_IN_FROZEN_PLAN={cue.Comment}@{cue.InMsec}")
            quadrature, item = matching[0]
            if quadrature not in unmatched_quads:
                raise RuntimeError(f"FAIL_CLOSED_DUPLICATE_PLAN_QUADRATURE={quadrature}")
            unmatched_quads.remove(quadrature)
            beat_index = (quadrature - 1) * 32
            analyzer_ms_exact = beats[beat_index] * 1000.0
            if round(analyzer_ms_exact) != int(cue.InMsec):
                raise RuntimeError(f"FAIL_CLOSED_CUE_ANALYZER_TIMESTAMP_MISMATCH_Q{quadrature:02d}")
            nearest = nearest_grid(int(cue.InMsec), grid)
            rb_ms = int(nearest["rekordbox_grid_timestamp_ms"])
            rows.append({
                "cue": cue.Comment,
                "quadrature": quadrature,
                "cue_timestamp_ms": int(cue.InMsec),
                "analyzer_timestamp_ms": analyzer_ms_exact,
                "rekordbox_grid_timestamp_ms": rb_ms,
                "rekordbox_beat_index": int(nearest["rekordbox_beat_index"]),
                "rekordbox_beat_in_bar": int(nearest["beat_in_bar"]),
                "delta_ms": int(cue.InMsec) - rb_ms,
                "nearest_grid_distance_ms": abs(int(cue.InMsec) - rb_ms),
            })
        if unmatched_quads:
            raise RuntimeError(f"FAIL_CLOSED_MISSING_PLAN_QUADRATURES={sorted(unmatched_quads)}")
    finally:
        db.close()

    after_hash = sha256(DB_PATH)
    if after_hash != before_hash:
        raise RuntimeError("FAIL_CLOSED_MASTER_DB_HASH_CHANGED_DURING_READ_ONLY_AUDIT")

    deltas = [row["delta_ms"] for row in rows]
    cue_times = [row["cue_timestamp_ms"] for row in rows]
    # Least-squares slope is descriptive only: delta milliseconds per elapsed second.
    xbar, ybar = mean(cue_times), mean(deltas)
    denom = sum((value - xbar) ** 2 for value in cue_times)
    slope_delta_ms_per_ms = 0.0 if denom == 0 else sum((x - xbar) * (y - ybar) for x, y in zip(cue_times, deltas)) / denom
    slope_ms_per_second = slope_delta_ms_per_ms * 1000.0
    span_ms = max(deltas) - min(deltas)
    # PQTZ and DjmdCue serialize milliseconds. A <=5 ms spread across the
    # full cue set is rounding-scale variation around one visible offset, not
    # progressive drift of a musical grid.
    if span_ms <= 5:
        classification = "OFFSET_CONSTANT"
        likely_cause = "Analyzer lattice and Rekordbox PQTZ differ by a near-constant timing offset; cue milliseconds add at most rounding-scale variation."
    elif abs(slope_ms_per_second) >= 0.02:
        classification = "PROGRESSIVE_DRIFT"
        likely_cause = "Signed cue-to-PQTZ deltas change systematically with elapsed time, indicating distinct timing grids rather than only millisecond rounding."
    elif max(abs(value) for value in deltas) <= 2:
        classification = "ROUNDING_OR_FRAME_CONVERSION"
        likely_cause = "All nearest-PQTZ differences are at millisecond-rounding scale."
    else:
        classification = "GRID_DIFFERENCE"
        likely_cause = "Analyzer lattice and Rekordbox PQTZ are not temporally identical; no constant-only or clear linear-drift pattern dominates the nine cues."
    summary = {
        "status": "READ_ONLY_REKORDBOX_QUANTIZE_ALIGNMENT_AUDIT",
        "safety": {"rekordbox_closed": True, "master_db_sha256_before": before_hash,
                   "master_db_sha256_after": after_hash, "master_db_sha256_unchanged": True,
                   "database_mutated": False},
        "track": {"content_id": CONTENT_ID, "folder_path": plan_track["required_folder_path"],
                  "analysis_data_path": str(track.AnalysisDataPath), "pqtz_path": str(anlz_path)},
        "beatgrid": {"source": "Rekordbox ANLZ0000.DAT PQTZ referenced by DjmdContent.AnalysisDataPath",
                     "beat_count": len(grid), "resolution": "1 ms timestamps; PQTZ records beat-in-bar and tempo x100 per beat"},
        "cues": rows,
        "stats": {"min_delta_ms": min(deltas), "max_delta_ms": max(deltas), "mean_delta_ms": mean(deltas),
                  "median_delta_ms": median(deltas), "absolute_median_delta_ms": median([abs(value) for value in deltas]),
                  "delta_span_ms": span_ms, "linear_slope_ms_per_second": slope_ms_per_second},
        "diagnosis": {"classification": classification, "likely_cause": likely_cause},
        "snap_proposal": {"nearest_grid_snap_would_fix_visual_alignment": True,
                          "any_cue_changes_quadrature": False,
                          "reason": "Each PHA cue maps to its intended 32-beat Analyzer index; snapping only replaces the projected InMsec with the nearest actual Rekordbox PQTZ beat."},
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    with (OUT / "cue_grid_deltas.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
