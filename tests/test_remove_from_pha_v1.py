"""Tests for scripts/rekordbox_writers/remove_from_pha_v1.py ("Quitar de PHA", 2026-10-14).

Every path here is a temp directory, never data/ - and critically, this module must NEVER import pyrekordbox or
open master.db (that's the whole point of "Quitar de PHA" vs "Eliminar track") - test_never_touches_rekordbox_*
below asserts that structurally, not just by absence of a mock.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import remove_from_pha_v1 as rfp  # noqa: E402
import track_libraries as tl  # noqa: E402
from src.track_registry import TrackRegistry  # noqa: E402


class RemoveFromPhaTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pha_remove_from_pha_test_"))
        self.addCleanup(self._cleanup)
        self.library = self.tmp / "library"
        self.library.mkdir()
        self.registry_path = self.tmp / "track_registry.json"
        self.decisions_dir = self.tmp / "review_decisions"
        self.answers_dir = self.tmp / "vocal_answers"
        self.melody_dir = self.tmp / "melody_answers"
        self.rhythm_dir = self.tmp / "rhythm_answers"
        self.libraries_path = self.tmp / "track_libraries.json"
        self.new_library_dir = self.tmp / "new_library_analysis"
        self.new_library_dir.mkdir()
        self._orig = {}
        import vocal_questions as vq
        for mod, name, value in ((vq, "MELODY_ANSWERS_DIR", self.melody_dir), (vq, "RHYTHM_ANSWERS_DIR", self.rhythm_dir)):
            self._orig[(mod, name)] = getattr(mod, name)
            setattr(mod, name, value)

    def _cleanup(self):
        for (mod, name), value in self._orig.items():
            setattr(mod, name, value)
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_audio(self, name="Track One.wav"):
        p = self.library / name
        p.write_bytes(b"fake audio")
        return p

    def _register(self, audio_path, track_id=None, content_id=None, rekordbox_status=None):
        registry = TrackRegistry.load(self.registry_path)
        entry = registry.register_track(source_platform="bandcamp", ingest_method="bandcamp_import", current_audio_path=str(audio_path))
        if track_id:
            registry.update_analysis_state(entry.registry_track_id, status="READY", track_id=track_id)
        if content_id:
            registry.update_rekordbox_identity(entry.registry_track_id, content_id=content_id, imported_status="IMPORTED")
        if rekordbox_status:
            registry.set_discover_rekordbox_status(entry.registry_track_id, rekordbox_status)
        return entry.registry_track_id

    def _call(self, fn, *a, **kw):
        kw.setdefault("registry_path", self.registry_path)
        return fn(*a, **kw)

    def preview(self, rid):
        return rfp.preview_remove(rid, registry_path=self.registry_path, decisions_dir=self.decisions_dir,
                                   answers_dir=self.answers_dir, new_library_dir=self.new_library_dir, libraries_path=self.libraries_path)

    def remove(self, rid, confirm=True):
        return rfp.remove_from_pha(rid, confirm=confirm, registry_path=self.registry_path, decisions_dir=self.decisions_dir,
                                    answers_dir=self.answers_dir, new_library_dir=self.new_library_dir, libraries_path=self.libraries_path)

    # ---------------------------------------------------------------- preview (read-only)
    def test_preview_unknown_registry_track_id(self):
        out = self.preview("nope")
        self.assertEqual((out["ok"], out["error"]), (False, "NOT_FOUND"))

    def test_preview_a_track_never_sent_to_rekordbox(self):
        audio = self._write_audio()
        rid = self._register(audio, track_id="trk1")
        out = self.preview(rid)
        self.assertTrue(out["ok"])
        self.assertIsNone(out["contentId"])
        self.assertFalse(out["stillInRekordbox"])
        self.assertTrue(out["audioFileExists"])

    def test_preview_a_track_already_in_rekordbox_flags_it(self):
        audio = self._write_audio()
        rid = self._register(audio, track_id="trk1", content_id="998877", rekordbox_status="sent_pending_analysis")
        out = self.preview(rid)
        self.assertTrue(out["stillInRekordbox"])
        self.assertEqual(out["rekordboxStatus"], "sent_pending_analysis")

    def test_preview_never_mutates_anything(self):
        audio = self._write_audio()
        rid = self._register(audio, track_id="trk1")
        before = self.registry_path.read_bytes()
        self.preview(rid)
        self.assertEqual(self.registry_path.read_bytes(), before)
        self.assertTrue(audio.is_file())  # never moved

    def test_preview_reports_existing_sidecars_and_library_assignment(self):
        audio = self._write_audio()
        rid = self._register(audio, track_id="trk1")
        self.decisions_dir.mkdir()
        self.answers_dir.mkdir()
        self.melody_dir.mkdir()
        self.rhythm_dir.mkdir()
        for d in (self.decisions_dir, self.answers_dir, self.melody_dir, self.rhythm_dir):
            (d / "pha_trk1.json").write_text("{}")
        lib = tl.create_library("Música actual", self.libraries_path)
        tl.assign([f"registry_{rid}"], lib["id"], self.libraries_path)
        out = self.preview(rid)
        self.assertTrue(out["hasDecision"] and out["hasVocalAnswers"] and out["hasMelodyAnswers"] and out["hasRhythmAnswers"])
        self.assertEqual(out["libraryName"], "Música actual")

    # ---------------------------------------------------------------- confirm gate
    def test_remove_without_confirm_raises_and_touches_nothing(self):
        audio = self._write_audio()
        rid = self._register(audio, track_id="trk1")
        with self.assertRaises(rfp.RemoveBlocked):
            self.remove(rid, confirm=False)
        self.assertTrue(audio.is_file())
        self.assertIn(rid, json.loads(self.registry_path.read_text())["tracks"])

    def test_remove_unknown_registry_track_id_raises(self):
        with self.assertRaises(rfp.RemoveBlocked):
            self.remove("nope")

    # ---------------------------------------------------------------- the real removal, full trace
    def test_remove_a_track_never_sent_to_rekordbox_leaves_no_trace(self):
        audio = self._write_audio("Groovejet.wav")
        pha_json = Path(f"{audio}.pha.json")
        pha_json.write_text("{}")
        rid = self._register(audio, track_id="trk1")
        track_dir = self.new_library_dir / "trk1"
        track_dir.mkdir()
        (track_dir / "memory_cue_projection.json").write_text("{}")
        self.decisions_dir.mkdir()
        self.answers_dir.mkdir()
        self.melody_dir.mkdir()
        self.rhythm_dir.mkdir()
        for d in (self.decisions_dir, self.answers_dir, self.melody_dir, self.rhythm_dir):
            (d / "pha_trk1.json").write_text("{}")
        lib = tl.create_library("Nuevos", self.libraries_path)
        tl.assign([f"registry_{rid}"], lib["id"], self.libraries_path)

        result = self.remove(rid)

        self.assertTrue(result["ok"])
        self.assertFalse(audio.is_file())
        self.assertTrue(Path(result["audio"]["movedTo"]).is_file())
        self.assertFalse(pha_json.is_file())
        self.assertTrue(Path(result["phaJson"]["movedTo"]).is_file())
        self.assertNotIn(rid, json.loads(self.registry_path.read_text())["tracks"])
        self.assertFalse((self.decisions_dir / "pha_trk1.json").exists())
        self.assertFalse((self.answers_dir / "pha_trk1.json").exists())
        self.assertFalse((self.melody_dir / "pha_trk1.json").exists())
        self.assertFalse((self.rhythm_dir / "pha_trk1.json").exists())
        self.assertNotIn(f"registry_{rid}", tl.load(self.libraries_path)["assignments"])
        self.assertFalse(track_dir.is_dir())

    def test_remove_a_track_already_in_rekordbox_still_cleans_up_pha_side_only(self):
        """The 'analyzed' / 'sent_pending_analysis' case: PHA stops tracking it, but this function has no code
        path that could touch Rekordbox at all - see test_never_touches_rekordbox_* below for the structural
        proof. This test just confirms the PHA-side cleanup still runs the same as the never-sent case."""
        audio = self._write_audio("Xfalls.wav")
        rid = self._register(audio, track_id="trk2", content_id="554433", rekordbox_status="analyzed")
        self.decisions_dir.mkdir()
        (self.decisions_dir / "554433.json").write_text("{}")  # keyed by ContentID now, not pha_<track_id>
        result = self.remove(rid)
        self.assertTrue(result["ok"])
        self.assertNotIn(rid, json.loads(self.registry_path.read_text())["tracks"])
        self.assertFalse((self.decisions_dir / "554433.json").exists())

    def test_remove_unassigns_a_library_assigned_under_the_content_id_key_too(self):
        """A track assigned to a library AFTER being matched in Rekordbox is keyed by its real ContentID (see
        track_libraries.migrate_to_content_id) - must be unassigned too, not just the registry_<id> form."""
        audio = self._write_audio()
        rid = self._register(audio, track_id="trk1", content_id="112233")
        lib = tl.create_library("Música actual", self.libraries_path)
        tl.assign(["112233"], lib["id"], self.libraries_path)
        result = self.remove(rid)
        self.assertTrue(result["libraryUnassigned"])
        self.assertNotIn("112233", tl.load(self.libraries_path)["assignments"])

    def test_remove_is_safe_to_retry_after_a_partial_previous_attempt(self):
        """Audio already moved, registry entry already gone (simulating a prior call that succeeded on those steps
        but the caller retries anyway) - must not raise on the missing file, must just report it as such."""
        audio = self._write_audio()
        rid = self._register(audio, track_id="trk1")
        self.remove(rid)
        # Second call: registry_track_id is gone now, so remove() itself refuses (NOT_FOUND) - the real "retry
        # safety" lives in move_to_eliminados's own missing-source handling, exercised directly here instead.
        result = rfp.move_to_eliminados(str(audio))
        self.assertEqual(result["error"], "AUDIO_FILE_NOT_FOUND")

    def test_remove_handles_a_track_with_no_analysis_track_id_at_all(self):
        """A registry entry that was never analyzed by PHA (NOT_ANALYZED) has no track_id - no pha_<track_id>
        sidecar keys to look for, no new_library_analysis folder to remove - must not crash on the Nones."""
        audio = self._write_audio()
        rid = self._register(audio)  # no track_id, no content_id
        result = self.remove(rid)
        self.assertTrue(result["ok"])
        self.assertFalse(result["analysisFolderRemoved"])
        self.assertEqual(result["sidecarsRemoved"], {"reviewDecisions": [], "vocalAnswers": [], "melodyAnswers": [], "rhythmAnswers": []})

    # ---------------------------------------------------------------- structural proof: never touches Rekordbox
    def test_module_source_never_imports_or_calls_into_rekordbox_db_access(self):
        """Checks actual code (import statements, function calls), not prose - this module's own docstring talks
        ABOUT pyrekordbox/master.db in plain English (explaining what it deliberately does NOT do), which would
        false-fail a dumb substring search. A real import or a call to one of the DB-opening helpers would not."""
        import re
        src = Path(rfp.__file__).read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"^\s*(import|from)\s+pyrekordbox\b", src, re.MULTILINE), "must never import pyrekordbox")
        for forbidden_call in ("Rekordbox6Database(", "_open_db(", "_db_modules(", "sqlcipher"):
            self.assertNotIn(forbidden_call, src, f"remove_from_pha_v1.py must never call {forbidden_call!r}")


if __name__ == "__main__":
    unittest.main()
