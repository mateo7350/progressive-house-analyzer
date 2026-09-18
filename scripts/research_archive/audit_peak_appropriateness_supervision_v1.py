"""Read-only inventory of existing personal supervision signals in Rekordbox DB6."""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "peak_appropriateness_supervision_audit_v1"
DB_PATH = Path.home() / "AppData" / "Roaming" / "Pioneer" / "rekordbox" / "master.db"
MANIFEST = ROOT / "output" / "rhythmic_energy_batch_v1" / "playlist_rating_validation_manifest.json"

TERMS = ("warm", "open", "inicio", "start", "build", "main", "peak", "pico", "closing", "close", "end", "after", "deep", "drive", "driving", "energy", "energi", "set", "warmup", "closing")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""): h.update(b)
    return h.hexdigest()


def dump(path: Path, x: object) -> None:
    path.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def csv_out(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader(); w.writerows(rows)


def relevant(name: str) -> list[str]:
    low = (name or "").casefold()
    return [x for x in TERMS if x in low]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    validation = {str(x["content_id"]) for x in json.loads(MANIFEST.read_text(encoding="utf-8"))["entries"]}
    before = sha256(DB_PATH)
    db = Rekordbox6Database(path=DB_PATH, db_dir=DB_PATH.parent)
    db.session.autoflush = False
    try:
        contents = db.session.query(tables.DjmdContent).all()
        content_by_id = {str(x.ID): x for x in contents}
        rating_counts = Counter(int(x.Rating or 0) for x in contents)
        validation_rating = [int(content_by_id[x].Rating or 0) for x in validation if x in content_by_id]
        rating_rows = [{"rating_value": r, "stars": r // 51 if r in (0, 51, 102, 153, 204, 255) else "nonstandard",
                        "track_count": rating_counts.get(r, 0), "validation30_count": validation_rating.count(r)}
                       for r in sorted(set((0, 51, 102, 153, 204, 255)) | set(rating_counts))]

        playlists = db.session.query(tables.DjmdPlaylist).all()
        playlist_rows = []
        ordered_rows = []
        for pl in playlists:
            links = (db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=pl.ID)
                     .order_by(tables.DjmdSongPlaylist.TrackNo, tables.DjmdSongPlaylist.ID).all())
            ids = [str(x.ContentID) for x in links]
            hits = relevant(str(pl.Name or ""))
            row = {"playlist_id": str(pl.ID), "playlist": str(pl.Name or ""), "attribute": int(pl.Attribute or 0),
                   "parent_id": str(pl.ParentID or ""), "track_count": len(ids), "validation30_overlap": len(set(ids) & validation),
                   "relevance_terms": " | ".join(hits), "potentially_relevant": bool(hits),
                   "order_available": bool(links), "first_track_no": int(links[0].TrackNo) if links else "",
                   "last_track_no": int(links[-1].TrackNo) if links else ""}
            if hits: playlist_rows.append(row)
            # Candidate only: a named, non-empty, explicitly ordered playlist. No order semantics assumed.
            set_like = bool(links) and (bool(hits) or any(t in str(pl.Name or "").casefold() for t in ("set", "mix", "live", "record", "session")))
            if set_like:
                ordered_rows.append({**row, "candidate_reason": "ordered playlist membership; name may indicate set/function but is not interpreted",
                                     "date_metadata": str(getattr(pl, "created_at", "") or getattr(pl, "updated_at", "") or "")})

        histories = db.session.query(tables.DjmdHistory).order_by(tables.DjmdHistory.DateCreated, tables.DjmdHistory.ID).all()
        history_details = []
        history_track_total = 0
        history_overlap = 0
        for h in histories:
            links = (db.session.query(tables.DjmdSongHistory).filter_by(HistoryID=h.ID)
                     .order_by(tables.DjmdSongHistory.TrackNo, tables.DjmdSongHistory.ID).all())
            ids = [str(x.ContentID) for x in links]; history_track_total += len(ids); history_overlap += len(set(ids) & validation)
            history_details.append({"history_id": str(h.ID), "name": str(h.Name or ""), "date_created": str(h.DateCreated or ""),
                                    "track_count": len(ids), "ordered_by_track_no": bool(links), "validation30_overlap": len(set(ids) & validation)})
        actual_sessions = [x for x in history_details if x["track_count"] > 0]
        history = {"exists": bool(actual_sessions), "sessions": len(actual_sessions), "history_nodes_total": len(histories), "track_count": history_track_total,
                   "ordered": all(x["ordered_by_track_no"] for x in actual_sessions) if actual_sessions else False,
                   "validation30_overlap_total_nonunique": history_overlap, "sessions_detail": history_details}

        tags = db.session.query(tables.DjmdMyTag).all()
        tag_members = db.session.query(tables.DjmdSongMyTag).all()
        tag_by_id = {str(x.ID): x for x in tags}
        tag_counts = Counter(str(x.MyTagID) for x in tag_members)
        tag_validation = defaultdict(set)
        for x in tag_members:
            if str(x.ContentID) in validation: tag_validation[str(x.MyTagID)].add(str(x.ContentID))
        tag_rows = [{"source": "MyTag", "category_or_value": str(t.Name or ""), "tag_id": str(t.ID),
                     "track_count": tag_counts[str(t.ID)], "validation30_overlap": len(tag_validation[str(t.ID)]),
                     "relevance_terms": " | ".join(relevant(str(t.Name or ""))), "potentially_relevant": bool(relevant(str(t.Name or "")))} for t in tags]

        colors = {str(c.ID): {"color_code": str(c.ColorCode or ""), "comment": str(c.Commnt or "")} for c in db.session.query(tables.DjmdColor).all()}
        color_counts = Counter(str(x.ColorID) for x in contents if x.ColorID not in (None, "", "0", 0))
        for color_id, count in color_counts.items():
            tag_rows.append({"source": "TrackColor", "category_or_value": colors.get(color_id, {}).get("comment", ""), "tag_id": color_id,
                             "track_count": count, "validation30_overlap": sum(str(x.ID) in validation and str(x.ColorID) == color_id for x in contents),
                             "relevance_terms": "", "potentially_relevant": False})
        comments = [x for x in contents if str(x.Commnt or "").strip()]
        comment_values = Counter(str(x.Commnt).strip() for x in comments)
        for value, count in comment_values.most_common():
            hits = relevant(value)
            if hits:
                tag_rows.append({"source": "Comment", "category_or_value": value, "tag_id": "",
                                 "track_count": count, "validation30_overlap": sum(str(x.ID) in validation and str(x.Commnt or "").strip() == value for x in contents),
                                 "relevance_terms": " | ".join(hits), "potentially_relevant": True})
        # Custom hot-cue comments are explicitly preserved as metadata only, not translated into labels.
        cue_comments = Counter(str(x.Comment).strip() for x in db.session.query(tables.DjmdCue).all() if str(x.Comment or "").strip())
        for value, count in cue_comments.items():
            hits = relevant(value)
            if hits:
                tag_rows.append({"source": "CueComment", "category_or_value": value, "tag_id": "", "track_count": count,
                                 "validation30_overlap": 0, "relevance_terms": " | ".join(hits), "potentially_relevant": True})

        csv_out(OUT / "rekordbox_rating_audit.csv", rating_rows, ["rating_value", "stars", "track_count", "validation30_count"])
        csv_out(OUT / "playlist_audit.csv", playlist_rows, ["playlist_id", "playlist", "attribute", "parent_id", "track_count", "validation30_overlap", "relevance_terms", "potentially_relevant", "order_available", "first_track_no", "last_track_no"])
        csv_out(OUT / "ordered_set_candidates.csv", ordered_rows, ["playlist_id", "playlist", "track_count", "validation30_overlap", "relevance_terms", "candidate_reason", "date_metadata", "order_available", "first_track_no", "last_track_no"])
        csv_out(OUT / "tags_comments_audit.csv", tag_rows, ["source", "category_or_value", "tag_id", "track_count", "validation30_overlap", "relevance_terms", "potentially_relevant"])
        dump(OUT / "history_audit.json", history)
        overlap = {"validation30_total": len(validation), "ratings_nonzero_overlap": sum(r != 0 for r in validation_rating),
                   "potentially_relevant_playlists": [{"playlist": r["playlist"], "overlap": r["validation30_overlap"]} for r in playlist_rows],
                   "ordered_set_candidates": [{"playlist": r["playlist"], "overlap": r["validation30_overlap"]} for r in ordered_rows],
                   "potentially_relevant_metadata": [{"source": r["source"], "value": r["category_or_value"], "overlap": r["validation30_overlap"]} for r in tag_rows if r["potentially_relevant"]],
                   "history_overlap_total_nonunique": history_overlap}
        dump(OUT / "corpus_overlap_summary.json", overlap)
        summary = {"schema_version": "peak_appropriateness_supervision_audit_v1", "read_only": True,
                   "db_sha256_before": before, "db_sha256_after": None, "db_mutated": None,
                   "ratings": {"total_tracks": len(contents), "nonzero_tracks": sum(r != 0 for r in (int(x.Rating or 0) for x in contents)), "distribution": dict(sorted(rating_counts.items())), "validation30_nonzero": sum(r != 0 for r in validation_rating)},
                   "playlists": {"total": len(playlists), "potentially_relevant": len(playlist_rows), "ordered_candidates": len(ordered_rows)},
                   "history": {k: history[k] for k in ("exists", "sessions", "history_nodes_total", "track_count", "ordered", "validation30_overlap_total_nonunique")}, "metadata_rows": len(tag_rows), "overlap": overlap}
    finally:
        db.session.close()
    after = sha256(DB_PATH); summary["db_sha256_after"] = after; summary["db_mutated"] = before != after
    dump(OUT / "summary.json", summary)
    if before != after: raise RuntimeError("DB hash changed during supposedly read-only audit")


if __name__ == "__main__": main()
