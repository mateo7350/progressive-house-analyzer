"""scripts/product/register_rekordbox_track_v1.py (the library-backfill job's registration step) applies the one
identity rule: an audio file already in the registry - under any analysis id, with any slash/case spelling of its
path - is reused, never registered a second time, and the job is told that entry's real analysis id so it exports
the Trainer artifacts under it. The Rekordbox sync step is faked: no master.db is ever opened here."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.track_registry import TrackRegistry  # noqa: E402

_spec = importlib.util.spec_from_file_location("register_rekordbox_track_v1", ROOT / "scripts" / "product" / "register_rekordbox_track_v1.py")
reg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(reg)


class _FakeSync:
    def __init__(self):
        self.calls = []

    def sync_registry_track(self, registry_path, registry_track_id):
        self.calls.append(registry_track_id)
        return {"status": "MATCH_OK", "imported_status": "IMPORTED", "anlz_available": True, "waveform_usable": True}


class RegisterRekordboxTrackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "track_registry.json"
        self.sync = _FakeSync()
        patcher = mock.patch.object(reg, "_load_sync_module", return_value=self.sync)
        patcher.start()
        self.addCleanup(patcher.stop)

    def register(self, content_id, folder_path):
        return reg.register_one(self.path, content_id=content_id, folder_path=folder_path, title="T", artist="A",
                                path_exists=True, playlist_name="Groove")

    def test_new_track_is_created_under_its_content_id(self):
        report = self.register("111", "C:/Music/a.wav")
        self.assertEqual(report["action"], "CREATED")
        self.assertEqual(report["analysisTrackId"], "111")

    def test_an_already_registered_audio_file_is_reused_with_its_own_analysis_id(self):
        registry = TrackRegistry.load(self.path)
        existing = registry.register_track(source_platform="manual", ingest_method="manual_add",
                                           current_audio_path="C:\\MediaHuman\\Tanda\\Track.wav")
        registry.update_analysis_state(existing.registry_track_id, status="READY", track_id="f8dee397e5bba698")
        report = self.register("158519144", "C:/mediahuman/tanda/track.WAV")  # same file, other spelling
        self.assertEqual(report["action"], "ALREADY_REGISTERED")
        self.assertEqual(report["registryTrackId"], existing.registry_track_id)
        self.assertEqual(report["analysisTrackId"], "f8dee397e5bba698")  # export under the id the Trainer uses
        self.assertEqual(len(TrackRegistry.load(self.path).list_tracks()), 1)
        self.assertEqual(self.sync.calls, [existing.registry_track_id])

    def test_registering_the_same_content_id_twice_is_idempotent(self):
        first = self.register("222", "C:/Music/b.wav")
        second = self.register("222", "C:/Music/b.wav")
        self.assertEqual(second["action"], "ALREADY_REGISTERED")
        self.assertEqual(second["registryTrackId"], first["registryTrackId"])
        self.assertEqual(len(TrackRegistry.load(self.path).list_tracks()), 1)


if __name__ == "__main__":
    unittest.main()
