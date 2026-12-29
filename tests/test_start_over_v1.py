"""start_over_v1: empties PHA's own data after a verified copy, and puts it back. Everything here happens in a temporary folder."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import start_over_v1 as so  # noqa: E402

GONE = {
    "data/new_library_analysis/abc/memory_cue_projection.json": '{"status": "READY"}',
    "data/harm_plans/1.json": '{"plan": 1}',
    "data/human_decisions/1.json": "{}",
    "data/vocal_answers/x.json": "{}",
    "data/review_decisions/_forgotten.json": "{}",
    "data/section_drafts/1.json": "{}",
    "data/track_registry.json": '{"tracks": []}',
    "data/loop_playlists/decisions.json": "[]",
    "data/rekordbox_write_snapshots/_last_write.json": "{}",
    "output/loop_inputs_v1/inputs.json": "{}",
}
STAYS = {
    "data/section_hotcues_enabled": "",
    "data/harm_feature_cache/big.bin": "cache",
    "data/rekordbox_write_snapshots/1.json": '{"written": true}',
    "data/discover_discarded.json": "[]",
    "output/memory_cue_projection_v1/summary.json": "{}",
    "frontend/.env.local": "SECRET=1",
    "music/track.wav": "audio",
}
LOOPS = {"folder_id": "F", "playlists": {"0": "P0"}, "names": {"0": "Naranja"}, "written": {"0": ["1"]}, "written_at": "2026-12-01T10:00:00"}


class StartOverTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for rel, text in {**GONE, **STAYS, so.LOOP_STATE: json.dumps(LOOPS)}.items():
            self._write(rel, text)

    def _write(self, rel: str, text: str):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _everything(self) -> dict[str, str]:
        return {p.relative_to(self.root).as_posix(): p.read_text(encoding="utf-8") for p in self.root.rglob("*")
                if p.is_file() and f"data/{so.COPIES}/" not in p.relative_to(self.root).as_posix()}

    def _start(self):
        return so.start_over(so.CONFIRM_WORD, root=self.root)

    def test_without_the_word_nothing_happens(self):
        before = self._everything()
        for word in ("", "empezar ", "SI"):
            with self.assertRaisesRegex(so.StartOverError, "CONFIRM_REQUIRED"):
                so.start_over(word, root=self.root)
        self.assertEqual(self._everything(), before)
        self.assertFalse((self.root / "data" / so.COPIES).exists())

    def test_empties_the_lists_and_keeps_the_rest(self):
        done = self._start()
        now = self._everything()
        for rel in GONE:
            self.assertNotIn(rel, now)
        for rel, text in STAYS.items():
            self.assertEqual(now[rel], text, rel)
        copy = Path(done["copy"])
        for rel, text in GONE.items():
            self.assertEqual((copy / rel).read_text(encoding="utf-8"), text, rel)
        self.assertEqual((copy / "data/rekordbox_write_snapshots/1.json").read_text(encoding="utf-8"), '{"written": true}')
        self.assertFalse((copy / "frontend/.env.local").exists())
        self.assertTrue((copy / "LEEME.txt").is_file())
        self.assertEqual(so.status(self.root)["copy"], done["copy"])

    def test_the_loops_keep_their_ids_and_forget_what_was_written(self):
        self._start()
        state = json.loads((self.root / so.LOOP_STATE).read_text(encoding="utf-8"))
        self.assertEqual(state, {"folder_id": "F", "playlists": {"0": "P0"}, "names": {"0": "Naranja"}, "written": {},
                                 "written_at": None, "fresh": True})

    def test_something_running_refuses_and_leaves_the_queues_as_they_were(self):
        queue = json.dumps({"schemaVersion": 1, "paused": False, "items": [{"status": "running"}]})
        self._write(so.SEND_QUEUE, queue)
        before = self._everything()
        with self.assertRaisesRegex(so.StartOverError, "BUSY"):
            self._start()
        self.assertEqual(self._everything(), before)

    def test_a_calculation_holding_its_lock_refuses(self):
        self._write("data/.harm_batch_lock.json", json.dumps({"pid": os.getpid(), "started_at": 9_999_999_999}))
        with self.assertRaisesRegex(so.StartOverError, "BUSY"):
            self._start()
        self.assertTrue((self.root / "data/harm_plans/1.json").is_file())
        self.assertFalse((self.root / "data/.harm_write_lock.json").exists())  # the lock it did take is given back

    def test_what_was_waiting_is_counted_and_the_copy_holds_the_queue_as_it_was(self):
        queue = json.dumps({"schemaVersion": 1, "paused": False, "items": [{"status": "queued"}, {"status": "done"}]})
        self._write(so.ANALYSIS_QUEUE, queue)
        self.assertEqual(so.status(self.root)["waiting"], 1)
        done = self._start()
        self.assertFalse((self.root / so.ANALYSIS_QUEUE).exists())
        self.assertEqual((Path(done["copy"]) / so.ANALYSIS_QUEUE).read_text(encoding="utf-8"), queue)

    def test_a_copy_that_fails_empties_nothing(self):
        before = self._everything()
        with mock.patch.object(so.shutil, "copy2", side_effect=OSError("disk full")):
            with self.assertRaisesRegex(so.StartOverError, "COPY_FAILED"):
                self._start()
        self.assertEqual(self._everything(), before)
        self.assertEqual(list((self.root / "data" / so.COPIES).glob("*")), [])

    def test_a_failure_while_emptying_puts_everything_back(self):
        before = self._everything()
        real = so._empty
        calls = []

        def fails_once(root, item, copies, ours):
            calls.append(item)
            if len(calls) == 6:
                raise OSError("in use")
            real(root, item, copies, ours)

        with mock.patch.object(so, "_empty", side_effect=fails_once):
            with self.assertRaisesRegex(so.StartOverError, "COULD_NOT_EMPTY"):
                self._start()
        self.assertEqual(self._everything(), before)
        self.assertIsNone(so.status(self.root)["copy"])

    def test_going_back_puts_it_all_back_and_keeps_what_there_was(self):
        before = self._everything()
        self._start()
        self._write("data/harm_plans/2.json", '{"new": 2}')
        self._write("data/rekordbox_write_snapshots/2.json", '{"written": 2}')
        with self.assertRaisesRegex(so.StartOverError, "CONFIRM_REQUIRED"):
            so.go_back(False, root=self.root)
        done = so.go_back(True, root=self.root)
        now = self._everything()
        self.assertEqual(now.pop("data/rekordbox_write_snapshots/2.json"), '{"written": 2}')  # what was written since stays known
        self.assertEqual(now, before)
        self.assertEqual((Path(done["keptNow"]) / "data/harm_plans/2.json").read_text(encoding="utf-8"), '{"new": 2}')
        self.assertIsNone(so.status(self.root)["copy"])

    def test_what_is_written_after_the_copy_is_neither_removed_nor_written_over(self):
        """An answer given in another window while it runs is in no copy: it stays, going and coming back."""
        real = so._copy_everything

        def answered_meanwhile(root, label, now, originals):
            folder = real(root, label, now, originals)
            self._write(f"data/vocal_answers/new{label}.json", '{"answer": "si"}')
            self._write("data/review_decisions/_forgotten.json", f'{{"written": "after the copy{label}"}}')
            return folder

        with mock.patch.object(so, "_copy_everything", side_effect=answered_meanwhile):
            self._start()
            after = self._everything()
            self.assertEqual(after["data/vocal_answers/new.json"], '{"answer": "si"}')
            self.assertEqual(after["data/review_decisions/_forgotten.json"], '{"written": "after the copy"}')
            self.assertNotIn("data/vocal_answers/x.json", after)
            so.go_back(True, root=self.root)
        now = self._everything()
        self.assertEqual(now["data/vocal_answers/new_antes_de_volver.json"], '{"answer": "si"}')
        self.assertEqual(now["data/review_decisions/_forgotten.json"], '{"written": "after the copy_antes_de_volver"}')
        self.assertEqual(now["data/vocal_answers/x.json"], "{}")

    def test_a_changed_copy_is_not_put_back(self):
        done = self._start()
        (Path(done["copy"]) / "data/harm_plans/1.json").write_text("cut", encoding="utf-8")
        before = self._everything()
        with self.assertRaisesRegex(so.StartOverError, "COPY_DAMAGED"):
            so.go_back(True, root=self.root)
        self.assertEqual(self._everything(), before)

    def test_without_a_copy_there_is_nothing_to_go_back_to(self):
        with self.assertRaisesRegex(so.StartOverError, "NO_COPY"):
            so.go_back(True, root=self.root)


if __name__ == "__main__":
    unittest.main()
