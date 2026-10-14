"""Deletes ONE track from Rekordbox + moves its audio file to an "Eliminados" folder + cleans up PHA's own
sidecar stores (review_decisions, vocal_answers, track_registry, best-effort waveform-cache).

READ-ONLY BY DEFAULT. Computing a preview (``preview_delete``) never touches master.db beyond a query and never
touches the audio file. The real deletion (``delete_track`` / ``--confirm``) requires Rekordbox closed, and runs
in the SAME verified-backup / all-or-nothing / fresh-process-confirmation shape as rekordbox_sync.run_write:
sha256 before, verified copy2 backup, cascade-delete + DjmdContent delete inside one transaction, an in-transaction
pre-commit check that ONLY this track disappeared and every other ContentID's DjmdCue/ContentCue rows are
byte-identical, PRAGMA integrity_check + wal_checkpoint(TRUNCATE) in a fresh session after commit, and a
fresh-process (subprocess) confirmation that the track is really gone from disk. Any failure before commit ->
rollback, nothing written, the audio file is never touched.

Cascade (every pyrekordbox db6.tables model with a ContentID column, found by introspecting the tables module -
so a future pyrekordbox schema addition is picked up automatically instead of silently left behind): DjmdCue,
ContentCue, DjmdSongPlaylist, DjmdSongHistory, DjmdSongHotCueBanklist, DjmdSongMyTag, DjmdSongRelatedTracks,
DjmdSongSampler, DjmdSongTagList, ContentActiveCensor, ContentFile, DjmdActiveCensor, then DjmdContent itself.

The audio file is only ever MOVED (shutil.move, never copied-and-left, never unlinked) into an "Eliminados"
subfolder next to it, and only after the master.db half is fully confirmed - never before, never on any DB
failure. Never runs rekordbox_sync's --write (no memory cues are ever written here).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import rekordbox_sync as sync  # noqa: E402
import review_decisions as rd  # noqa: E402
import vocal_questions as vq  # noqa: E402
import playlists_readonly as pl  # noqa: E402
from src.track_registry import storage as reg_storage  # noqa: E402
from src.track_registry.schema import DEFAULT_REGISTRY_PATH, SCHEMA_VERSION  # noqa: E402

DB = sync.DB
DELETE_LOG = ROOT / "data" / "deleted_tracks_log.json"
OUT_DIR = ROOT / "output" / "delete_track_v1"
# Test-only seam: a real (never-encrypted) test sqlite database can only be opened reliably through pyrekordbox's
# plain-sqlite3 driver (unlock=False) - the default unlock=True path uses the SQLCipher driver, which a file that
# was never actually Rekordbox-encrypted cannot be read/written through consistently. Unset in every real run
# (production always opens the real, genuinely encrypted master.db with the default, real unlock=True).
_TEST_UNLOCK_FALSE = os.environ.get("PHA_DELETE_TRACK_TEST_UNLOCK_FALSE") == "1"


def _open_rekordbox_db(Rekordbox6Database, db_path: Path):
    kwargs = {"path": db_path, "db_dir": db_path.parent}
    if _TEST_UNLOCK_FALSE:
        kwargs["unlock"] = False
    return Rekordbox6Database(**kwargs)


# Must match frontend/devserver/waveformPeaks.ts (PEAKS_PER_SECOND) and waveformCache.ts (WAVEFORM_SAMPLE_RATE) -
# only used for the best-effort waveform-cache cleanup below.
WAVEFORM_PEAKS_PER_SECOND = 20
WAVEFORM_SAMPLE_RATE = 8000
WAVEFORM_CACHE_DIR = ROOT / "frontend" / ".local" / "waveform-cache"


class DeleteBlocked(RuntimeError):
    """A precondition failed (Rekordbox open, track not found, missing --confirm, unconfirmed persistence)."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- master.db introspection helpers
def _cascade_models(tables) -> list[tuple[str, type]]:
    """[(name, mapped class)] for every pyrekordbox table (other than DjmdContent itself) with a ContentID
    column - these must be deleted before DjmdContent to satisfy Rekordbox's own foreign keys."""
    out = []
    for name in dir(tables):
        if name.startswith("_") or name == "DjmdContent":
            continue
        cls = getattr(tables, name)
        table = getattr(cls, "__table__", None)
        if table is not None and "ContentID" in table.columns.keys():
            out.append((name, cls))
    return sorted(out)


def _or_current(value: Path | str | None, current: Path) -> Path:
    """``value`` if given, else ``current`` - callers pass the module-level constant (DB, OUT_DIR, DELETE_LOG,
    DEFAULT_REGISTRY_PATH) read at CALL time instead of binding it as a default argument at import time, so tests
    that point those constants at temp paths redirect every read and write in this module."""
    return Path(value) if value is not None else current


def _find_registry_entry(content_id: str, registry_path: Path | None = None):
    """(registry_track_id, all entries) for the entry whose rekordbox.content_id matches, or (None, entries)."""
    registry_path = _or_current(registry_path, DEFAULT_REGISTRY_PATH)
    if not registry_path.exists():
        return None, {}
    raw = reg_storage.validate_raw(reg_storage.read_raw(registry_path))
    entries = reg_storage.parse_entries(raw)
    for rid, entry in entries.items():
        if entry.rekordbox and entry.rekordbox.content_id == content_id:
            return rid, entries
    return None, entries


# ---------------------------------------------------------------- preview (read-only)
def preview_delete(content_id: str, db_path: Path | None = None, decisions_dir: Path | None = None,
                    answers_dir: Path | None = None, registry_path: Path | None = None) -> dict:
    """Everything deleting this track would remove - never mutates master.db, the app's data, or the audio file.
    The *_dir/*_path params exist only so tests can point this at temp directories instead of the real app data."""
    db_path = _or_current(db_path, DB)
    decisions_dir = rd.decisions_dir(decisions_dir)
    answers_dir = vq.answers_dir(answers_dir)
    registry_path = _or_current(registry_path, DEFAULT_REGISTRY_PATH)
    content_id = str(content_id)
    Rekordbox6Database, tables, get_rekordbox_pid = sync._db_modules()
    db = _open_rekordbox_db(Rekordbox6Database, db_path)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(ID=content_id).one_or_none()
        if track is None:
            return {"ok": False, "error": "UNKNOWN_TRACK", "message": "No encuentro ese track en Rekordbox."}
        cascade_counts = {name: db.session.query(cls).filter_by(ContentID=content_id).count() for name, cls in _cascade_models(tables)}
        playlists = [p["name"] for p in pl.read_rekordbox_playlists(db.session, tables) if content_id in p["content_ids"]]
        title, path = track.Title, track.FolderPath
        rekordbox_open = bool(get_rekordbox_pid())
    finally:
        sync._release_db(db)
    registry_id, _entries = _find_registry_entry(content_id, registry_path)
    return {
        "ok": True, "contentId": content_id, "title": title, "path": path, "playlists": playlists,
        "cueCount": cascade_counts.get("DjmdCue", 0), "cascadeCounts": cascade_counts,
        "hasDecision": (decisions_dir / f"{content_id}.json").is_file(),
        "hasVocalAnswers": (answers_dir / f"{content_id}.json").is_file(),
        "inTrackRegistry": registry_id is not None, "rekordboxOpen": rekordbox_open,
    }


# ---------------------------------------------------------------- master.db deletion (real, gated by --confirm)
def _verify_deleted_child(payload_path: str) -> dict:
    """Runs in a NEW process with a NEW connection: does the track REALLY not read back from master.db?"""
    payload = json.loads(Path(payload_path).read_text(encoding="utf-8"))
    Rekordbox6Database, tables, _pid = sync._db_modules()
    path = Path(payload["db_path"])
    db = _open_rekordbox_db(Rekordbox6Database, path)
    try:
        still_there = db.session.query(tables.DjmdContent).filter_by(ID=payload["content_id"]).count()
    finally:
        sync._release_db(db)
    return {"ok": still_there == 0, "still_there": still_there}


def _confirm_deleted_persisted(db_path: Path, content_id: str, sha_before: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        payload_path = Path(tmp) / "verify_delete_payload.json"
        payload_path.write_text(json.dumps({"db_path": str(db_path), "content_id": content_id}), encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--verify-deleted", str(payload_path)],
                capture_output=True, text=True, encoding="utf-8", timeout=300, cwd=str(ROOT),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"ok": False, "error": f"verifier could not run: {exc}", "db_sha256_after": sync.sha256(db_path)}
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("{")]
    wal = Path(str(db_path) + "-wal")
    wal_bytes = wal.stat().st_size if wal.exists() else 0
    sha_after = sync.sha256(db_path)
    try:
        child = json.loads(lines[-1])
    except (IndexError, ValueError):
        return {"ok": False, "error": f"verifier gave no result (rc={proc.returncode}): {proc.stderr[-200:]}", "db_sha256_after": sha_after}
    return {"ok": bool(child.get("ok")) and wal_bytes == 0 and sha_after != sha_before,
            "still_there": child.get("still_there"), "wal_bytes": wal_bytes, "db_sha256_after": sha_after}


def run_delete_db(content_id: str, db_path: Path | None = None, out_dir: Path | None = None) -> dict:
    """The master.db half only. Rollback + nothing written on any failure before commit. Raises DeleteBlocked /
    RuntimeError; never touches the audio file or PHA's own data - see delete_track() for the full sequence."""
    db_path = _or_current(db_path, DB)
    out_dir = _or_current(out_dir, OUT_DIR)
    Rekordbox6Database, tables, get_rekordbox_pid = sync._db_modules()
    if get_rekordbox_pid():
        raise DeleteBlocked("Cerrá Rekordbox para borrar (también su Agent, si sigue abierto en segundo plano).", "REKORDBOX_OPEN")
    content_id = str(content_id)
    sha_before = sync.sha256(db_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    backup = db_path.with_name(f"master.db.pha_delete_{content_id}_{datetime.now():%Y%m%d_%H%M%S}.bak")
    deleted_counts: dict[str, int] = {}
    db = _open_rekordbox_db(Rekordbox6Database, db_path)
    try:
        track = db.session.query(tables.DjmdContent).filter_by(ID=content_id).one_or_none()
        if track is None:
            raise DeleteBlocked("Ese track ya no está en Rekordbox.", "UNKNOWN_TRACK")
        title, audio_path = track.Title, track.FolderPath
        before = sync.snapshot_cue_hashes(db.session, tables)
        # Every read-only guard passed: only now make the verified backup, then mutate.
        shutil.copy2(db_path, backup)
        if sync.sha256(backup) != sha_before:
            raise RuntimeError("BACKUP_HASH_MISMATCH")
        for name, cls in _cascade_models(tables):
            deleted_counts[name] = db.session.query(cls).filter_by(ContentID=content_id).delete(synchronize_session=False)
        db.session.delete(track)
        db.session.flush()
        # in-transaction, pre-commit verification
        if db.session.query(tables.DjmdContent).filter_by(ID=content_id).count():
            raise RuntimeError("ABORT_TRACK_STILL_PRESENT_PRE_COMMIT")
        after = sync.snapshot_cue_hashes(db.session, tables)
        changed = [cid for tbl in ("cue", "contentcue") for cid in set(before[tbl]) | set(after[tbl])
                   if cid != content_id and before[tbl].get(cid) != after[tbl].get(cid)]
        if changed:
            raise RuntimeError(f"ABORT_OTHER_CONTENT_CHANGED: {changed[:5]}")
        if after["contents"] != before["contents"] - 1:
            raise RuntimeError(f"ABORT_UNEXPECTED_CONTENT_COUNT_DELTA: before={before['contents']} after={after['contents']}")
        if get_rekordbox_pid():
            raise RuntimeError("BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT")
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        sync._release_db(db)

    db = _open_rekordbox_db(Rekordbox6Database, db_path)
    try:
        gone = db.session.query(tables.DjmdContent).filter_by(ID=content_id).count() == 0
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        row = db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)")).fetchone()
        checkpoint = [int(v) for v in row] if row is not None else None
        after2 = sync.snapshot_cue_hashes(db.session, tables)
    finally:
        sync._release_db(db)
    persisted = _confirm_deleted_persisted(db_path, content_id, sha_before)
    others_ok = all(before[t].get(c) == after2[t].get(c) for t in ("cue", "contentcue") for c in set(before[t]) if c != content_id)
    passed = gone and integrity == "ok" and others_ok and after2["contents"] == before["contents"] - 1 and checkpoint is not None and int(checkpoint[0]) == 0
    payload = {
        "ok": bool(passed and persisted["ok"]), "contentId": content_id, "title": title, "path": audio_path,
        "backup": str(backup), "backupSha256": sync.sha256(backup), "dbSha256Before": sha_before,
        "dbSha256After": persisted.get("db_sha256_after"), "deletedCounts": deleted_counts, "integrity": integrity,
        "othersUnchanged": others_ok, "checkpoint": checkpoint, "persisted": persisted,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"delete_{content_id}_{datetime.now():%Y%m%d_%H%M%S}.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    if not payload["ok"]:
        raise DeleteBlocked(f"El borrado se hizo pero no se pudo confirmar del todo (ver backup {backup}).", "PERSISTENCE_UNCONFIRMED")
    return payload


# ---------------------------------------------------------------- audio file (only after a confirmed DB delete)
def _unique_destination(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem, suffix, n = dest.stem, dest.suffix, 1
    while True:
        candidate = dest.with_name(f"{stem} ({n}){suffix}")
        if not candidate.exists():
            return candidate
        n += 1


def move_to_eliminados(audio_path: str) -> dict:
    """Moves (never copies-and-leaves-behind, never unlinked directly) the audio file into an "Eliminados"
    folder next to it, creating it if needed. A missing source file is reported, not raised - the DB half is
    already committed by the time this runs, so there's nothing left to roll back."""
    src = Path(audio_path)
    if not src.is_file():
        return {"movedFrom": str(src), "movedTo": None, "error": "AUDIO_FILE_NOT_FOUND"}
    eliminados = src.parent / "Eliminados"
    eliminados.mkdir(exist_ok=True)
    dest = _unique_destination(eliminados / src.name)
    shutil.move(str(src), str(dest))
    return {"movedFrom": str(src), "movedTo": str(dest), "error": None}


# ---------------------------------------------------------------- PHA-side sidecar cleanup
def _waveform_cache_hit(audio_path: str, mtime_ms: int) -> Path | None:
    """Best-effort only: frontend/devserver/waveformCache.ts keys a cache file by
    sha1(path|mtimeMs|peaksPerSecond|sampleRate), computed from whatever path string review_api.py's `preview`
    command returned (not necessarily byte-identical to Rekordbox's own FolderPath). If the hash doesn't match
    anything on disk this returns None - harmless: an orphaned cache file for a path nothing will ask for again
    is dead weight, not a correctness bug, so this is not treated as a hard requirement."""
    if not WAVEFORM_CACHE_DIR.is_dir():
        return None
    digest = hashlib.sha1(f"{audio_path}|{mtime_ms}|{WAVEFORM_PEAKS_PER_SECOND}|{WAVEFORM_SAMPLE_RATE}".encode()).hexdigest()
    hit = WAVEFORM_CACHE_DIR / f"{digest}.json"
    return hit if hit.is_file() else None


def cleanup_sidecars(content_id: str, track_id: str | None, audio_path: str | None, *, decisions_dir: Path | None = None,
                      answers_dir: Path | None = None, registry_path: Path | None = None, re_export_labels: bool = True) -> dict:
    """Removes data/review_decisions, data/vocal_answers + data/melody_answers + data/rhythm_answers (2026-10-14:
    melody/rhythm were a real gap here - this cleaned up vocal's own answers but silently left melody/rhythm
    doubts behind for a deleted track) and the track_registry entry for this track, plus (best-effort) its
    waveform-cache file. Re-exports vocal labels afterward so the CSV stays in sync (tests pass re_export_labels=
    False to skip that - it globs the REAL library roots regardless of answers_dir)."""
    decisions_dir = rd.decisions_dir(decisions_dir)
    vocal_dir = vq.answers_dir(answers_dir)
    # melody/rhythm have their own directories (vocal_questions.py's MELODY_ANSWERS_DIR/RHYTHM_ANSWERS_DIR) - no
    # override param for those here (nothing else in this module needs one); tests redirect them the same way
    # they already redirect ANSWERS_DIR, by monkeypatching the vq module constants directly.
    kind_dirs = {"vocal": vocal_dir, "melody": vq.answers_dir(None, kind="melody"), "rhythm": vq.answers_dir(None, kind="rhythm")}
    registry_path = _or_current(registry_path, DEFAULT_REGISTRY_PATH)
    removed = {"reviewDecisions": [], "vocalAnswers": [], "melodyAnswers": [], "rhythmAnswers": [], "trackRegistry": None, "waveformCache": None}
    mtime_ms = None
    if audio_path and Path(audio_path).is_file():
        mtime_ms = int(Path(audio_path).stat().st_mtime * 1000)
    removed_keys = {"vocal": "vocalAnswers", "melody": "melodyAnswers", "rhythm": "rhythmAnswers"}
    for key in filter(None, [content_id, f"pha_{track_id}" if track_id else None]):
        f = decisions_dir / f"{key}.json"
        if f.is_file():
            f.unlink()
            removed["reviewDecisions"].append(key)
        for kind, kind_dir in kind_dirs.items():
            f = kind_dir / f"{key}.json"
            if f.is_file():
                f.unlink()
                removed[removed_keys[kind]].append(key)
    with reg_storage.registry_lock(registry_path):  # re-read inside the registry write lock, never a stale copy
        registry_id, entries = _find_registry_entry(content_id, registry_path)
        if registry_id is not None:
            del entries[registry_id]
            reg_storage.write_raw(registry_path, SCHEMA_VERSION, entries)
            removed["trackRegistry"] = registry_id
    if audio_path and mtime_ms is not None:
        hit = _waveform_cache_hit(audio_path, mtime_ms)
        if hit is not None:
            hit.unlink()
            removed["waveformCache"] = hit.name
    if re_export_labels:
        try:
            vq.export_labels(vq.old_contexts() + vq.new_contexts(), directory=vocal_dir)
        except Exception:
            pass  # best-effort re-export; the sidecar files themselves are already removed regardless
    return removed


def _append_log(entry: dict, log_path: Path | None = None) -> None:
    log_path = _or_current(log_path, DELETE_LOG)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = json.loads(log_path.read_text(encoding="utf-8")) if log_path.is_file() else []
    log.append(entry)
    log_path.write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- the whole feature, in order
def delete_track(content_id: str, confirm: bool = False, track_id: str | None = None, db_path: Path | None = None, *,
                  decisions_dir: Path | None = None, answers_dir: Path | None = None, registry_path: Path | None = None,
                  log_path: Path | None = None, out_dir: Path | None = None, re_export_labels: bool = True) -> dict:
    """(1) master.db delete, verified. Only if that succeeds: (2) move the audio file; (3) clean up PHA's own
    sidecar stores. Never runs anything without confirm=True. The extra dir/path params exist only for tests;
    each None means the matching module-level default, resolved at call time by the function that uses it."""
    if not confirm:
        raise DeleteBlocked("Falta confirmación explícita: no se borró nada.", "CONFIRM_REQUIRED")
    db_result = run_delete_db(str(content_id), db_path=db_path, out_dir=out_dir)
    move_result = move_to_eliminados(db_result["path"])
    sidecars = cleanup_sidecars(str(content_id), track_id, db_result["path"], decisions_dir=decisions_dir,
                                 answers_dir=answers_dir, registry_path=registry_path, re_export_labels=re_export_labels)
    _append_log({
        "contentId": str(content_id), "title": db_result["title"], "at": datetime.now().isoformat(),
        "dbBackup": db_result["backup"], "audio": move_result, "sidecarsRemoved": sidecars,
    }, log_path=log_path)
    return {"ok": True, "db": db_result, "audio": move_result, "sidecars": sidecars}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--verify-deleted"]:  # internal: fresh-process read-back used by _confirm_deleted_persisted
        print(json.dumps(_verify_deleted_child(argv[1])))
        return
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--content-id", required=True)
    p.add_argument("--confirm", action="store_true", help="REQUIRED to actually delete. Default: preview only, nothing touched.")
    p.add_argument("--track-id", default=None, help="Optional: also clean up a pre-Rekordbox-migration pha_<track_id> sidecar key.")
    a = p.parse_args(argv)
    if not a.confirm:
        print(json.dumps(preview_delete(a.content_id), indent=2, ensure_ascii=False))
        return
    print(json.dumps(delete_track(a.content_id, confirm=True, track_id=a.track_id), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
