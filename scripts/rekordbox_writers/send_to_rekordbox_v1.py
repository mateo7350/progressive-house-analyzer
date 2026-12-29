"""Discover "Fase 2" (2026-10-07): "Enviar a Rekordbox" - sends Discover-imported tracks (Registry entries whose
discover_classification.rekordbox_status == "imported") to the real Rekordbox library: one new DjmdContent per
track (Rating + ColorID from discover_classification), reusing or creating the target playlist inside the
Settings-configured folder (frontend/.local/pha-config.json), reading back and confirming the whole batch before
ever committing. On a passed commit, each sent track's discover_classification.rekordbox_status becomes
"sent_pending_analysis" and its rekordbox.content_id/imported_status are stamped (the SAME fields R5's Rekordbox
sync already uses - never a second, duplicate place to store a content_id).

Calcado de apply_track_adjustments_v1.py / the Fase-2 diagnostic send_test_track_to_rekordbox_v1.py: dry-run by
default (prints the plan, writes nothing); --apply requires Rekordbox AND its Agent closed, backs up master.db +
masterPlaylists6.xml with a verified hash, does ONE commit for the whole batch (all-or-nothing - any single
track's pre-commit readback failing aborts the whole batch, nothing partially written), reads back with a NEW
connection after commit, runs PRAGMA integrity_check + wal_checkpoint(TRUNCATE), and writes report.json +
RESTORE.txt under output/send_to_rekordbox_v1/<timestamp>/.

ColorID is written as a STRING ("5", not 5) - confirmed the hard way against the real DjmdColor table (2026-10-07,
see docs/... the controlled test). Duplicate-by-path uses review_decisions.normalize_path (slash+case-insensitive),
never just pyrekordbox's own add_content() ValueError (which compares the raw string) - checked against every
existing DjmdContent row before any write is attempted.

The Rekordbox write and the Registry status update are two separate steps on purpose: if the write passes but the
Registry update then fails (e.g. a lock timeout), this is reported loudly (exit code 2, registry_update_errors in
the report) - Rekordbox itself is never left half-written (that part already passed-or-rolled-back atomically),
but the Registry's own "did this get sent" bookkeeping might lag and needs a human to check output/.../report.json.

Usage:
    .venv-rekordbox-audit/Scripts/python.exe send_to_rekordbox_v1.py --registry-track-ids ID1 [ID2 ...] [--apply]
        [--db-path P] [--registry-path P]

    .venv-rekordbox-audit/Scripts/python.exe send_to_rekordbox_v1.py --check-analyzed [--registry-path P] [--db-path P]
        Read-only: for every entry with rekordbox_status == "sent_pending_analysis", checks whether Rekordbox has
        since analyzed it (AnalysisDataPath/BPM/a readable grid) and, if so, advances it to "analyzed" (this is a
        Registry-only write; master.db is only ever read here, never backed up or modified).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import playlist_edit_v1 as ple  # noqa: E402
import playlists_readonly as pl  # noqa: E402
import rekordbox_sync as sync  # noqa: E402
import review_decisions as rd  # noqa: E402
import wav_info_tags as wit  # noqa: E402
from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry, strip_artist_prefix  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "product"))
from texts_v1 import TXT  # noqa: E402
import loop_playlists_write_v1 as lpw  # noqa: E402

OUT_ROOT = ROOT / "output" / "send_to_rekordbox_v1"
# DjmdColor.ID (string) <-> color name - matches the real DjmdColor table (verified 2026-10-07) and the frontend's
# own RekordboxColor order ('pink'|'red'|'orange'|'yellow'|'green'|'aqua'|'blue'|'purple').
COLOR_NAME_TO_DJMD_COLOR_ID = {"pink": "1", "red": "2", "orange": "3", "yellow": "4", "green": "5", "aqua": "6", "blue": "7", "purple": "8"}


class SendError(RuntimeError):
    pass


def _destination_problem(path: str, playlists: dict[str, str], folders: dict[str, str], loops: set[str]) -> str | None:
    """Why ``path`` cannot be used as a destination, or None: it is one playlist, or it can be created."""
    parent, _, name = path.rpartition(" > ")
    if any(i in loops for i, p in playlists.items() if p == path) or any(i in loops for i, p in folders.items() if p == parent):
        return TXT.send_to_rekordbox_v1.loops_no_se_toca(path)
    if list(playlists.values()).count(path) > 1:
        return TXT.send_to_rekordbox_v1.hay_mas_de_una_playlist(path)
    if path in playlists.values():
        return None
    if not name.strip():
        return f"nombre de playlist inválido: {path!r}"
    if parent and list(folders.values()).count(parent) != 1:
        return TXT.send_to_rekordbox_v1.la_carpeta_no_existe_en(parent)
    return None


def resolve(session, tables, registry: TrackRegistry, registry_track_ids: list[str]) -> list[dict]:
    """Read-only validation against master.db AND the Registry; one action dict per track. Each goes to the playlist
    chosen when it was imported (its path), or to none ("Decidir después"). Raises SendError - nothing written - the
    moment anything doesn't check out."""
    playlists, folders = pl.playlist_paths(session, tables)
    loops = ple.loops_protected(session, tables, lpw.load_state())
    actions: list[dict] = []
    seen_paths: set[str] = set()
    for rid in registry_track_ids:
        entry = registry.get_track(rid)
        if entry is None:
            raise SendError(TXT.send_to_rekordbox_v1.registrytrackid_no_existe_en_el(rid))
        dc = entry.discover_classification
        if dc.rekordbox_status != "imported":
            raise SendError(TXT.send_to_rekordbox_v1.estado_actual_es_no_imported(rid, dc.rekordbox_status.value))
        if dc.rating is None or not isinstance(dc.rating, int) or not 0 <= dc.rating <= 5:
            raise SendError(TXT.send_to_rekordbox_v1.sin_rating_valido_0_5(rid))
        color_id = COLOR_NAME_TO_DJMD_COLOR_ID.get(dc.color or "")
        if color_id is None:
            raise SendError(TXT.send_to_rekordbox_v1.color_invalido_o_ausente_nada(rid, dc.color))
        destination = (dc.playlist_name or "").strip() or None
        problem = _destination_problem(destination, playlists, folders, loops) if destination else None
        if problem:
            raise SendError(f"{rid}: {problem} - nada se envía")
        audio_path = Path(entry.path.current_audio_path)
        if not audio_path.is_file():
            raise SendError(TXT.send_to_rekordbox_v1.el_archivo_no_existe_en(rid, audio_path))
        norm = rd.normalize_path(str(audio_path))
        if norm in seen_paths:
            raise SendError(TXT.send_to_rekordbox_v1.ruta_duplicada_dentro_de_este(rid, audio_path))
        seen_paths.add(norm)
        # Duplicate-by-path against the REAL database, normalized - never relies only on pyrekordbox's own
        # add_content() ValueError (which compares the raw string, case/slash-sensitive).
        existing = [c for c in session.query(tables.DjmdContent).all() if rd.normalize_path(str(c.FolderPath or "")) == norm]
        if existing:
            raise SendError(TXT.send_to_rekordbox_v1.ya_existe_en_rekordbox_contentid(rid, existing[0].ID, existing[0].FolderPath))
        # 2026-10-07 (Joggen title fix): Title/Artist come from the WAV's own RIFF INFO tags (IART/INAM) when
        # present - that's what actually ends up on disk, independent of whatever the registry's metadata.title
        # happened to capture at import time (which can predate a title-cleanup fix, as Joggen's did). Only when
        # a tag is missing/unreadable does this fall back to the registry's own title/artist, with
        # strip_artist_prefix applied so a pre-existing "<artist> - <title>" registry title is never sent as-is.
        wav_tags = wit.read_wav_info_tags(audio_path)
        title = _real_tag(wav_tags.get("INAM")) or strip_artist_prefix(entry.metadata.title, entry.metadata.artist) or "Untitled"
        artist = _real_tag(wav_tags.get("IART")) or _real_tag(entry.metadata.artist) or None
        actions.append({
            "registry_track_id": rid, "title": title, "artist": artist,
            "title_source": "wav_tag" if wav_tags.get("INAM") else "registry", "audio_path": str(audio_path),
            "rating": dc.rating, "color": dc.color, "color_id": color_id,
            "playlist": destination,
        })
    return actions


def _append_to_playlist(db, tables, playlist, content) -> None:
    """Adds the track after the last one, without renumbering the others. pyrekordbox numbers it "count + 1", which
    lands in the middle of a playlist whose numbering has gaps."""
    songs = db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=str(playlist.ID)).all()
    last = max((int(s.TrackNo or 0) for s in songs), default=0)
    song = db.add_to_playlist(playlist, content)
    song.TrackNo = max(last + 1, int(song.TrackNo))


def _find_or_create_playlist(db, tables, path: str):
    playlists, folders = pl.playlist_paths(db.session, tables)
    found = next((i for i, p in playlists.items() if p == path), None)
    if found is not None:
        return db.session.query(tables.DjmdPlaylist).filter_by(ID=found).one()
    parent, _, name = path.rpartition(" > ")
    # the same rule as the "Nueva playlist" screen (playlist_edit_v1): a usable name, a real folder, no repeated name
    return ple.create_playlist_in_session(db, tables, name, next(i for i, p in folders.items() if p == parent) if parent else None)


def _real_tag(value):
    """None for a tag that is just what a program makes of a missing value ("undefined", "null"): never an artist/title in Rekordbox.
    (2026-12-09: a WAV with the artist tag "undefined" became an artist named "undefined" in the real master.db.)"""
    if not isinstance(value, str):
        return None
    v = value.strip()
    return None if v in ("", "undefined", "null") else v


def _get_or_create_artist(db, tables, name: str):
    existing = db.get_artist(Name=name).one_or_none()
    if existing is not None:
        return existing
    return db.add_artist(name=name)


def _readback_one(session, tables, db, content_id: str, playlist_id: str | None, action: dict) -> bool:
    c = session.query(tables.DjmdContent).filter_by(ID=content_id).one()
    in_place = playlist_id is None or any(s.ContentID == content_id for s in db.get_playlist_songs(PlaylistID=playlist_id).all())
    artist_ok = True
    if action.get("artist"):
        artist_row = session.query(tables.DjmdArtist).filter_by(ID=c.ArtistID).one_or_none() if c.ArtistID else None
        artist_ok = artist_row is not None and artist_row.Name == action["artist"]
    return (c.Title == action["title"] and c.Rating == action["rating"] and c.ColorID == action["color_id"]
            and artist_ok and in_place)


def cmd_check_analyzed(registry_path: Path, db_path: Path) -> dict:
    """Read-only on BOTH master.db and the Registry's own query path; the only WRITE is the Registry status flip
    itself (never touches master.db). Same "needs Rekordbox closed" gate as every other bulk DjmdContent/
    DjmdPlaylist read in this app (review_api.py's cmd_unanalyzed_tracks/cmd_playlists) - if Rekordbox is open,
    reports that back (``rekordboxOpen: True, available: False``) without ever opening master.db, instead of
    attempting the read and risking it against a file Rekordbox itself has open."""
    Rekordbox6Database, tables, rekordbox_pid = sync._db_modules()
    if rekordbox_pid():
        return {"ok": True, "rekordboxOpen": True, "available": False, "checked": 0, "advanced_to_analyzed": [], "still_pending": []}
    registry = TrackRegistry.load(registry_path)
    pending = [e for e in registry.list_tracks() if e.discover_classification.rekordbox_status == "sent_pending_analysis"]
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    advanced, still_pending = [], []
    try:
        for entry in pending:
            cid = entry.rekordbox.content_id
            if not cid:
                still_pending.append({"registry_track_id": entry.registry_track_id, "reason": "no content_id recorded"})
                continue
            content = db.session.query(tables.DjmdContent).filter_by(ID=cid).one_or_none()
            if content is None:
                still_pending.append({"registry_track_id": entry.registry_track_id, "reason": f"ContentID {cid} not found"})
                continue
            grid, grid_err = sync.load_grid(content)
            ready = bool(content.AnalysisDataPath) and content.BPM is not None and bool(grid)
            if ready:
                advanced.append({"registry_track_id": entry.registry_track_id, "content_id": cid, "bpm": content.BPM,
                                  "analysis_data_path": content.AnalysisDataPath, "beats": len(grid) if grid else 0})
            else:
                still_pending.append({"registry_track_id": entry.registry_track_id, "content_id": cid,
                                      "reason": f"not analyzed yet (bpm={content.BPM}, analysisDataPath={content.AnalysisDataPath}, grid_err={grid_err})"})
    finally:
        sync._release_db(db)
    for a in advanced:
        registry.set_discover_rekordbox_status(a["registry_track_id"], "analyzed")
        registry.update_rekordbox_identity(a["registry_track_id"], imported_status="IMPORTED", anlz_available=True, waveform_usable=True)
    return {"ok": True, "rekordboxOpen": False, "available": True, "checked": len(pending), "advanced_to_analyzed": advanced, "still_pending": still_pending}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry-track-ids", nargs="+", default=None)
    parser.add_argument("--check-analyzed", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--db-path", type=Path, default=None, help="default: the real Rekordbox master.db")
    parser.add_argument("--registry-path", type=Path, default=DEFAULT_REGISTRY_PATH)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    db_path = sync.db_path_or_default(args.db_path)

    if args.check_analyzed:
        print(json.dumps(cmd_check_analyzed(args.registry_path, db_path), ensure_ascii=False, indent=2))
        return 0

    if not args.registry_track_ids:
        raise SendError(TXT.send_to_rekordbox_v1.registry_track_ids_o_check)

    Rekordbox6Database, tables, rekordbox_pid = sync._db_modules()
    if rekordbox_pid():
        raise SendError(TXT.send_to_rekordbox_v1.blocked_rekordbox_open_cerra_rekordbox)

    registry = TrackRegistry.load(args.registry_path)
    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        actions = resolve(db.session, tables, registry, args.registry_track_ids)
    finally:
        sync._release_db(db)

    report = {"mode": "apply" if args.apply else "dry-run", "db_path": str(db_path), "actions": actions}
    if not args.apply:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sha_before = sync.sha256(db_path)
    backup = db_path.with_name(f"master.db.pha_send_{stamp}.bak")
    shutil.copy2(db_path, backup)
    if sync.sha256(backup) != sha_before:
        raise SendError("BACKUP_HASH_MISMATCH - nada se escribió")
    xml = db_path.with_name("masterPlaylists6.xml")
    xml_backup = None
    xml_sha_before = None
    if xml.is_file():
        xml_sha_before = sync.sha256(xml)
        xml_backup = xml.with_name(f"masterPlaylists6.xml.pha_send_{stamp}.bak")
        shutil.copy2(xml, xml_backup)
        if sync.sha256(xml_backup) != xml_sha_before:
            raise SendError("XML_BACKUP_HASH_MISMATCH - nada se escribió")

    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    results = []
    try:
        targets: dict[str, object] = {}
        for a in actions:
            path = a["playlist"]
            if path and path not in targets:
                targets[path] = _find_or_create_playlist(db, tables, path)
            target = targets.get(path)
            content = db.add_content(a["audio_path"], Title=a["title"], Rating=a["rating"], ColorID=a["color_id"])
            db.session.flush()
            if a.get("artist"):
                content.ArtistID = _get_or_create_artist(db, tables, a["artist"]).ID
                db.session.flush()
            if target is not None:
                _append_to_playlist(db, tables, target, content)
                db.session.flush()
            results.append({"registry_track_id": a["registry_track_id"], "content_id": str(content.ID), "playlist_id": str(target.ID) if target is not None else None})

        for r, a in zip(results, actions):
            if not _readback_one(db.session, tables, db, r["content_id"], r["playlist_id"], a):
                raise SendError(TXT.send_to_rekordbox_v1.abort_pre_commit_readback_failed(a['registry_track_id']))
        if rekordbox_pid():
            raise SendError(TXT.send_to_rekordbox_v1.blocked_rekordbox_open_before_commit)
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        sync._release_db(db)

    db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
    try:
        post = []
        for r, a in zip(results, actions):
            c = db.session.query(tables.DjmdContent).filter_by(ID=r["content_id"]).one()
            songs = db.get_playlist_songs(PlaylistID=r["playlist_id"]).all() if r["playlist_id"] else []
            artist_row = db.session.query(tables.DjmdArtist).filter_by(ID=c.ArtistID).one_or_none() if c.ArtistID else None
            post.append({"registry_track_id": r["registry_track_id"], "content_id": r["content_id"],
                        "title": c.Title, "artist": artist_row.Name if artist_row else None,
                        "rating": c.Rating, "color_id": c.ColorID, "in_playlist": any(s.ContentID == r["content_id"] for s in songs) if r["playlist_id"] else None,
                        "folder_path": c.FolderPath, "analysis_data_path": c.AnalysisDataPath, "bpm": c.BPM, "length": c.Length,
                        "_expect_rating": a["rating"], "_expect_color_id": a["color_id"], "_expect_title": a["title"], "_expect_artist": a.get("artist")})
        sql = __import__("sqlalchemy").text
        integrity = db.session.execute(sql("PRAGMA integrity_check")).scalar()
        row = db.session.execute(sql("PRAGMA wal_checkpoint(TRUNCATE)")).fetchone()
        checkpoint = [int(v) for v in row] if row is not None else None
    finally:
        sync._release_db(db)

    sha_after = sync.sha256(db_path)
    wal = Path(str(db_path) + "-wal")
    all_rows_ok = all(p["rating"] == p["_expect_rating"] and p["color_id"] == p["_expect_color_id"] and p["in_playlist"] is not False
                       and p["title"] == p["_expect_title"] and p["artist"] == p["_expect_artist"] for p in post)
    passed = all_rows_ok and integrity == "ok" and sha_after != sha_before and (not wal.exists() or wal.stat().st_size == 0)
    for p in post:
        del p["_expect_rating"], p["_expect_color_id"], p["_expect_title"], p["_expect_artist"]

    out_dir = OUT_ROOT / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    report.update({"backup": str(backup), "backup_sha256": sha_before, "xml_backup": str(xml_backup) if xml_backup else None,
                   "xml_backup_sha256": xml_sha_before, "db_sha256_before": sha_before, "db_sha256_after": sha_after,
                   "readback_after_commit": post, "integrity": integrity, "wal_checkpoint": checkpoint, "passed": passed})
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    restore = [f'Copy-Item -LiteralPath "{backup}" -Destination "{db_path}" -Force']
    if xml_backup:
        restore.append(f'Copy-Item -LiteralPath "{xml_backup}" -Destination "{xml}" -Force')
    (out_dir / "RESTORE.txt").write_text("Close Rekordbox first, then in PowerShell:\n" + "\n".join(restore) + "\n", encoding="utf-8")

    if not passed:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 1

    # ---- Registry update: only after the Rekordbox write is confirmed passed. If THIS fails, the Rekordbox
    # write already succeeded and is never undone - reported loudly instead, never silently half-done. ----
    registry_update_errors = []
    for r in results:
        try:
            registry.set_discover_rekordbox_status(r["registry_track_id"], "sent_pending_analysis")
            registry.update_rekordbox_identity(r["registry_track_id"], imported_status="IMPORTED", content_id=r["content_id"])
        except Exception as exc:  # noqa: BLE001 - reported, never swallowed
            registry_update_errors.append({"registry_track_id": r["registry_track_id"], "content_id": r["content_id"], "error": str(exc)})
    report["registry_update_errors"] = registry_update_errors
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if registry_update_errors:
        print("ADVERTENCIA: el envío a Rekordbox se confirmó bien (los temas YA están en tu Rekordbox real), pero no se pudo "
              "actualizar el estado en el Registro para: " + ", ".join(f"{e['registry_track_id']} (ContentID {e['content_id']})" for e in registry_update_errors),
              file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
