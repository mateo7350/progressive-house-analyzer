"""rekordbox_adapter_v1 (2026-11-02, plan B6): a real adapter (wraps pyrekordbox, read-only here - writing
stays rekordbox_sync.py's guarded run_write(), reused rather than duplicated) and a fake, in-memory one
with the exact same interface, for tests that must never touch a real master.db.

PHA cues are marked by their Comment field ("PHA xyz" - the same convention rekordbox_sync.py already
uses); anything else in Kind=0 (memory cue) territory is a USER cue, never touched.

Manual-edit detection: after a real write, the writer saves a snapshot of exactly what it wrote
(save_write_snapshot()). The next time anything looks at that track, detect_manual_edit() compares the
LIVE PHA cues against that snapshot - any difference means the user changed something in Rekordbox since
the last PHA write (a color, a position, deleted one) with nobody recording it anywhere else. That is
never silently overwritten: it goes to Review, exactly like any other real conflict in this plan.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))
from pha_data_paths_v1 import REKORDBOX_WRITE_SNAPSHOT_DIR as SNAPSHOT_DIR  # noqa: E402
from pha_data_paths_v1 import OLD_LIBRARY_HISTORY_PATH  # noqa: E402

import pha_cue_identity_v1 as pci  # noqa: E402 - one rule, one module (row ID from the snapshot; text only before that)
from pha_cue_identity_v1 import es_cue_de_pha  # noqa: E402
import section_hotcues_v1 as shc  # noqa: E402


def is_pha_cue(comment: str | None) -> bool:
    return es_cue_de_pha(comment)


def _memory_entry(c) -> dict:
    return {"id": str(c.ID), "uuid": c.UUID, "in_ms": int(c.InMsec), "color": int(c.Color), "comment": c.Comment}


class RealRekordboxAdapter:
    """Thin, read-only wrapper over pyrekordbox for this module's purposes - writing is deliberately NOT
    duplicated here, it stays rekordbox_sync.run_write()'s job."""

    def __init__(self, db_path=None, unlock: bool = True):
        import rekordbox_sync as rs
        self._rs = rs
        self._db_path = rs.db_path_or_default(db_path)
        self._unlock = unlock  # False only in tests, against a plain/unencrypted schema-only db
        # 2026-11-14 (performance): opening the encrypted master.db costs ~0.14 s PER CONNECTION and review-list
        # used to open 2-3 per track (~85 s of a ~105 s review-list on 213 tracks). Both caches live and die with
        # THIS adapter instance (one per command), so nothing can go stale across a write: prefetch is explicit
        # (only review-list calls it) and the identity of a library does not change within one command.
        self._cues_prefetched: dict[str, list[dict]] = {}
        self._db_identity_cache: dict | None = None

    def is_rekordbox_open(self) -> bool:
        return bool(self._rs.rekordbox_pid())

    def prefetch_memory_cues(self, content_ids) -> None:
        """ONE query for many tracks' memory cues (same filter/order as get_memory_cues); later get_memory_cues()
        calls for these ids are answered from memory. Ids with no cues are stored as [] (not "unknown")."""
        ids = [str(c) for c in content_ids if c]
        if not ids:
            return
        Rekordbox6Database, tables, _ = self._rs._db_modules()
        db = Rekordbox6Database(path=self._db_path, db_dir=self._db_path.parent, unlock=self._unlock)
        try:
            found: dict[str, list[dict]] = {i: [] for i in ids}
            rows = (db.session.query(tables.DjmdCue).filter(tables.DjmdCue.ContentID.in_(ids), tables.DjmdCue.Kind == 0)
                   .order_by(tables.DjmdCue.ContentID, tables.DjmdCue.InMsec).all())
            for c in rows:
                found.setdefault(str(c.ContentID), []).append(_memory_entry(c))
            self._cues_prefetched.update(found)
        finally:
            self._rs._release_db(db)

    def get_memory_cues(self, content_id: str) -> list[dict]:
        cached = self._cues_prefetched.get(str(content_id))
        if cached is not None:
            return [dict(c) for c in cached]
        Rekordbox6Database, tables, _ = self._rs._db_modules()
        db = Rekordbox6Database(path=self._db_path, db_dir=self._db_path.parent, unlock=self._unlock)
        try:
            cues = (db.session.query(tables.DjmdCue).filter_by(ContentID=str(content_id), Kind=0)
                   .order_by(tables.DjmdCue.InMsec).all())
            return [_memory_entry(c) for c in cues]
        finally:
            self._rs._release_db(db)

    def get_hot_cues(self, content_id: str) -> list[dict]:
        """Every hot cue (Kind != 0) of the track, with the row ID and UUID that ownership is decided by
        (section_hotcues_v1.classify_pads)."""
        Rekordbox6Database, tables, _ = self._rs._db_modules()
        db = Rekordbox6Database(path=self._db_path, db_dir=self._db_path.parent, unlock=self._unlock)
        try:
            rows = (db.session.query(tables.DjmdCue)
                    .filter(tables.DjmdCue.ContentID == str(content_id), tables.DjmdCue.Kind != 0)
                    .order_by(tables.DjmdCue.Kind).all())
            return [{"id": str(c.ID), "uuid": c.UUID, "kind": int(c.Kind), "in_ms": int(c.InMsec),
                     "color_table_index": None if c.ColorTableIndex is None else int(c.ColorTableIndex),
                     "comment": c.Comment or ""} for c in rows]
        finally:
            self._rs._release_db(db)

    def get_db_identity(self) -> dict | None:
        """2026-11-10 (point 1, real issue found - Rekordbox rewrites master.db on every save, even just
        opening a track, so size+mtime made EVERY snapshot look stale the moment the user next opened
        Rekordbox, exactly when "deshacer" most needs a trustworthy one): identity of WHICH library this
        is, never which version of the file - the absolute resolved path, plus DjmdProperty's own DBID +
        DeviceID (confirmed by querying the real library: DjmdProperty has exactly one row, a real,
        stable per-library identifier pyrekordbox already exposes - never derived from the file's own
        bytes)."""
        if self._db_identity_cache is not None:
            return dict(self._db_identity_cache)
        resolved_path = str(Path(self._db_path).resolve())
        internal_id = None
        try:
            Rekordbox6Database, tables, _ = self._rs._db_modules()
            db = Rekordbox6Database(path=self._db_path, db_dir=self._db_path.parent, unlock=self._unlock)
            try:
                prop = db.session.query(tables.DjmdProperty).first()
                if prop is not None:
                    internal_id = f"{prop.DBID}:{prop.DeviceID}"
            finally:
                self._rs._release_db(db)
        except Exception:  # noqa: BLE001 - identity is best-effort; a real mismatch is still caught via path
            internal_id = None
        self._db_identity_cache = {"path": resolved_path, "internal_id": internal_id}
        return dict(self._db_identity_cache)


class FakeRekordboxAdapter:
    """In-memory, same interface as RealRekordboxAdapter - for tests. Nothing here ever touches a file."""

    def __init__(self):
        self._cues: dict[str, list[dict]] = {}
        self._hot_cues: dict[str, list[dict]] = {}
        self._open = False
        self._db_identity = None  # tests set this directly to simulate a real library's stable identity

    def seed_cues(self, content_id: str, cues: list[dict]) -> None:
        self._cues[str(content_id)] = [dict(c) for c in cues]

    def seed_hot_cues(self, content_id: str, cues: list[dict]) -> None:
        self._hot_cues[str(content_id)] = [dict(c) for c in cues]

    def get_hot_cues(self, content_id: str) -> list[dict]:
        return [dict(c) for c in self._hot_cues.get(str(content_id), [])]

    def set_rekordbox_open(self, value: bool) -> None:
        self._open = value

    def get_db_identity(self) -> dict | None:
        return self._db_identity  # None by default - detect_manual_edit() skips the identity check then

    def is_rekordbox_open(self) -> bool:
        return self._open

    def get_memory_cues(self, content_id: str) -> list[dict]:
        return [dict(c) for c in self._cues.get(str(content_id), [])]


def _snapshot_path(content_id: str, directory: Path | None = None) -> Path:
    d = directory or SNAPSHOT_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{content_id}.json"


def save_write_snapshot(content_id: str, written_cues: list[dict], directory: Path | None = None,
                        db_identity: dict | None = None, hot_cues: list[dict] | None = None,
                        undo_hot: dict | None = None, undo_memory: dict | None = None) -> None:
    """Called right after a real write succeeds (never from this module - the caller, harm_write_v1's
    real_run(), is responsible for calling this exactly once per successful write). written_cues: the
    exact PHA cues just written, as {"id", "uuid", "in_ms", "color", "comment"} - the row ids are how they are
    recognised from then on. ``undo_memory``: the memory cues that write replaced. Atomic write + backup, same pattern
    human_decisions_v1 already uses. ``db_identity`` (from adapter.get_db_identity(), point 1 of the
    follow-up safeguards round): records WHICH library this snapshot belongs to - detect_manual_edit()
    refuses to trust a snapshot whose recorded identity doesn't match the db it's being compared against
    now, rather than silently treating a snapshot from a DIFFERENT library (e.g. a test copy) as if it
    were real production history.

    ``hot_cues``: the section hot cues PHA owns on this track, with row ID/UUID. None = "this write did not
    touch them": the previous snapshot's list is carried over, so a memory-cue write never forgets which hot
    cues are PHA's. [] = PHA owns none."""
    path = _snapshot_path(content_id, directory)
    if hot_cues is None and path.is_file():
        hot_cues = json.loads(path.read_text(encoding="utf-8")).get("hot_cues")
    if path.is_file():
        backup = path.with_name(f"{path.stem}.{datetime.now():%Y%m%d_%H%M%S}.bak{path.suffix}")
        shutil.copy2(path, backup)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps({"content_id": content_id, "written_at": datetime.now().isoformat(timespec="seconds"),
                               "cues": written_cues, "db_identity": db_identity,
                               **({"hot_cues": hot_cues} if hot_cues is not None else {}),
                               **({"undo_hot": undo_hot} if undo_hot is not None else {}),
                               **({"undo_memory": undo_memory} if undo_memory is not None else {})},
                              indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_write_snapshot(content_id: str, directory: Path | None = None) -> dict | None:
    path = _snapshot_path(content_id, directory)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _write_result_runs() -> list[dict]:
    """2026-11-10 (correction round: write_result.json replaces summary.json as the old-writer history
    source - summary.json is a mutable analysis file that drifts as new plans are computed, which produced
    a real false "manual edit" positive for Guy J; write_result.json's own OWN per-run booleans turned out
    to carry no cue-level data either, so this reads the real backup CHAIN instead - see
    expected_cues_from_old_library()'s docstring for the full reasoning). One entry per write_result.json
    found under output/, in the shape {"path", "backup", "backup_mtime", "ok_ids": {content_id, ...}} -
    "backup_mtime" is None (run excluded below) if its own backup file no longer exists on disk."""
    runs = []
    for path in sorted(ROOT.glob("output/**/write_result.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        backup = data.get("backup")
        backup_path = Path(backup) if backup else None
        backup_mtime = backup_path.stat().st_mtime if backup_path and backup_path.is_file() else None
        ok_ids = {str(r["content_id"]) for r in data.get("results", []) if r.get("ok")}
        runs.append({"path": path, "backup": backup_path, "backup_mtime": backup_mtime, "ok_ids": ok_ids})
    return runs


def _real_backup_files(rekordbox_dir: Path) -> list[tuple[float, Path]]:
    """Every real master.db.*.bak in the live Rekordbox app-data directory, sorted ascending by mtime -
    the mtime of a backup file IS the instant it was taken, i.e. the instant right before whatever write
    attempt (successful or not) triggered it."""
    out = [(p.stat().st_mtime, p) for p in rekordbox_dir.glob("master.db.*.bak") if p.is_file()]
    out.sort(key=lambda t: t[0])
    return out


def _real_cues_from_backup(backup_path: Path, content_id: str) -> list[dict]:
    """Opens a COPY of a real backup file (never the original) read-only, and returns its PHA-tagged
    memory cues for content_id exactly as pyrekordbox reads them - real InMsec/Color/Comment, not a
    reconstruction. Empirically confirmed (2026-11-10) against content_id 137865808: the backup taken
    right before run R+1 matches, byte-for-byte, the cues written by run R and still live today.

    Used ONLY by scripts/dev/extract_old_library_history_v1.py (the one-time extraction) - the live path
    (expected_cues_from_old_library() below) never opens a real backup file itself any more; see that
    function's docstring for why."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="pha_history_backup_read_") as tmp:
        copy_path = Path(tmp) / "master.db"
        shutil.copy2(backup_path, copy_path)
        adapter = RealRekordboxAdapter(db_path=copy_path)
        cues = adapter.get_memory_cues(content_id)
    return [c for c in cues if is_pha_cue(c["comment"])]


def backup_for_content_id(content_id: str) -> Path | None:
    """The one real backup file that holds content_id's confirmed post-write state, per the
    "backup taken right before run R+1 = real state right after run R" rule - see
    expected_cues_from_old_library()'s docstring. None if no confirmed write for this content_id has a
    later backup to confirm it (used by the extraction script; also usable for a future track whose
    history needs re-extracting after a new real write)."""
    runs = [r for r in _write_result_runs() if r["backup_mtime"] is not None]
    candidate_runs = sorted((r for r in runs if str(content_id) in r["ok_ids"]), key=lambda r: r["backup_mtime"])
    if not candidate_runs:
        return None
    latest_run = candidate_runs[-1]
    import rekordbox_sync as rs
    rekordbox_dir = rs.db_path_or_default(None).parent
    all_backups = _real_backup_files(rekordbox_dir)
    after_backups = [p for mtime, p in all_backups if mtime > latest_run["backup_mtime"]]
    return after_backups[0] if after_backups else None


_HISTORY_CACHE: dict = {}  # {"mtime": float, "data": dict} - reloaded only if the file on disk changed


def _load_old_library_history() -> dict:
    """Reads the extracted, read-only history file's "tracks" map (see
    scripts/dev/extract_old_library_history_v1.py) - a per-process cache keyed on the file's own mtime,
    so a real run that touches many tracks doesn't re-read/re-parse this JSON file on every content_id."""
    if not OLD_LIBRARY_HISTORY_PATH.is_file():
        return {}
    mtime = OLD_LIBRARY_HISTORY_PATH.stat().st_mtime
    if _HISTORY_CACHE.get("mtime") != mtime:
        _HISTORY_CACHE["mtime"] = mtime
        _HISTORY_CACHE["data"] = json.loads(OLD_LIBRARY_HISTORY_PATH.read_text(encoding="utf-8")).get("tracks", {})
    return _HISTORY_CACHE["data"]


def expected_cues_from_old_library(content_id: str, history_override: list[dict] | None = None) -> list[dict] | None:
    """2026-11-10 (protection round, on top of the correction round of the same day): the best available
    record of what the OLD writer (rekordbox_sync.py's run_write()/_write_track(), still the live writer
    today) actually wrote for this track.

    summary.json (OLD_LIBRARY) is NEVER used, not even as a fallback - it is a mutable analysis file that
    gets recomputed as newer schemes/fixes land, so "what it currently says" silently drifts away from
    "what was actually written to Rekordbox." This produced a real false "manual edit" positive for Guy J
    (content_id 139291053): summary.json had moved on to a HARM-scheme recompute while the live cues were
    still the older H/V/R write that was never rewritten.

    write_result.json (the per-run write verification record) was tried next and rejected as the primary
    source too: all 20 real files found (2026-09-21 through 2026-10-30, 188 distinct content_ids) carry
    only pass/fail verification booleans per content_id, never the actual written cue list.

    The real source: every real write backs up master.db to the live Rekordbox app-data directory before
    mutating it, and the old writer did the same - those backup files are still on disk, confirmed, and
    the backup taken right before run R+1 is the exact, real, post-write state of run R (empirically
    verified byte-for-byte, 2026-11-10). This function does NOT open those backups itself, though -
    extract_old_library_history_v1.py did that ONCE and wrote the result to OLD_LIBRARY_HISTORY_PATH,
    a file this module owns and treats as read-only from here on. Reasons: (1) those 19 backup files are
    now the ONLY surviving evidence of what the old writer wrote - a Rekordbox backup-rotation policy or
    someone cleaning that folder would otherwise make every track's history unrecoverable again, so it is
    extracted into our own data/ once rather than re-derived from a resource outside our control on every
    call; (2) performance - re-opening a handful of ~8MB SQLCipher files per content_id does not scale to
    a real batch write. Returns None - same as "no record at all" - for a content_id with no entry in the
    extracted file (never had a confirmed write, or its last write has no later backup to confirm it).

    ``history_override``, when given, is used verbatim instead of any of the above - the test seam; no
    production caller ever passes it."""
    if history_override is not None:
        return history_override
    return _load_old_library_history().get(str(content_id), {}).get("cues")


def pha_memory_cues(content_id: str, adapter, directory: Path | None = None) -> list[dict]:
    """The live memory cues of the track that are PHA's (pha_cue_identity_v1.cues_de_pha)."""
    snapshot = load_write_snapshot(content_id, directory)
    return pci.cues_de_pha(adapter.get_memory_cues(content_id), snapshot and snapshot["cues"])


def classify_live_cues(content_id: str, adapter, history_override: list[dict] | None = None,
                       directory: Path | None = None) -> dict:
    """Permanent rule (2026-11-10, refined the same day after a real gap was found: a PHA-tagged cue the
    user had moved BY HAND would have been silently re-replaced, since the tag alone was being trusted
    even when a real old-library record existed to check it against). Every LIVE memory cue is classified
    per-cue, never per-track, into exactly one of three buckets:
      - "recognized" (safe to replace without asking): comment tagged "PHA ..." AND (if there IS a
        baseline record for this track) its (in_ms, color) matches what that baseline says it put there;
        OR, even without the tag, an UNMARKED cue whose (in_ms, color) matches the baseline exactly - not
        a coincidence worth re-asking about every time. When there is NO baseline at all (a genuinely new
        track, nothing to check against), the tag alone is enough.
      - "manual_edit" (NEVER silently replaced - a real, surfaced manual edit): tagged "PHA ..." but a
        baseline record EXISTS for this track and this cue's (in_ms, color) does NOT match anything in
        it - the user moved or recolored a real PHA cue by hand. The whole write for this track is
        blocked, same severity as the old snapshot-vs-live manual-edit check, just resolved per-cue at
        bootstrap time instead of needing a prior real write's own snapshot first.
      - "kept_unrecognized" (NEVER deleted, ever, never blocks anything): nothing proves it's PHA's, and
        it does not look like an edited PHA cue either. The user's own cue, permanently. If the user ever
        wants it gone, that is an ordinary "cue" human_decisions_v1 decision, not a new mechanism.
    Same rule for a track with real old-library history and one without - not a test-library-only mode.

    2026-11-11 (real bug found validating the cue_plan connection, Guy J/139291053): the baseline is the
    most RECENT confirmed truth about "what PHA itself put there" - a track's own write_snapshot (once the
    new writer has written it at least once) supersedes old_library_history_v1.json (the OLD writer's
    pre-HARM record) entirely, never both at once. Comparing live HARM cues against a pre-HARM old-scheme
    record (different positions/colors by design) was misclassifying a track's own just-written cues as a
    manual edit, which would have DUPLICATED them on a second real write instead of recognizing them as
    already-current. A track with no write_snapshot yet keeps comparing against old_library_history_v1.json
    exactly as before - this only changes behavior once a confirmed write_snapshot exists."""
    snapshot = load_write_snapshot(content_id, directory)
    if snapshot is not None and pci.tiene_filas(snapshot["cues"]):
        by_row = {pci.clave_de_fila(c): pci.contenido(c) for c in snapshot["cues"]}
        out = {"recognized": [], "manual_edits": [], "kept_unrecognized": [], "has_old_record": True}
        for c in adapter.get_memory_cues(content_id):
            written = by_row.get(pci.clave_de_fila(c))
            bucket = ("kept_unrecognized" if written is None
                      else "recognized" if written == pci.contenido(c) else "manual_edits")
            out[bucket].append(c)
        return out
    if snapshot is not None:
        expected = snapshot["cues"]
    else:
        expected = expected_cues_from_old_library(content_id, history_override) or []
    expected_positions = {(int(c["in_ms"]), int(c["color"])) for c in expected}
    has_old_record = bool(expected)
    recognized, manual_edits, kept = [], [], []
    for c in adapter.get_memory_cues(content_id):
        tagged = is_pha_cue(c["comment"])
        matches_old = (int(c["in_ms"]), int(c["color"])) in expected_positions
        if tagged and (matches_old or not has_old_record):
            recognized.append(c)
        elif tagged and has_old_record:  # tagged, but doesn't match anything the old writer ever put there
            manual_edits.append(c)
        elif matches_old:  # unmarked, but lands exactly where/what-color the old record says
            recognized.append(c)
        else:
            kept.append(c)
    return {"recognized": recognized, "manual_edits": manual_edits, "kept_unrecognized": kept,
           "has_old_record": has_old_record}


def bootstrap_initial_snapshot(content_id: str, adapter, history_override: list[dict] | None = None,
                               directory: Path | None = None) -> dict:
    """Runs ONCE per track, before the new writer (harm_write_v1/B7) ever writes to it, for any track
    that has no write_snapshot yet. Per-cue classification (classify_live_cues()) always resolves - there
    is no more "ambiguous, can't tell" whole-track outcome:
      - "BOOTSTRAPPED" (has old-library history) or "NO_OLD_RECORD" (genuinely new track) when no cue was
        classified as a real manual edit - the "recognized" cues become the baseline snapshot, and
        "kept_unrecognized" is reported so the caller's write plan never touches them.
      - "MANUAL_EDIT_ON_BOOTSTRAP" when at least one cue IS a real, detected manual edit (a PHA-tagged cue
        that doesn't match the old record) - no snapshot is saved; the caller must block this track, same
        severity as a normal snapshot-vs-live manual edit.
    Never overwrites an existing snapshot - only acts when load_write_snapshot() returns None."""
    if load_write_snapshot(content_id, directory) is not None:
        return {"status": "ALREADY_HAS_SNAPSHOT"}
    classified = classify_live_cues(content_id, adapter, history_override, directory)
    if classified["manual_edits"]:
        return {"status": "MANUAL_EDIT_ON_BOOTSTRAP", "manual_edits": classified["manual_edits"],
                "cues": classified["recognized"], "kept_unrecognized": classified["kept_unrecognized"]}
    db_identity = adapter.get_db_identity() if hasattr(adapter, "get_db_identity") else None
    save_write_snapshot(content_id, classified["recognized"], directory, db_identity)
    return {"status": "BOOTSTRAPPED" if classified["has_old_record"] else "NO_OLD_RECORD",
            "cues": classified["recognized"], "kept_unrecognized": classified["kept_unrecognized"]}


def detect_manual_edit(content_id: str, adapter, directory: Path | None = None) -> dict:
    """Compares the LIVE PHA cues (via the adapter - real or fake) against the last write snapshot.
    {"manual_edit": bool, "reason": "no_snapshot_yet" | "snapshot_db_mismatch" | None, "live": [...],
    "snapshot": [...] | None} - never a bare boolean, always enough to show WHAT changed.

    "no_snapshot_yet" is NOT a verified "no manual edit" - it means B6's bootstrap never ran for this
    track. A caller about to show or act on this result for a real write must call
    detect_manual_edit_with_bootstrap() instead (2026-11-10) - calling this function directly and trusting
    manual_edit=False on "no_snapshot_yet" is exactly the gap that function closes; this one is kept as
    the plain, bootstrap-free comparison FakeRekordboxAdapter's own tests and other non-write-path callers
    still use.

    "snapshot_db_mismatch": the snapshot's own recorded db identity (resolved path + DjmdProperty's
    DBID/DeviceID - never size/mtime, which Rekordbox changes on every save, even just opening a track)
    does not match the master.db being compared against now - e.g. a snapshot a test wrote against a
    COPY, now being read back against the real file, or vice versa. Never silently trusted either way -
    treated the same as a real manual edit (blocks a write) rather than guessed at."""
    snapshot = load_write_snapshot(content_id, directory)
    every = adapter.get_memory_cues(content_id)
    live = pci.cues_de_pha(every, snapshot and snapshot["cues"])
    if snapshot is None:
        return {"manual_edit": False, "reason": "no_snapshot_yet", "live": live, "snapshot": None}
    recorded_identity = snapshot.get("db_identity")
    current_identity = adapter.get_db_identity() if hasattr(adapter, "get_db_identity") else None
    if recorded_identity is not None and current_identity is not None and recorded_identity != current_identity:
        return {"manual_edit": True, "reason": "snapshot_db_mismatch", "live": live, "snapshot": snapshot["cues"]}
    want = sorted(pci.contenido(c) for c in snapshot["cues"])
    have = sorted(pci.contenido(c) for c in live)
    kept = [c for c in every if c not in live]
    # section hot cues PHA wrote count the same way: moved, replaced or deleted by hand = manual edit
    owned = snapshot.get("hot_cues")
    hot_edits = shc.manual_edits(adapter.get_hot_cues(content_id), owned) if owned else []
    if hot_edits:
        return {"manual_edit": True, "reason": "hot_cue_edited", "live": live, "snapshot": snapshot["cues"],
                "hot_edits": hot_edits}
    return {"manual_edit": want != have, "reason": None, "live": live, "snapshot": snapshot["cues"],
            "kept_unrecognized": kept}


def detect_manual_edit_with_bootstrap(content_id: str, adapter, history_override: list[dict] | None = None,
                                      directory: Path | None = None) -> dict:
    """The write path must never trust a bare manual_edit=False that only means "no_snapshot_yet" - that
    is NOT the same as "confirmed no manual edit". Runs bootstrap_initial_snapshot() first (idempotent:
    instant "ALREADY_HAS_SNAPSHOT" if one already exists). A freshly-bootstrapped track with no detected
    manual edit reports manual_edit=False and ``kept_unrecognized`` so the caller's write plan can
    report/protect those cues. A track whose bootstrap finds a real, per-cue manual edit (a PHA-tagged
    cue that doesn't match the old record) reports manual_edit=True, same severity as the normal
    snapshot-vs-live check. Once a real snapshot exists, falls through to detect_manual_edit() unaffected
    by any of this."""
    if load_write_snapshot(content_id, directory) is None:
        bootstrap = bootstrap_initial_snapshot(content_id, adapter, history_override, directory)
        if bootstrap["status"] == "MANUAL_EDIT_ON_BOOTSTRAP":
            return {"manual_edit": True, "reason": "manual_edit_on_bootstrap",
                   "live": bootstrap["manual_edits"], "snapshot": None,
                   "kept_unrecognized": bootstrap["kept_unrecognized"]}
        return {"manual_edit": False, "reason": None, "live": bootstrap["cues"], "snapshot": bootstrap["cues"],
               "kept_unrecognized": bootstrap["kept_unrecognized"]}
    return detect_manual_edit(content_id, adapter, directory)
