"""The plan of a newly analyzed track: one reader for voice evidence, and the single-track plan run."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

_had = os.environ.get("PHA_REAL_DATA_ACCESS")
import harm_plan_new_v1 as hpn  # noqa: E402  (a real entry point: it opts in to data/ - undone below)
if _had is None:
    os.environ.pop("PHA_REAL_DATA_ACCESS", None)
import vocal_questions as vq  # noqa: E402

FRAME = {"time_start": 0.0, "time_end": 1.0, "vocal_score": 0.5}


class NativeScoresTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = Path(self.tmp.name) / "old"
        self.new = Path(self.tmp.name) / "new"
        (self.old / "vocal").mkdir(parents=True)
        folder = self.new / "abc"
        folder.mkdir(parents=True)
        (folder / "summary.json").write_text(json.dumps({"audio_path": r"C:\Music\Song.wav"}), encoding="utf-8")
        (folder / "vocal_native.json").write_text(json.dumps({"ok": True, "native": [FRAME]}), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, sha, path):
        return vq.native_scores(sha, path, library=self.old, new_root=self.new)

    def test_a_new_track_is_found_by_its_audio_file(self):
        self.assertEqual(self.read(None, "c:/music/song.wav"), [FRAME])
        self.assertIsNone(self.read(None, "C:/Music/Other.wav"))

    def test_the_old_library_cache_wins(self):
        other = {**FRAME, "vocal_score": 0.9}
        (self.old / "vocal" / "sha1.json").write_text(json.dumps({"native": [other]}), encoding="utf-8")
        self.assertEqual(self.read("sha1", "C:/Music/Song.wav"), [other])

    def test_an_analysis_without_scores_is_no_evidence(self):
        (self.new / "abc" / "vocal_native.json").write_text(json.dumps({"ok": False, "native": []}), encoding="utf-8")
        vq._NATIVE_CACHE.clear()
        self.assertIsNone(self.read(None, "C:/Music/Song.wav"))


class ComputeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = Path(self.tmp.name)
        self.audio = self.cache / "a.wav"
        self.audio.write_bytes(b"x")
        self.known = [{"content_id": "1", "track": "A", "path": str(self.audio), "source": "new"}]
        self.records = set()

    def tearDown(self):
        self.tmp.cleanup()

    def run_compute(self, ids=("1",), voice=True, grid=True, ok=True, refresh=False):
        def recompute(cid):
            if ok:
                self.records.add(cid)
            return {"ok": ok, "stderr": "boom", "stdout": ""}
        return hpn.compute(list(ids), self.known, has_record=lambda c: c in self.records, has_voice=lambda p: voice,
                           export=lambda c: {"hasGrid": grid, "reason": None if grid else "NO_GRID"}, recompute=recompute,
                           cache_dir=self.cache, refresh=refresh)

    def index_ids(self):
        path = self.cache / "index.json"
        return [t["content_id"] for t in json.loads(path.read_text(encoding="utf-8"))["tracks"]] if path.is_file() else []

    def test_computes_and_adds_the_track_to_the_batch_index_once(self):
        hpn.upsert_index({"content_id": "1", "track": "old"}, self.cache)
        hpn.upsert_index({"content_id": "2", "track": "B"}, self.cache)
        out = self.run_compute()
        self.assertEqual(out["computed"], ["1"])
        self.assertEqual(sorted(self.index_ids()), ["1", "2"])

    def test_without_grid_it_waits_and_nothing_is_indexed(self):
        out = self.run_compute(grid=False)
        self.assertEqual(out["waiting"], [{"contentId": "1", "reason": "NO_GRID"}])
        self.assertEqual(self.index_ids(), [])

    def test_failures_are_named(self):
        self.assertEqual(self.run_compute(ok=False)["failed"], [{"contentId": "1", "reason": "boom"}])
        self.assertIn("voz", self.run_compute(voice=False)["failed"][0]["reason"])
        self.audio.unlink()
        self.assertIn("audio", self.run_compute()["failed"][0]["reason"])

    def test_a_track_with_a_record_or_unknown_is_left_alone(self):
        self.records.add("1")
        self.assertEqual(self.run_compute(ids=("1", "9"))["skipped"], ["1", "9"])


    def test_refresh_recalculates_a_stored_plan_without_asking_for_voice_evidence_again(self):
        self.records.add("1")
        out = self.run_compute(refresh=True, voice=False)
        self.assertEqual((out["computed"], out["skipped"]), (["1"], []))


class StaleTests(unittest.TestCase):
    def test_only_new_music_with_a_record_that_no_longer_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "a.wav"
            audio.write_bytes(b"x")
            known = [{"content_id": c, "path": str(audio)} for c in ("1", "2", "3", "4")]
            out = hpn.stale_ids(known, baseline={"1"}, has_record=lambda c: c != "4", is_stale=lambda c, p: c != "3")
            self.assertEqual(out, ["2"])  # 1: the library that already existed; 3: up to date; 4: no plan yet


class PendingTests(unittest.TestCase):
    def test_analysed_tracks_without_a_plan_record_whoever_added_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "a.wav"
            audio.write_bytes(b"x")
            known = [{"content_id": "1", "path": str(audio)}, {"content_id": "2", "path": str(audio)},
                     {"content_id": "1", "path": str(audio)}, {"content_id": None, "path": str(audio)},
                     {"content_id": "3", "path": str(Path(tmp) / "gone.wav")}, {"content_id": "4", "path": str(audio)}]
            self.assertEqual(hpn.pending_ids(known, has_record=lambda c: c == "2", has_voice=lambda p: True), ["1", "4"])
            self.assertEqual(hpn.pending_ids(known, has_record=lambda c: False, has_voice=lambda p: False), [])


if __name__ == "__main__":
    unittest.main()
