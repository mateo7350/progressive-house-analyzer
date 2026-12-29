"""Tests for scripts/rekordbox_writers/send_to_rekordbox_v1.py ("Enviar a Rekordbox", Discover Fase 2).

Every test that touches master.db builds a REAL, isolated SQLite database using pyrekordbox's own schema
(tables.Base.metadata.create_all) in a fresh temp directory - NEVER the real master.db - same pattern as
test_delete_track_v1.py. Rekordbox-open is simulated by monkeypatching sync._db_modules()'s pid-checker only.

Run under the venv that has pyrekordbox:
    .venv-rekordbox-audit/Scripts/python.exe -m unittest tests.test_send_to_rekordbox_v1 -v
"""
from __future__ import annotations

import gc
import json
import shutil
import sys
import tempfile
import time
import unittest
import warnings
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from pyrekordbox.db6 import tables  # noqa: E402
    from pyrekordbox.db6.database import Rekordbox6Database  # noqa: E402
    from pyrekordbox.db6.tables import DateTime as _PyrekordboxDateTime  # noqa: E402

    import send_to_rekordbox_v1 as s2r  # noqa: E402
    import rekordbox_sync as sync  # noqa: E402
    from src.track_registry import TrackRegistry  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


def _default_for(col):
    if isinstance(col.type, _PyrekordboxDateTime):
        return datetime.now(timezone.utc)
    try:
        pt = col.type.python_type
    except NotImplementedError:
        return None
    if pt is bool:
        return False
    if pt is int:
        return 0
    if pt is float:
        return 0.0
    if pt is str:
        return ""
    if pt is date:
        return date.today()
    if pt is datetime:
        return datetime.now(timezone.utc)
    return None


def make_row(cls, **overrides):
    kwargs = {}
    for c in cls.__table__.columns:
        if c.primary_key or c.nullable or c.default is not None or c.server_default is not None:
            continue
        kwargs[c.name] = _default_for(c)
    kwargs.update(overrides)
    return cls.create(**kwargs)


def _remove_test_folder(path: Path) -> None:
    for _ in range(20):
        gc.collect()
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(0.1)
    warnings.warn(f"could not delete test folder {path}", ResourceWarning, stacklevel=2)


class SendToRekordboxTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pha_send_to_rekordbox_test_"))
        self.addCleanup(_remove_test_folder, self.tmp)
        self.db_path = self.tmp / "test_master.db"
        self.assertNotEqual(self.db_path, sync.DB, "test must never point at the real master.db")
        self.registry_path = self.tmp / "track_registry.json"
        self.library = self.tmp / "library"
        self.library.mkdir()
        self.db_path.touch()

        # pyrekordbox's own add_content()/create_playlist()/add_to_playlist() only fill a SUBSET of their table's
        # columns (left unset, relying on the real master.db's own looser/legacy column constraints) - a fresh
        # schema built from today's table metadata enforces NOT NULL more strictly than a real, years-evolved
        # master.db does. Relaxed test-side only (and ONLY for columns those three methods - or this file's own
        # make_row(..., AnalysisDataPath=None) overrides - leave unset), never the production schema. make_row()'s
        # own NOT-NULL-aware defaulting for every OTHER column, elsewhere in this file, depends on the rest of the
        # schema's nullability staying accurate.
        _CONTENT_FILLED = {"ID", "UUID", "ContentLink", "DateCreated", "DeviceID", "FileNameL", "FileSize", "FileType",
                           "FolderPath", "HotCueAutoLoad", "MasterDBID", "MasterSongID", "StockDate", "rb_file_id",
                           "Rating", "ColorID", "Title", "created_at", "updated_at"}
        for col in tables.DjmdContent.__table__.columns:
            if col.name not in _CONTENT_FILLED:
                col.nullable = True
        _PLAYLIST_FILLED = {"ID", "Seq", "Name", "Attribute", "ParentID", "UUID", "created_at", "updated_at"}
        for col in tables.DjmdPlaylist.__table__.columns:
            if col.name not in _PLAYLIST_FILLED:
                col.nullable = True
        _SONGPLAYLIST_FILLED = {"ID", "PlaylistID", "ContentID", "TrackNo", "UUID", "created_at", "updated_at"}
        for col in tables.DjmdSongPlaylist.__table__.columns:
            if col.name not in _SONGPLAYLIST_FILLED:
                col.nullable = True
        # add_artist() (2026-10-07, Joggen title/artist fix) leaves SearchStr/usn/rb_local_usn unset too.
        _ARTIST_FILLED = {"ID", "Name", "UUID", "created_at", "updated_at"}
        for col in tables.DjmdArtist.__table__.columns:
            if col.name not in _ARTIST_FILLED:
                col.nullable = True

        seed_db = Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)
        tables.Base.metadata.create_all(seed_db.engine)
        _now = datetime.now(timezone.utc)
        seed_db.add(make_row(tables.AgentRegistry, registry_id="localUpdateCount", int_1=0, created_at=_now, updated_at=_now))
        # add_content() needs these two seed rows (a real master.db already has them) - a fresh synthetic schema does not.
        seed_db.add(make_row(tables.DjmdMenuItems, ID="track-menu", Name="TRACK"))
        seed_db.add(make_row(tables.DjmdDevice, ID="dev-1"))
        # A folder to send into, matching the real "Todo" folder this feature targets.
        seed_db.add(make_row(tables.DjmdPlaylist, ID="folder-1", Name="Todo", Attribute=1, ParentID="root", SmartList="0"))
        seed_db.session.commit()
        sync._release_db(seed_db)

        self._rekordbox_open = False
        self._orig_db_modules = sync._db_modules

        # send_to_rekordbox_v1.py opens the real DB with the default (encrypted) unlock behavior; this from-scratch
        # schema is a plain unencrypted SQLite file, so every construction through here forces unlock=False - same
        # reasoning as test_delete_track_v1.py's own _TEST_UNLOCK_FALSE guard, just applied at the fake-ctor level
        # instead of inside the production script (which has no test-mode flag of its own).
        def _unlocked_ctor(*a, **kw):
            kw.setdefault("unlock", False)
            return Rekordbox6Database(*a, **kw)

        def fake_db_modules():
            return _unlocked_ctor, tables, (lambda: 12345 if self._rekordbox_open else 0)

        sync._db_modules = fake_db_modules
        self.addCleanup(setattr, sync, "_db_modules", self._orig_db_modules)

    def _write_audio(self, name="track.wav"):
        p = self.library / name
        p.write_bytes(b"fake audio")
        return p

    def _write_wav_with_tags(self, name, title=None, artist=None):
        """A minimal, real RIFF/WAVE file (fmt + data + an optional LIST/INFO chunk with INAM/IART) - exercises
        wav_info_tags.read_wav_info_tags for real, unlike _write_audio's plain non-WAV bytes."""
        def subchunk(cid, text):
            body = text.encode("utf-8") + b"\x00"
            if len(body) % 2:
                body += b"\x00"
            return cid.encode("ascii") + len(body).to_bytes(4, "little") + body

        fmt = b"fmt " + (16).to_bytes(4, "little") + (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + \
            (44100).to_bytes(4, "little") + (88200).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
        data = b"data" + (4).to_bytes(4, "little") + b"\x00\x00\x00\x00"
        chunks = fmt + data
        if title is not None or artist is not None:
            info_body = b"INFO"
            if title is not None:
                info_body += subchunk("INAM", title)
            if artist is not None:
                info_body += subchunk("IART", artist)
            chunks += b"LIST" + len(info_body).to_bytes(4, "little") + info_body
        riff_size = 4 + len(chunks)
        wav = b"RIFF" + riff_size.to_bytes(4, "little") + b"WAVE" + chunks
        p = self.library / name
        p.write_bytes(wav)
        return p

    def _import_entry(self, audio_path, rating=3, color="green", playlist_name=None, rekordbox_status=None):
        registry = TrackRegistry.load(self.registry_path)
        entry, _ = registry.register_import(source_platform="bandcamp", ingest_method="bandcamp_import",
                                            source_url=f"https://x.bandcamp.com/track/{audio_path.name}",
                                            current_audio_path=str(audio_path), title=audio_path.stem, artist="A",
                                            rating=rating, color=color, playlist_name=playlist_name)
        if rekordbox_status is not None:
            registry.set_discover_rekordbox_status(entry.registry_track_id, rekordbox_status)
        return entry.registry_track_id

    def _db(self):
        return Rekordbox6Database(path=self.db_path, db_dir=self.tmp, unlock=False)

    # ---------------------------------------------------------------- resolve() validation (read-only)
    def test_rejects_an_entry_with_no_rating(self):
        audio = self._write_audio()
        registry = TrackRegistry.load(self.registry_path)
        entry, _ = registry.register_import(source_platform="bandcamp", ingest_method="bandcamp_import", source_url="u", current_audio_path=str(audio))
        with self.assertRaisesRegex(s2r.SendError, "sin rating"):
            s2r.main(["--registry-track-ids", entry.registry_track_id, "--db-path", str(self.db_path),
                     "--registry-path", str(self.registry_path)])

    def test_rejects_an_unknown_registry_track_id(self):
        with self.assertRaisesRegex(s2r.SendError, "no existe en el Registro"):
            s2r.main(["--registry-track-ids", "nope", "--db-path", str(self.db_path),
                     "--registry-path", str(self.registry_path)])

    def test_rejects_an_entry_already_past_imported_status(self):
        audio = self._write_audio()
        rid = self._import_entry(audio, rekordbox_status="sent_pending_analysis")
        with self.assertRaisesRegex(s2r.SendError, "no 'imported'"):
            s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path),
                     "--registry-path", str(self.registry_path)])

    def _dry_run(self, rid):
        import contextlib
        import io

        class _FakeStdout(io.StringIO):
            def reconfigure(self, **kwargs):  # main() calls sys.stdout.reconfigure(encoding="utf-8") - StringIO has no such method
                pass

        buf = _FakeStdout()
        with contextlib.redirect_stdout(buf):
            code = s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path), "--registry-path", str(self.registry_path)])
        self.assertEqual(code, 0)
        return json.loads(buf.getvalue())

    def test_a_track_left_for_later_goes_to_no_playlist(self):
        rid = self._import_entry(self._write_audio(), playlist_name=None)
        self.assertIsNone(self._dry_run(rid)["actions"][0]["playlist"])

    def test_rejects_a_destination_inside_a_folder_that_does_not_exist(self):
        rid = self._import_entry(self._write_audio(), playlist_name="No Existe > X")
        with self.assertRaisesRegex(s2r.SendError, "no existe en Rekordbox"):
            self._dry_run(rid)

    def test_rejects_a_destination_that_two_playlists_share(self):
        rid = self._import_entry(self._write_audio(), playlist_name="Doble")
        db = self._db()
        try:
            for pid in ("d1", "d2"):
                db.add(make_row(tables.DjmdPlaylist, ID=pid, Name="Doble", Attribute=0, ParentID="root", SmartList="0"))
            db.session.commit()
        finally:
            sync._release_db(db)
        with self.assertRaisesRegex(s2r.SendError, "más de una playlist"):
            self._dry_run(rid)

    def test_rejects_a_destination_in_loops_which_only_pha_fills(self):
        db = self._db()
        try:
            db.add(make_row(tables.DjmdPlaylist, ID="loops", Name="Loops", Attribute=1, ParentID="root", SmartList="0"))
            db.add(make_row(tables.DjmdPlaylist, ID="naranja", Name="Naranja", Attribute=0, ParentID="loops", SmartList="0"))
            db.session.commit()
        finally:
            sync._release_db(db)
        for n, destination in enumerate(("Loops > Naranja", "Loops > Nueva")):
            rid = self._import_entry(self._write_audio(f"l{n}.wav"), playlist_name=destination)
            with self.assertRaisesRegex(s2r.SendError, "Loops"):
                self._dry_run(rid)

    def test_apply_appends_at_the_end_of_the_chosen_playlist(self):
        db = self._db()
        try:
            db.add(make_row(tables.DjmdPlaylist, ID="warm", Name="Warm", Attribute=0, ParentID="folder-1", SmartList="0"))
            db.add(make_row(tables.DjmdContent, ID="700", FolderPath="C:/old.wav"))
            db.add(make_row(tables.DjmdSongPlaylist, ID="sp-1", PlaylistID="warm", ContentID="700", TrackNo=1))
            db.add(make_row(tables.DjmdContent, ID="701", FolderPath="C:/older.wav"))
            db.add(make_row(tables.DjmdSongPlaylist, ID="sp-2", PlaylistID="warm", ContentID="701", TrackNo=5))  # a gap
            db.session.commit()
        finally:
            sync._release_db(db)
        rid = self._import_entry(self._write_audio(), playlist_name="Todo > Warm")
        code = s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path), "--registry-path", str(self.registry_path), "--apply"])
        self.assertEqual(code, 0)
        content_id = TrackRegistry.load(self.registry_path).get_track(rid).rekordbox.content_id
        db = self._db()
        try:
            songs = sorted(db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID="warm").all(), key=lambda x: int(x.TrackNo))
            self.assertEqual([(x.ContentID, int(x.TrackNo)) for x in songs], [("700", 1), ("701", 5), (content_id, 6)])
        finally:
            sync._release_db(db)

    def test_apply_without_destination_adds_the_track_to_no_playlist(self):
        rid = self._import_entry(self._write_audio(), playlist_name=None)
        code = s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path), "--registry-path", str(self.registry_path), "--apply"])
        self.assertEqual(code, 0)
        db = self._db()
        try:
            self.assertEqual(db.session.query(tables.DjmdContent).count(), 1)
            self.assertEqual(db.session.query(tables.DjmdSongPlaylist).count(), 0)
            self.assertEqual(db.session.query(tables.DjmdPlaylist).filter_by(Attribute=0).count(), 0)
        finally:
            sync._release_db(db)

    def test_rejects_a_path_already_present_in_master_db_normalized(self):
        audio = self._write_audio("Track A.wav")
        rid = self._import_entry(audio, playlist_name="X")
        db = self._db()
        try:
            db.add(make_row(tables.DjmdContent, ID="900", FolderPath=str(audio).replace("\\", "/").upper()))
            db.session.commit()
        finally:
            sync._release_db(db)
        with self.assertRaisesRegex(s2r.SendError, "ya existe en Rekordbox"):
            s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path),
                     "--registry-path", str(self.registry_path)])

    # ---------------------------------------------------------------- real write path (--apply)
    def test_apply_creates_content_and_playlist_and_advances_the_registry(self):
        audio = self._write_audio()
        rid = self._import_entry(audio, rating=4, color="green", playlist_name="Todo > PHA Batch Test")
        code = s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path),
                         "--registry-path", str(self.registry_path), "--apply"])
        self.assertEqual(code, 0)

        db = self._db()
        try:
            content = db.session.query(tables.DjmdContent).filter_by(FolderPath=str(audio)).one()
            self.assertEqual(content.Rating, 4)
            self.assertEqual(content.ColorID, "5")  # string, not int - the hard-won lesson
            pl = db.session.query(tables.DjmdPlaylist).filter_by(Name="PHA Batch Test", Attribute=0).one()
            self.assertEqual(pl.ParentID, "folder-1")  # created INSIDE "Todo", never root
            songs = db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID=pl.ID).all()
            self.assertEqual([sg.ContentID for sg in songs], [content.ID])
        finally:
            sync._release_db(db)

        entry = TrackRegistry.load(self.registry_path).get_track(rid)
        self.assertEqual(entry.discover_classification.rekordbox_status, "sent_pending_analysis")
        self.assertEqual(entry.rekordbox.content_id, content.ID)
        self.assertEqual(entry.rekordbox.imported_status, "IMPORTED")

    def test_apply_reuses_an_existing_playlist_in_the_same_folder_instead_of_duplicating_it(self):
        audio = self._write_audio()
        rid = self._import_entry(audio, playlist_name="Todo > Existing List")
        db = self._db()
        try:
            db.add(make_row(tables.DjmdPlaylist, ID="existing-pl", Name="Existing List", Attribute=0, ParentID="folder-1", SmartList="0"))
            db.session.commit()
        finally:
            sync._release_db(db)

        code = s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path),
                         "--registry-path", str(self.registry_path), "--apply"])
        self.assertEqual(code, 0)
        db = self._db()
        try:
            playlists = db.session.query(tables.DjmdPlaylist).filter_by(Name="Existing List").all()
            self.assertEqual(len(playlists), 1)  # never duplicated
            songs = db.session.query(tables.DjmdSongPlaylist).filter_by(PlaylistID="existing-pl").all()
            self.assertEqual(len(songs), 1)
        finally:
            sync._release_db(db)

    def test_blocked_while_rekordbox_is_open(self):
        audio = self._write_audio()
        rid = self._import_entry(audio, playlist_name="X")
        self._rekordbox_open = True
        before = sync.sha256(self.db_path)
        with self.assertRaisesRegex(s2r.SendError, "BLOCKED_REKORDBOX_OPEN"):
            s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path),
                     "--registry-path", str(self.registry_path), "--apply"])
        self.assertEqual(sync.sha256(self.db_path), before)

    def test_all_or_nothing_a_failing_readback_rolls_back_the_whole_batch(self):
        audio1 = self._write_audio("one.wav")
        audio2 = self._write_audio("two.wav")
        rid1 = self._import_entry(audio1, rating=3, color="green", playlist_name="Batch")
        rid2 = self._import_entry(audio2, rating=3, color="green", playlist_name="Batch")
        before = sync.sha256(self.db_path)

        original = s2r._readback_one
        calls = {"n": 0}

        def flaky_readback(session, tables_, db, content_id, playlist_id, action):
            calls["n"] += 1
            if calls["n"] == 2:
                return False  # the second track in the batch "fails" its own readback
            return original(session, tables_, db, content_id, playlist_id, action)

        s2r._readback_one = flaky_readback
        try:
            with self.assertRaisesRegex(s2r.SendError, "ABORT_PRE_COMMIT_READBACK_FAILED"):
                s2r.main(["--registry-track-ids", rid1, rid2, "--db-path", str(self.db_path),
                         "--registry-path", str(self.registry_path), "--apply"])
        finally:
            s2r._readback_one = original

        self.assertEqual(sync.sha256(self.db_path), before)  # nothing committed, not even the first track
        db = self._db()
        try:
            self.assertEqual(db.session.query(tables.DjmdContent).count(), 0)
        finally:
            sync._release_db(db)
        for rid in (rid1, rid2):
            entry = TrackRegistry.load(self.registry_path).get_track(rid)
            self.assertEqual(entry.discover_classification.rekordbox_status, "imported")  # untouched

    # ---------------------------------------------------------------- --check-analyzed (read-only on master.db)
    def test_check_analyzed_advances_once_bpm_and_a_grid_are_present(self):
        audio = self._write_audio()
        rid = self._import_entry(audio, playlist_name="X", rekordbox_status="sent_pending_analysis")
        registry = TrackRegistry.load(self.registry_path)
        registry.update_rekordbox_identity(rid, content_id="500")
        db = self._db()
        try:
            db.add(make_row(tables.DjmdContent, ID="500", FolderPath=str(audio), BPM=12000, AnalysisDataPath="/x/ANLZ0000.DAT"))
            db.session.commit()
        finally:
            sync._release_db(db)

        original_load_grid = sync.load_grid
        sync.load_grid = lambda track: ([{"beat_index": 0}], None)
        try:
            out = s2r.cmd_check_analyzed(self.registry_path, self.db_path)
        finally:
            sync.load_grid = original_load_grid

        self.assertEqual(len(out["advanced_to_analyzed"]), 1)
        self.assertEqual(out["advanced_to_analyzed"][0]["registry_track_id"], rid)
        self.assertEqual(out["rekordboxOpen"], False)
        self.assertEqual(out["available"], True)
        entry = TrackRegistry.load(self.registry_path).get_track(rid)
        self.assertEqual(entry.discover_classification.rekordbox_status, "analyzed")

    def test_check_analyzed_leaves_an_unanalyzed_track_pending(self):
        audio = self._write_audio()
        rid = self._import_entry(audio, playlist_name="X", rekordbox_status="sent_pending_analysis")
        registry = TrackRegistry.load(self.registry_path)
        registry.update_rekordbox_identity(rid, content_id="501")
        db = self._db()
        try:
            db.add(make_row(tables.DjmdContent, ID="501", FolderPath=str(audio), BPM=None, AnalysisDataPath=None))
            db.session.commit()
        finally:
            sync._release_db(db)

        out = s2r.cmd_check_analyzed(self.registry_path, self.db_path)
        self.assertEqual(out["advanced_to_analyzed"], [])
        self.assertEqual(len(out["still_pending"]), 1)
        entry = TrackRegistry.load(self.registry_path).get_track(rid)
        self.assertEqual(entry.discover_classification.rekordbox_status, "sent_pending_analysis")  # unchanged

    def test_check_analyzed_reports_rekordbox_open_without_failing_or_touching_the_db(self):
        """2026-10-07 (automatic status refresh): same 'needs Rekordbox closed' convention as review_api.py's
        cmd_unanalyzed_tracks/cmd_playlists - reports back instead of raising, and never even opens master.db."""
        audio = self._write_audio()
        rid = self._import_entry(audio, playlist_name="X", rekordbox_status="sent_pending_analysis")
        registry = TrackRegistry.load(self.registry_path)
        registry.update_rekordbox_identity(rid, content_id="502")
        before = sync.sha256(self.db_path)

        self._rekordbox_open = True
        out = s2r.cmd_check_analyzed(self.registry_path, self.db_path)

        self.assertEqual(out, {"ok": True, "rekordboxOpen": True, "available": False, "checked": 0, "advanced_to_analyzed": [], "still_pending": []})
        self.assertEqual(sync.sha256(self.db_path), before)  # never touched
        entry = TrackRegistry.load(self.registry_path).get_track(rid)
        self.assertEqual(entry.discover_classification.rekordbox_status, "sent_pending_analysis")  # unchanged

    # ---------------------------------------------------------------- title/artist sourcing (2026-10-07, Joggen fix)
    def test_apply_uses_the_wavs_own_tags_not_the_possibly_stale_registry_title(self):
        """The registry's metadata.title/artist can predate a title-cleanup fix (Joggen's real case) - the send
        step must prefer the WAV's own IART/INAM tags over whatever the registry happens to say."""
        audio = self._write_wav_with_tags("Agustin Buttini - Joggen.wav", title="Joggen", artist="Agustin Buttini")
        registry = TrackRegistry.load(self.registry_path)
        entry, _ = registry.register_import(source_platform="bandcamp", ingest_method="bandcamp_import",
                                            source_url="https://x.bandcamp.com/track/joggen",
                                            current_audio_path=str(audio),
                                            title="Agustin Buttini - Joggen", artist="Agustin Buttini",  # stale, pre-strip-fix shape
                                            rating=5, color="orange", playlist_name="Nuevos")
        rid = entry.registry_track_id
        code = s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path),
                         "--registry-path", str(self.registry_path), "--apply"])
        self.assertEqual(code, 0)
        db = self._db()
        try:
            content = db.session.query(tables.DjmdContent).one()
            self.assertEqual(content.Title, "Joggen")  # from the WAV tag, not "Agustin Buttini - Joggen"
            artist_row = db.session.query(tables.DjmdArtist).filter_by(ID=content.ArtistID).one()
            self.assertEqual(artist_row.Name, "Agustin Buttini")
        finally:
            sync._release_db(db)

    def test_apply_falls_back_to_the_stripped_registry_title_when_the_wav_has_no_tags(self):
        """register_import() itself now strips the artist prefix (defense in depth), so a NEW import can no
        longer produce this stale shape - this simulates an entry registered BEFORE that existed (Joggen's real
        entry), by writing the prefixed title directly into the registry file after a normal import."""
        audio = self._write_audio("no_tags.wav")  # plain bytes, not a real WAV - no IART/INAM to read
        rid = self._import_entry(audio, playlist_name="X")
        doc = json.loads(self.registry_path.read_text(encoding="utf-8"))
        doc["tracks"][rid]["metadata"]["title"] = "A - track"
        self.registry_path.write_text(json.dumps(doc), encoding="utf-8")
        code = s2r.main(["--registry-track-ids", rid, "--db-path", str(self.db_path),
                         "--registry-path", str(self.registry_path), "--apply"])
        self.assertEqual(code, 0)
        db = self._db()
        try:
            content = db.session.query(tables.DjmdContent).one()
            self.assertEqual(content.Title, "track")  # "A - track" stripped down to "track" (artist is "A")
        finally:
            sync._release_db(db)

    def test_apply_reuses_one_artist_row_across_a_batch_instead_of_duplicating_it(self):
        audio1 = self._write_wav_with_tags("one.wav", title="One", artist="Shared Artist")
        audio2 = self._write_wav_with_tags("two.wav", title="Two", artist="Shared Artist")
        rid1 = self._import_entry(audio1, playlist_name="Batch")
        rid2 = self._import_entry(audio2, playlist_name="Batch")
        code = s2r.main(["--registry-track-ids", rid1, rid2, "--db-path", str(self.db_path),
                         "--registry-path", str(self.registry_path), "--apply"])
        self.assertEqual(code, 0)
        db = self._db()
        try:
            artists = db.session.query(tables.DjmdArtist).filter_by(Name="Shared Artist").all()
            self.assertEqual(len(artists), 1)  # never duplicated within the same batch
            contents = db.session.query(tables.DjmdContent).all()
            self.assertEqual({c.ArtistID for c in contents}, {artists[0].ID})
        finally:
            sync._release_db(db)


class RealTagTests(unittest.TestCase):
    """2026-12-09: a WAV tagged IART="undefined" became an artist named "undefined" in the real master.db. What a program makes of a
    MISSING value is never an artist or a title."""

    def test_undefined_and_null_are_not_tags(self):
        for v in (None, "", "  ", "undefined", "null", 5):
            self.assertIsNone(s2r._real_tag(v), repr(v))

    def test_a_real_tag_is_kept_trimmed(self):
        self.assertEqual(s2r._real_tag("  Guy J "), "Guy J")
        self.assertEqual(s2r._real_tag("Undefined Soul"), "Undefined Soul")  # only the whole text counts


if __name__ == "__main__":
    unittest.main()
