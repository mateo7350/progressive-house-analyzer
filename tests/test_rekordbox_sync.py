import json
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_readers"))

# The sync script itself imports src.rekordbox_db6_readonly, which imports
# pyrekordbox at module level - only installed in .venv-rekordbox-audit,
# not the main .venv the rest of this test suite runs under. Guard the
# import so `python -m unittest discover -s tests` under the main .venv
# skips this whole file cleanly (same pattern as this suite's one
# pre-existing skip) instead of erroring the entire run; under
# .venv-rekordbox-audit, PYREKORDBOX_AVAILABLE is True and every test here
# actually executes.
try:
    import sync_track_registry_rekordbox_facts_v1 as sync_mod

    PYREKORDBOX_AVAILABLE = True
except ImportError:
    PYREKORDBOX_AVAILABLE = False

from src.track_registry import TrackRegistry  # noqa: E402


def _register_villa(registry: TrackRegistry) -> str:
    entry = registry.register_track(
        source_platform="bandcamp",
        ingest_method="bandcamp_import",
        current_audio_path="C:/DJ Library/BandCamp/Ivo Franza - Villa La Angostura.wav",
        source_url="https://barmelodia.bandcamp.com/track/villa-la-angostura-3",
    )
    registry.update_analysis_state(entry.registry_track_id, status="READY", track_id="754bff2c192b1136")
    return entry.registry_track_id


@dataclass
class FakeDb:
    session: object = None


class FakeSession:
    """Minimal stand-in for the SQLAlchemy session read_analysis_data_path
    queries - only implements what that one query path needs."""

    def __init__(self, analysis_data_path_by_content_id: dict):
        self._map = analysis_data_path_by_content_id

    def query(self, _table):
        return self

    def filter_by(self, **kwargs):
        self._content_id = kwargs.get("ID")
        return self

    def all(self):
        path = self._map.get(self._content_id)
        if path is None:
            return []
        row = type("Row", (), {"AnalysisDataPath": path})()
        return [row]


class FakeReader:
    """Duck-typed stand-in for an already-open RekordboxDb6ReadOnly - only
    implements resolve_track() + .db.session, exactly what
    sync_one_with_reader touches. No real pyrekordbox/master.db anywhere."""

    def __init__(self, match_result: dict, analysis_data_path_by_content_id: Optional[dict] = None):
        self._match_result = match_result
        self.db = FakeDb(session=FakeSession(analysis_data_path_by_content_id or {}))

    def resolve_track(self, _folder_path):
        return self._match_result


@unittest.skipUnless(PYREKORDBOX_AVAILABLE, "requires .venv-rekordbox-audit (pyrekordbox)")
class RekordboxSyncTestCase(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        self.registry_path = Path(self._tmpdir.name) / "track_registry.json"

    def _fresh_registry(self) -> TrackRegistry:
        return TrackRegistry.load(self.registry_path)


# 1. exact path match
class ExactPathMatchTests(RekordboxSyncTestCase):
    def test_match_ok_marks_imported_with_content_id(self):
        registry = self._fresh_registry()
        rid = _register_villa(registry)
        reader = FakeReader({"status": "MATCH_OK", "folder_path": "C:/DJ Library/BandCamp/Ivo Franza - Villa La Angostura.wav", "content_id": "999", "match_count": 1})

        result = sync_mod.sync_one_with_reader(registry, rid, reader)

        self.assertEqual(result["matchStatus"], "MATCH_OK")
        entry = registry.get_track(rid)
        self.assertEqual(entry.rekordbox.imported_status.value, "IMPORTED")
        self.assertEqual(entry.rekordbox.content_id, "999")
        self.assertIsNotNone(entry.rekordbox.last_verified_at)


# 2. no match
class NoMatchTests(RekordboxSyncTestCase):
    def test_not_found_marks_not_imported_and_nulls_content_id(self):
        registry = self._fresh_registry()
        rid = _register_villa(registry)
        registry.update_rekordbox_identity(rid, imported_status="IMPORTED", content_id="stale-123")

        reader = FakeReader({"status": "MATCH_NOT_FOUND", "folder_path": "C:/x.wav", "match_count": 0})
        sync_mod.sync_one_with_reader(registry, rid, reader)

        entry = registry.get_track(rid)
        self.assertEqual(entry.rekordbox.imported_status.value, "NOT_IMPORTED")
        self.assertIsNone(entry.rekordbox.content_id, "a confirmed non-match must null a stale cached content_id")


# 3. cached contentId refresh
class CachedContentIdRefreshTests(RekordboxSyncTestCase):
    def test_match_ok_overwrites_a_previously_cached_content_id(self):
        registry = self._fresh_registry()
        rid = _register_villa(registry)
        registry.update_rekordbox_identity(rid, imported_status="IMPORTED", content_id="old-111")

        reader = FakeReader({"status": "MATCH_OK", "folder_path": "C:/x.wav", "content_id": "new-222", "match_count": 1})
        sync_mod.sync_one_with_reader(registry, rid, reader)

        self.assertEqual(registry.get_track(rid).rekordbox.content_id, "new-222")


# 4. ambiguous match
class AmbiguousMatchTests(RekordboxSyncTestCase):
    def test_ambiguous_marks_unknown_and_never_guesses_or_nulls_existing_content_id(self):
        registry = self._fresh_registry()
        rid = _register_villa(registry)
        registry.update_rekordbox_identity(rid, imported_status="IMPORTED", content_id="kept-1")

        reader = FakeReader({"status": "MATCH_AMBIGUOUS", "folder_path": "C:/x.wav", "match_count": 3})
        result = sync_mod.sync_one_with_reader(registry, rid, reader)

        self.assertEqual(result["matchStatus"], "MATCH_AMBIGUOUS")
        entry = registry.get_track(rid)
        self.assertEqual(entry.rekordbox.imported_status.value, "UNKNOWN")
        self.assertEqual(entry.rekordbox.content_id, "kept-1", "ambiguity must never null a previously-cached fact")


# 5. DB unavailable
class DbUnavailableTests(RekordboxSyncTestCase):
    def test_missing_master_db_preserves_existing_facts_and_reports_failure(self):
        registry = self._fresh_registry()
        rid = _register_villa(registry)
        registry.update_rekordbox_identity(rid, imported_status="IMPORTED", content_id="preserved-1")
        before = registry.get_track(rid).rekordbox.last_verified_at

        nonexistent_db = Path(self._tmpdir.name) / "does_not_exist.db"
        result = sync_mod.sync_registry_track(self.registry_path, rid, master_db=nonexistent_db)

        self.assertEqual(result["status"], "DB_UNAVAILABLE")
        entry = TrackRegistry.load(self.registry_path).get_track(rid)
        self.assertEqual(entry.rekordbox.content_id, "preserved-1")
        self.assertEqual(entry.rekordbox.imported_status.value, "IMPORTED")
        self.assertEqual(entry.rekordbox.last_verified_at, before, "a failed sync must not even bump lastVerifiedAt")


# 6. imported with ANLZ / 7. imported without ANLZ / 8. ANLZ exists but waveform unusable
class AnlzStatusTests(RekordboxSyncTestCase):
    def test_anlz_unresolvable_path_is_null_unknown(self):
        avail, usable = sync_mod.determine_anlz_status(None, Path(self._tmpdir.name))
        self.assertIsNone(avail)
        self.assertIsNone(usable)

    def test_anlz_file_missing_on_disk_is_false_false(self):
        avail, usable = sync_mod.determine_anlz_status("/missing/ANLZ0000.DAT", Path(self._tmpdir.name))
        self.assertEqual(avail, False)
        self.assertEqual(usable, False)

    def test_anlz_present_and_both_tags_resolve_is_usable(self):
        share = Path(self._tmpdir.name)
        ext_path = share / "ANLZ0000.EXT"
        ext_path.parent.mkdir(parents=True, exist_ok=True)
        ext_path.write_bytes(b"fake")
        (share / "ANLZ0000.2EX").write_bytes(b"fake")

        class FakeExtFile:
            def get_tag(self, name):
                return object()  # any non-None tag object

        avail, usable = sync_mod.determine_anlz_status("/ANLZ0000.DAT", share, parse_fn=lambda p: FakeExtFile())
        self.assertEqual(avail, True)
        self.assertEqual(usable, True, "both .EXT (PWV3/4/5) and .2EX (PWV6/7) tags present -> usable")

    def test_anlz_ext_ok_but_2ex_missing_is_available_not_usable(self):
        share = Path(self._tmpdir.name)
        ext_path = share / "ANLZ0000.EXT"
        ext_path.parent.mkdir(parents=True, exist_ok=True)
        ext_path.write_bytes(b"fake")
        # Deliberately no .2EX file written.

        class FakeExtFile:
            def get_tag(self, name):
                return object()

        avail, usable = sync_mod.determine_anlz_status("/ANLZ0000.DAT", share, parse_fn=lambda p: FakeExtFile())
        self.assertEqual(avail, True)
        self.assertEqual(usable, False, "missing .2EX (PWV6/PWV7, 3-band data the real loader also requires) must not be usable")

    def test_anlz_present_but_required_tag_missing_is_available_not_usable(self):
        share = Path(self._tmpdir.name)
        ext_path = share / "ANLZ0000.EXT"
        ext_path.parent.mkdir(parents=True, exist_ok=True)
        ext_path.write_bytes(b"fake")

        class FakeExtFileMissingTag:
            def get_tag(self, name):
                return None if name == "PWV5" else object()

        avail, usable = sync_mod.determine_anlz_status("/ANLZ0000.DAT", share, parse_fn=lambda p: FakeExtFileMissingTag())
        self.assertEqual(avail, True)
        self.assertEqual(usable, False)

    def test_anlz_present_but_parse_raises_is_available_not_usable(self):
        share = Path(self._tmpdir.name)
        ext_path = share / "ANLZ0000.EXT"
        ext_path.parent.mkdir(parents=True, exist_ok=True)
        ext_path.write_bytes(b"fake")

        def _boom(_p):
            raise ValueError("corrupt ANLZ")

        avail, usable = sync_mod.determine_anlz_status("/ANLZ0000.DAT", share, parse_fn=_boom)
        self.assertEqual(avail, True)
        self.assertEqual(usable, False)

    def test_full_sync_wires_anlz_status_into_the_registry_entry(self):
        registry = self._fresh_registry()
        rid = _register_villa(registry)
        share = Path(self._tmpdir.name)
        ext_path = share / "PIONEER" / "USBANLZ" / "ANLZ0000.EXT"
        ext_path.parent.mkdir(parents=True, exist_ok=True)
        ext_path.write_bytes(b"fake")
        (share / "PIONEER" / "USBANLZ" / "ANLZ0000.2EX").write_bytes(b"fake")

        class FakeExtFile:
            def get_tag(self, name):
                return object()

        original_determine = sync_mod.determine_anlz_status
        sync_mod.determine_anlz_status = lambda path, sh, parse_fn=None: original_determine(
            path, share, parse_fn=lambda p: FakeExtFile()
        )
        try:
            reader = FakeReader(
                {"status": "MATCH_OK", "folder_path": "C:/x.wav", "content_id": "777", "match_count": 1},
                analysis_data_path_by_content_id={"777": "/PIONEER/USBANLZ/ANLZ0000.DAT"},
            )
            sync_mod.sync_one_with_reader(registry, rid, reader)
        finally:
            sync_mod.determine_anlz_status = original_determine

        entry = registry.get_track(rid)
        self.assertEqual(entry.rekordbox.anlz_available, True)
        self.assertEqual(entry.rekordbox.waveform_usable, True)


# 9. previous Registry state preserved on sync failure - covered by
# DbUnavailableTests above; duplicated narrowly here for a NOT_FOUND path
# that still succeeds in talking to Rekordbox (distinct from DB_UNAVAILABLE).
class PreservationOnPartialResultTests(RekordboxSyncTestCase):
    def test_analysis_and_ground_truth_fields_are_never_touched_by_a_rekordbox_sync(self):
        registry = self._fresh_registry()
        rid = _register_villa(registry)
        registry.refresh_ground_truth_status(rid, exists=True, boundary_count=5)
        before_gt = registry.get_track(rid).ground_truth.boundary_count
        before_analysis = registry.get_track(rid).analysis.status

        reader = FakeReader({"status": "MATCH_OK", "folder_path": "C:/x.wav", "content_id": "1", "match_count": 1})
        sync_mod.sync_one_with_reader(registry, rid, reader)

        entry = registry.get_track(rid)
        self.assertEqual(entry.ground_truth.boundary_count, before_gt)
        self.assertEqual(entry.analysis.status.value, before_analysis.value)


# 10. eligibility derives correctly after sync
class EligibilityAfterSyncTests(RekordboxSyncTestCase):
    def test_game4_eligibility_reflects_synced_facts_without_a_stored_flag(self):
        registry = self._fresh_registry()
        rid = _register_villa(registry)  # analysis.status already READY
        self.assertEqual(registry.get_game4_eligible_tracks(), [])

        reader = FakeReader({"status": "MATCH_OK", "folder_path": "C:/x.wav", "content_id": "1", "match_count": 1})
        original_determine = sync_mod.determine_anlz_status
        sync_mod.determine_anlz_status = lambda *a, **k: (True, True)
        try:
            sync_mod.sync_one_with_reader(registry, rid, reader)
        finally:
            sync_mod.determine_anlz_status = original_determine

        eligible = registry.get_game4_eligible_tracks()
        self.assertEqual([e.registry_track_id for e in eligible], [rid])

        raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
        self.assertNotIn("game4_eligible", raw["tracks"][rid])


# 11. no writes attempted - enforce_read_only itself
class ReadOnlyEnforcementTests(RekordboxSyncTestCase):
    def test_enforce_read_only_blocks_write_methods(self):
        class FakeRealSession:
            def commit(self):
                pass

            def add(self, _obj):
                pass

        session = FakeRealSession()
        sync_mod.enforce_read_only(session)
        with self.assertRaises(RuntimeError):
            session.commit()
        with self.assertRaises(RuntimeError):
            session.add(object())


# 12. sync of one Registry track does not alter others
class SingleTrackScopeTests(RekordboxSyncTestCase):
    def test_syncing_one_track_never_touches_a_second_entry(self):
        registry = self._fresh_registry()
        rid_a = _register_villa(registry)
        rid_b = registry.register_track(
            source_platform="manual", ingest_method="manual_add", current_audio_path="C:/other/track.wav"
        ).registry_track_id
        registry.update_rekordbox_identity(rid_b, imported_status="NOT_IMPORTED")
        untouched_before = registry.get_track(rid_b).timestamps.updated_at

        reader = FakeReader({"status": "MATCH_OK", "folder_path": "C:/x.wav", "content_id": "1", "match_count": 1})
        sync_mod.sync_one_with_reader(registry, rid_a, reader)

        self.assertEqual(registry.get_track(rid_b).timestamps.updated_at, untouched_before)
        self.assertEqual(registry.get_track(rid_b).rekordbox.imported_status.value, "NOT_IMPORTED")


if __name__ == "__main__":
    unittest.main()
