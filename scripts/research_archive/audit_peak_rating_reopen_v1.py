"""Read-only audit of personal Rekordbox function tags and Ratings.

This intentionally performs no audio I/O, no model work, and no DB mutation.
It only reads DB6 metadata and checks whether each recorded file path is
currently accessible as a file.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median

from pyrekordbox.db6 import tables

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from rekordbox_db6_readonly import RekordboxDb6ReadOnly, default_master_db


OUT = ROOT / "output" / "peak_rating_reopen_audit_v1"
PRIMARY_FUNCTIONS = {"warm": "Warm", "groove": "Groove", "peak": "Peak", "close": "Close"}
# These exact historical narrative labels are retained only as OTHER.  They do
# not expand the four approved categories and are never ordered or relabelled.
KNOWN_OTHER_FUNCTIONS = {"build up", "after peak", "intro", "opening"}
STAR_RAW = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 5: 5, 51: 1, 102: 2, 153: 3, 204: 4, 255: 5}
STAR_ENCODING = {**{x: "manual_integer_0_to_5" for x in range(6)},
                 51: "51_step_encoding", 102: "51_step_encoding", 153: "51_step_encoding",
                 204: "51_step_encoding", 255: "51_step_encoding"}
SYSTEM_TITLE = re.compile(r"^(?:house|techno|hip[ -]?hop|drum[ -]?and[ -]?bass)\s*\d+$", re.I)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def normalized_path(path: str) -> str:
    return str(Path(path).resolve(strict=False)).replace("\\", "/").casefold() if path else ""


def exact_function(value: str) -> tuple[str | None, bool]:
    """Return a primary label, or whether an exact known OTHER label exists."""
    folded = value.strip().casefold()
    return PRIMARY_FUNCTIONS.get(folded), folded in KNOWN_OTHER_FUNCTIONS


def demo_reason(row: dict) -> str:
    artist = row["artist"].strip().casefold()
    title = row["title"].strip()
    path = row["file_path"].replace("\\", "/").casefold()
    filename = Path(path).name
    internal_path = ("pioneer" in path and "rekordbox" in path) or "rekordbox/sample" in path
    sample_path = any(part in path for part in ("/sample/", "/samples/", "/demo/", "/demos/"))
    demo_title = bool(SYSTEM_TITLE.match(title))
    if artist == "rekordbox" and (demo_title or internal_path or sample_path):
        return "known_rekordbox_demo"
    if internal_path and (sample_path or demo_title or "sample" in filename or "demo" in filename):
        return "known_rekordbox_internal_demo"
    return ""


def title_core(title: str) -> str:
    """A reporting-only version family key; it never merges tracks."""
    base = re.sub(r"\s*[\[(].*?[\])]\s*", " ", title.casefold())
    base = re.sub(r"\b(?:extended|original|radio|club|dub|remix|edit|mix)\b", " ", base)
    return re.sub(r"\s+", " ", base).strip()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    db_path = default_master_db()
    before = sha256(db_path)
    all_rows: list[dict] = []
    with RekordboxDb6ReadOnly(db_path) as reader:
        assert reader.db is not None
        db = reader.db
        tag_names = {str(tag.ID): str(tag.Name or "").strip()
                     for tag in db.session.query(tables.DjmdMyTag).all()}
        membership: dict[str, list[str]] = defaultdict(list)
        for link in db.session.query(tables.DjmdSongMyTag).all():
            name = tag_names.get(str(link.MyTagID), "")
            if name:
                membership[str(link.ContentID)].append(name)

        for track in db.session.query(tables.DjmdContent).all():
            content_id = str(track.ID)
            file_path = str(track.FolderPath or "").strip()
            mytags = sorted(set(membership[content_id]), key=str.casefold)
            comment = str(track.Commnt or "").strip()
            sources: dict[str, list[str]] = defaultdict(list)
            has_other = False
            for value, source in [(x, "MyTag") for x in mytags] + ([(comment, "Comment")] if comment else []):
                label, other = exact_function(value)
                if label:
                    sources[label].append(f"{source}:{value}")
                has_other = has_other or other
            primary = sorted(sources)
            if len(primary) == 1:
                function_tag, function_status = primary[0], "VALID_SINGLE_FUNCTION"
            elif len(primary) > 1:
                function_tag, function_status = "OTHER", "MULTIPLE_CONFLICTING_FUNCTION_TAGS"
            elif has_other:
                function_tag, function_status = "OTHER", "KNOWN_OTHER_FUNCTION_TAG"
            else:
                function_tag, function_status = "NONE", "NO_VALID_FUNCTION_TAG"
            raw = int(track.Rating or 0)
            mapped = STAR_RAW.get(raw)
            row = {
                "ContentID": content_id,
                "artist": str(track.ArtistName or "").strip(),
                "title": str(track.Title or "").strip(),
                "file_path": file_path,
                "audio_path_exists": bool(file_path) and Path(file_path).is_file(),
                "rating_raw": raw,
                "rating_stars": "" if mapped is None else mapped,
                "rating_encoding": STAR_ENCODING.get(raw, "UNKNOWN_RAW_ENCODING"),
                "MyTag_values": " | ".join(mytags),
                "Comment": comment,
                "function_tag": function_tag,
                "function_tag_status": function_status,
                "function_tag_sources": " | ".join(
                    f"{label}=[{', '.join(values)}]" for label, values in sorted(sources.items())
                ),
                "known_other_function_source": has_other,
            }
            row["excluded_demo_reason"] = demo_reason(row)
            all_rows.append(row)

    real_rows = [row for row in all_rows if not row["excluded_demo_reason"]]
    fields = ["ContentID", "artist", "title", "file_path", "audio_path_exists", "rating_raw", "rating_stars",
              "rating_encoding", "MyTag_values", "Comment", "function_tag", "function_tag_status",
              "function_tag_sources", "known_other_function_source", "excluded_demo_reason"]
    write_csv(OUT / "01_library_labels.csv", real_rows, fields)

    valid = [row for row in real_rows if row["function_tag_status"] == "VALID_SINGLE_FUNCTION"]
    ratings = [row for row in real_rows if row["rating_stars"] != "" and int(row["rating_stars"]) in range(1, 6)]
    both = [row for row in valid if row["rating_stars"] != "" and int(row["rating_stars"]) in range(1, 6)]
    matrix: list[dict] = []
    cells: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for row in both:
        cells[(row["function_tag"], int(row["rating_stars"]))].append(row)
    for function in ("Warm", "Groove", "Peak", "Close"):
        item = {"function_tag": function}
        for star in range(1, 6):
            item[f"star_{star}"] = len(cells[(function, star)])
        item["total"] = sum(item[f"star_{star}"] for star in range(1, 6))
        matrix.append(item)
    matrix.append({"function_tag": "TOTAL", **{f"star_{star}": sum(x[f"star_{star}"] for x in matrix) for star in range(1, 6)}, "total": len(both)})
    write_csv(OUT / "02_function_rating_matrix.csv", matrix,
              ["function_tag", "star_1", "star_2", "star_3", "star_4", "star_5", "total"])

    rating_counts = Counter(int(row["rating_stars"]) for row in ratings)
    function_counts = Counter(row["function_tag"] for row in valid)
    coverage = {
        "read_only": True,
        "total_db_rows": len(all_rows),
        "excluded_known_rekordbox_demo_rows": len(all_rows) - len(real_rows),
        "total_real_tracks": len(real_rows),
        "tracks_with_valid_function_tag": len(valid),
        "tracks_without_valid_function_tag": len(real_rows) - len(valid),
        "tracks_with_rating_star_1_to_5": len(ratings),
        "tracks_with_both_valid_function_and_rating": len(both),
        "tracks_with_rating_without_valid_function": len([x for x in ratings if x not in valid]),
        "tracks_with_function_without_rating": len([x for x in valid if x not in ratings]),
        "multiple_function_tag_conflicts": sum(x["function_tag_status"] == "MULTIPLE_CONFLICTING_FUNCTION_TAGS" for x in real_rows),
        "audio_path_accessible": sum(bool(x["audio_path_exists"]) for x in real_rows),
        "audio_path_missing_or_inaccessible": sum(not bool(x["audio_path_exists"]) for x in real_rows),
        "rating_raw_counts": dict(sorted(Counter(x["rating_raw"] for x in real_rows).items())),
        "rating_star_counts": {str(star): rating_counts[star] for star in range(1, 6)},
        "function_counts": {name: function_counts[name] for name in ("Warm", "Groove", "Peak", "Close")},
    }
    write_json(OUT / "03_label_coverage.json", coverage)

    function_distribution: dict[str, dict] = {}
    for function in ("Warm", "Groove", "Peak", "Close"):
        values = [int(row["rating_stars"]) for row in both if row["function_tag"] == function]
        counts = {str(star): values.count(star) for star in range(1, 6)}
        function_distribution[function] = {
            "count": len(values), "rating_distribution": counts,
            "rating_mean": mean(values) if values else None,
            "rating_median": median(values) if values else None,
            "distinct_rating_levels": sorted(set(values)),
            "dominant_rating_share": max(counts.values()) / len(values) if values else None,
        }
    sparse_cells = [{"function_tag": fun, "rating_stars": star, "count": len(cells[(fun, star)])}
                    for fun in ("Warm", "Groove", "Peak", "Close") for star in range(1, 6)
                    if len(cells[(fun, star)]) < 3]
    distribution = {
        "function_rating_matrix": matrix,
        "function_distribution": function_distribution,
        "rating_percentages": {str(star): rating_counts[star] / len(ratings) if ratings else None for star in range(1, 6)},
        "function_percentages": {fun: function_counts[fun] / len(valid) if valid else None for fun in ("Warm", "Groove", "Peak", "Close")},
        "empty_cells": [cell for cell in sparse_cells if cell["count"] == 0],
        "cells_under_3_tracks": sparse_cells,
        "categories_with_single_dominant_rating_over_80pct": [
            fun for fun, item in function_distribution.items()
            if item["dominant_rating_share"] is not None and item["dominant_rating_share"] > 0.8
        ],
    }
    write_json(OUT / "04_label_distribution.json", distribution)

    # Structural review only: no audio or semantic judgement is used.
    review: list[dict] = []
    for row in real_rows:
        reasons: list[str] = []
        if row["function_tag_status"] == "MULTIPLE_CONFLICTING_FUNCTION_TAGS":
            reasons.append("multiple_conflicting_function_tags")
        if row["function_tag_status"] == "VALID_SINGLE_FUNCTION" and row["rating_stars"] == "0":
            reasons.append("valid_function_tag_with_rating_0")
        if row["rating_encoding"] == "51_step_encoding":
            reasons.append("nonstandard_51_step_rating_encoding")
        if row["rating_encoding"] == "UNKNOWN_RAW_ENCODING":
            reasons.append("unknown_rating_encoding")
        if row["function_tag_status"] == "VALID_SINGLE_FUNCTION" and row["rating_stars"] != "":
            count = len(cells[(row["function_tag"], int(row["rating_stars"]))])
            if count < 3:
                reasons.append("function_rating_combination_under_3_tracks")
        if not row["audio_path_exists"]:
            reasons.append("audio_path_missing_or_inaccessible")
        if reasons:
            review.append({**row, "potential_label_review": True, "review_reason": " | ".join(reasons)})

    path_groups: dict[str, list[dict]] = defaultdict(list)
    title_groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    family_groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in real_rows:
        if row["file_path"]:
            path_groups[normalized_path(row["file_path"])] .append(row)
        key = (row["artist"].casefold(), row["title"].casefold())
        if any(key):
            title_groups[key].append(row)
        family = (row["artist"].casefold(), title_core(row["title"]))
        if family[0] and family[1]:
            family_groups[family].append(row)

    duplicate_rows: list[dict] = []
    duplicate_label_ids: set[str] = set()
    def emit(groups: dict, group_type: str) -> None:
        for key, entries in groups.items():
            if len(entries) < 2:
                continue
            label_set = {f"{x['function_tag']}|{x['rating_stars']}" for x in entries}
            for entry in entries:
                duplicate_rows.append({"group_type": group_type, "group_key": " | ".join(key) if isinstance(key, tuple) else key,
                                       "group_size": len(entries), "ContentID": entry["ContentID"], "artist": entry["artist"],
                                       "title": entry["title"], "file_path": entry["file_path"], "function_tag": entry["function_tag"],
                                       "rating_stars": entry["rating_stars"], "labels_differ_within_group": len(label_set) > 1})
            if group_type == "same_file_path" and len(label_set) > 1:
                duplicate_label_ids.update(x["ContentID"] for x in entries)
    emit(path_groups, "same_file_path")
    emit(title_groups, "same_artist_and_title")
    emit(family_groups, "possible_version_family")
    write_csv(OUT / "06_duplicates_report.csv", duplicate_rows,
              ["group_type", "group_key", "group_size", "ContentID", "artist", "title", "file_path", "function_tag", "rating_stars", "labels_differ_within_group"])
    for row in review:
        if row["ContentID"] in duplicate_label_ids:
            row["review_reason"] += " | exact_duplicate_path_with_different_labels"
    write_csv(OUT / "05_potential_label_review.csv", review,
              fields + ["potential_label_review", "review_reason"])

    after = sha256(db_path)
    summary = {
        "schema_version": "peak_rating_reopen_audit_v1",
        "read_only": True,
        "database_path": str(db_path),
        "db_sha256_before": before,
        "db_sha256_after": after,
        "db_mutated": before != after,
        "coverage": coverage,
        "distribution_summary": {
            "sparse_cells_count": len(sparse_cells),
            "empty_cells_count": len(distribution["empty_cells"]),
            "categories_dominant_over_80pct": distribution["categories_with_single_dominant_rating_over_80pct"],
        },
        "potential_label_review_count": len(review),
        "duplicate_report_rows": len(duplicate_rows),
        "method_notes": [
            "Only exact full-value matches of the approved labels Warm, Groove, Peak, and Close were valid function tags.",
            "OTHER records exact known narrative values outside the four approved categories; it is not included as a valid function label.",
            "audio_path_exists uses filesystem metadata only; audio files were not opened or analyzed.",
            "Ratings are mapped from both observed manual 0-5 integers and the historical 51-step PHA encoding; raw values remain preserved.",
            "No ordinal relation between function categories was assumed.",
        ],
    }
    write_json(OUT / "07_audit_summary.json", summary)
    if before != after:
        raise RuntimeError("master.db SHA-256 changed during read-only audit")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
