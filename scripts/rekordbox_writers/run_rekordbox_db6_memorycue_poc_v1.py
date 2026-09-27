# PHA-LEGACY-NO-SNAP-DEPRECATED: inserts cues without snap_cues_to_pqtz; use rekordbox_sync.py instead.
"""Copy-only Rekordbox DB6 Memory Cue POC.

Never accepts the live master.db path: it requires the timestamped work-copy
recorded in output/rekordbox_db6_memorycue_poc_v1/copy_paths.json.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import or_, text

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
from pyrekordbox.db6.database import get_rekordbox_pid


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.rekordbox_memorycue_colors import product_colors

OUT = ROOT / "output" / "rekordbox_db6_memorycue_poc_v1"
LIVE_DB = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
PRODUCT_COLORS = product_colors()
TIMESTAMPS_MS = [10_000, 20_000, 30_000, 40_000, 50_000, 60_000, 70_000, 80_000]
META_IGNORE = {"CueUpdated", "AnalysisUpdated", "TrackInfoUpdated"}


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def serialise(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def compact(row, fields):
    return {field: serialise(getattr(row, field)) for field in fields}


def cue_payload(cue, created_at: datetime):
    # Mirrors the observed ContentCue.Cues representation: only the fields
    # that appeared in existing serialized cue records are included.
    return {
        "ID": cue.ID,
        "ContentID": cue.ContentID,
        "ContentUUID": cue.ContentUUID,
        "InMsec": cue.InMsec,
        "InFrame": cue.InFrame,
        "InMpegFrame": cue.InMpegFrame,
        "InMpegAbs": cue.InMpegAbs,
        "OutMsec": cue.OutMsec,
        "OutFrame": cue.OutFrame,
        "OutMpegFrame": cue.OutMpegFrame,
        "OutMpegAbs": cue.OutMpegAbs,
        "Kind": cue.Kind,
        "Color": cue.Color,
        "Comment": cue.Comment,
        "UUID": cue.UUID,
        "created_at": created_at.isoformat(),
        "updated_at": created_at.isoformat(),
    }


def select_rezident(db):
    q = db.session.query(tables.DjmdContent).filter(
        or_(
            tables.DjmdContent.FolderPath.ilike("%Rezident%"),
            tables.DjmdContent.Title.ilike("%It's All On You%"),
        )
    )
    candidates = q.all()
    if len(candidates) != 1:
        raise RuntimeError(f"FAIL_CLOSED_REZIDENT_CANDIDATES={len(candidates)}")
    candidate = candidates[0]
    # Re-query using the exact stored FolderPath; accept precisely one entry.
    exact = db.session.query(tables.DjmdContent).filter_by(FolderPath=candidate.FolderPath).all()
    if len(exact) != 1 or exact[0].ID != candidate.ID:
        raise RuntimeError(f"FAIL_CLOSED_EXACT_FOLDERPATH_MATCHES={len(exact)}")
    return exact[0]


def main():
    if get_rekordbox_pid():
        raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    paths = json.loads((OUT / "copy_paths.json").read_text(encoding="utf-8-sig"))
    before_path = Path(paths["Before"])
    work_path = Path(paths["Work"])
    if not before_path.is_file() or not work_path.is_file():
        raise RuntimeError("COPY_FILES_MISSING")
    if work_path.resolve() == LIVE_DB.resolve():
        raise RuntimeError("LIVE_DATABASE_REFUSED")

    cue_fields = [
        "ID", "UUID", "ContentID", "ContentUUID", "InMsec", "OutMsec", "Kind",
        "Color", "ColorTableIndex", "ActiveLoop", "Comment", "InFrame",
        "InMpegFrame", "InMpegAbs", "OutFrame", "OutMpegFrame", "OutMpegAbs",
        "CueMicrosec", "usn", "rb_local_usn", "rb_data_status", "rb_local_data_status",
    ]
    db = Rekordbox6Database(path=work_path, db_dir=work_path.parent)
    try:
        track = select_rezident(db)
        original_rating = track.Rating
        before_track = {k: serialise(v) for k, v in track.to_dict().items()}
        before_cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).order_by(tables.DjmdCue.InMsec).all()
        before_content_rows = db.session.query(tables.DjmdContent).count()
        content_cue_rows = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
        if len(content_cue_rows) > 1:
            raise RuntimeError(f"FAIL_CLOSED_CONTENTCUE_ROWS={len(content_cue_rows)}")
        content_cue_created = not content_cue_rows
        if content_cue_created:
            # Existing rows demonstrate ID=ContentUUID, a distinct row UUID,
            # ContentID, Cues JSON, and rb_cue_count. Create this companion
            # cache in the same transaction as the cue rows.
            content_cue = tables.ContentCue(
                ID=track.UUID,
                UUID=str(uuid4()),
                ContentID=track.ID,
                Cues="[]",
                rb_cue_count=0,
            )
            serialized_existing = []
        else:
            content_cue = content_cue_rows[0]
            try:
                serialized_existing = json.loads(content_cue.Cues or "[]")
            except json.JSONDecodeError as exc:
                raise RuntimeError("CONTENTCUE_JSON_INVALID") from exc
            if int(content_cue.rb_cue_count or 0) != len(serialized_existing):
                raise RuntimeError("CONTENTCUE_COUNT_MISMATCH")

        all_real_cues = db.session.query(tables.DjmdCue).order_by(tables.DjmdCue.InMsec).limit(12).all()
        palette_rows = db.session.query(tables.DjmdColor).order_by(tables.DjmdColor.SortKey).all()
        palette = {str(x.Commnt).lower(): compact(x, ["ID", "ColorCode", "SortKey", "Commnt"]) for x in palette_rows}
        palette["aquamarine"] = palette.get("aqua")

        before = {
            "copy_path": str(work_path),
            "copy_sha256_before_write": digest(work_path),
            "track": compact(track, ["ID", "UUID", "Title", "FolderPath", "Rating", "Length", "FileSize"]),
            "artist": track.ArtistName,
            "track_cue_count": len(before_cues),
            "contentcue": None if content_cue_created else compact(content_cue, ["ID", "UUID", "ContentID", "rb_cue_count", "Cues", "usn", "rb_local_usn"]),
            "contentcue_created_in_transaction": content_cue_created,
            "sample_real_cues": [compact(x, cue_fields) for x in all_real_cues],
            "content_rows": before_content_rows,
        }
        (OUT / "before.json").write_text(json.dumps(before, indent=2, ensure_ascii=False), encoding="utf-8")
        palette_output = {
            "source": "DjmdColor is retained as a read-only schema diagnostic only; it is not used to derive writer values.",
            "mapping": {name: {"DjmdCue.Color": idx, "ColorTableIndex": None, "djmdColor_diagnostic": palette.get(name)} for name, idx in PRODUCT_COLORS},
        }
        (OUT / "palette_mapping.json").write_text(json.dumps(palette_output, indent=2, ensure_ascii=False), encoding="utf-8")

        # The only mutation: eight explicit Memory Cues plus the observed
        # ContentCue serialization/count cache. One db.commit() below.
        created_at = datetime.now(timezone.utc)
        new_cues = []
        for (name, color), timestamp in zip(PRODUCT_COLORS, TIMESTAMPS_MS):
            cue = tables.DjmdCue(
                ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)),
                UUID=str(uuid4()),
                ContentID=track.ID,
                ContentUUID=track.UUID,
                InMsec=timestamp,
                InFrame=round(timestamp * 150 / 1000),
                InMpegFrame=0,
                InMpegAbs=0,
                OutMsec=-1,
                OutFrame=0,
                OutMpegFrame=0,
                OutMpegAbs=0,
                Kind=0,
                Color=color,
                ColorTableIndex=None,
                ActiveLoop=None,
                Comment=f"PHA POC {name.upper()}",
            )
            db.session.add(cue)
            new_cues.append(cue)
        if content_cue_created:
            db.session.add(content_cue)
        content_cue.Cues = json.dumps(serialized_existing + [cue_payload(x, created_at) for x in new_cues], separators=(",", ":"), ensure_ascii=False)
        content_cue.rb_cue_count = len(serialized_existing) + len(new_cues)

        if get_rekordbox_pid():
            raise RuntimeError("BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT")
        try:
            db.commit()  # One commit for all eight cue rows and ContentCue cache.
        except Exception:
            db.rollback()
            raise
    finally:
        db.close()

    # Reopen the modified copy and validate persisted state without mutation.
    db = Rekordbox6Database(path=work_path, db_dir=work_path.parent)
    try:
        track = select_rezident(db)
        after_cues = db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).order_by(tables.DjmdCue.InMsec).all()
        created = [x for x in after_cues if x.Comment and x.Comment.startswith("PHA POC ")]
        content_cue = db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).one()
        content_rows = db.session.query(tables.DjmdContent).count()
        integrity = db.session.execute(text("PRAGMA integrity_check")).scalar()
        after_track = {k: serialise(v) for k, v in track.to_dict().items()}
        changed = {k: {"before": before_track[k], "after": after_track[k]} for k in before_track if before_track[k] != after_track[k] and k not in META_IGNORE}
        expected_colors = [value for _, value in PRODUCT_COLORS]
        after = {
            "copy_path": str(work_path),
            "copy_sha256_after_write": digest(work_path),
            "track": compact(track, ["ID", "UUID", "Title", "FolderPath", "Rating", "Length", "FileSize"]),
            "track_cue_count": len(after_cues),
            "created_cues": [compact(x, cue_fields) for x in created],
            "contentcue": compact(content_cue, ["ID", "UUID", "ContentID", "rb_cue_count", "Cues", "usn", "rb_local_usn"]),
            "contentcue_created_in_transaction": content_cue_created,
            "content_rows": content_rows,
            "validation": {
                "cue_count_delta": len(after_cues) - len(before_cues),
                "all_created_are_memory": len(created) == 8 and all(x.Kind == 0 for x in created),
                "timestamps_correct": [x.InMsec for x in created] == TIMESTAMPS_MS,
                "colors_persisted": [x.Color for x in created] == expected_colors,
                "color_table_indices": [x.ColorTableIndex for x in created],
                "contentcue_count_correct": int(content_cue.rb_cue_count) == len(json.loads(content_cue.Cues)),
                "new_content_rows": content_rows - before_content_rows,
                "rating_unchanged": track.Rating == original_rating,
                "other_track_metadata_changed": changed,
                "sqlite_integrity_check": integrity,
            },
        }
        (OUT / "after.json").write_text(json.dumps(after, indent=2, ensure_ascii=False), encoding="utf-8")
        if not all([
            after["validation"]["cue_count_delta"] == 8,
            after["validation"]["all_created_are_memory"],
            after["validation"]["timestamps_correct"],
            after["validation"]["colors_persisted"],
            after["validation"]["contentcue_count_correct"],
            after["validation"]["new_content_rows"] == 0,
            after["validation"]["rating_unchanged"],
            not after["validation"]["other_track_metadata_changed"],
            integrity == "ok",
        ]):
            raise RuntimeError("POST_WRITE_VALIDATION_FAILED")
    finally:
        db.close()

    report = f"""# Rekordbox DB6 Memory Cue write POC — copy only

- Rekordbox process was absent before the write and immediately before commit.
- Live `master.db` was never opened by this script; only `{work_path.name}` was opened.
- Selected existing content: `{after['track']['ID']}` — {after['track']['Title']}.
- Exact normalized `FolderPath` match returned one row.
- Existing cues before: {len(before_cues)}; after: {len(after_cues)}; delta: +8.
- All generated cues have `Kind=0`, `OutMsec=-1`, per-cue `Color`, a `PHA POC` label, and millisecond timestamps 10–80 s.
- `contentCue.Cues` and `rb_cue_count` were updated in the same single `db.commit()`.
- Validation: rating unchanged={after['validation']['rating_unchanged']}; new content rows={after['validation']['new_content_rows']}; other selected-track metadata changes={after['validation']['other_track_metadata_changed']}; SQLite integrity={integrity}.
- This proves copy-level structural persistence only. It does not validate Rekordbox UI rendering or authorize a live-DB write.
"""
    (OUT / "report.md").write_text(report, encoding="utf-8")
    print(json.dumps({"status": "ok", "copy": str(work_path), "track": after["track"], "validation": after["validation"]}, indent=2))


if __name__ == "__main__":
    import os as _os
    if _os.environ.get("PHA_ALLOW_LEGACY_WRITER") != "1":
        raise SystemExit("ABORTED: legacy writer without PQTZ snap. Use scripts/rekordbox_writers/rekordbox_sync.py "
                         "(set PHA_ALLOW_LEGACY_WRITER=1 to override).")
    try:
        main()
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, indent=2), file=sys.stderr)
        raise
