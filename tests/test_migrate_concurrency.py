"""review_decisions.migrate_to_content_id under concurrency (review-list runs it, possibly from two worker processes at
once, and while the user saves decisions from another process). It must be atomic create-if-absent: exactly one caller
creates the file, nobody ever reads it half-written, and it never overwrites a decision the user just saved.
Temp folders only - data/ is never touched."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

import review_decisions as rd  # noqa: E402

PLAN = {"track_id": "abc123", "cues": [{"start_seconds": 1.0, "state_bits": "000"}]}


def old_migrate_to_content_id(plan, content_id, directory):
    """The pre-fix implementation (check, then plain write): kept to show the race the test provokes is real."""
    src, dst = rd._path(f"pha_{plan['track_id']}", directory), rd._path(str(content_id), directory)
    if not src.is_file() or dst.is_file():
        return False
    doc = json.loads(src.read_text(encoding="utf-8"))
    doc.update({"key": str(content_id), "content_id": str(content_id), "migrated_from": src.name})
    dst.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return True


class MigrateConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        rd.save_decision(f"pha_{PLAN['track_id']}", PLAN, "fp-old", {"status": "approved"}, self.dir)

    def test_many_processes_at_once_create_it_exactly_once(self):
        code = ("import sys; sys.path[:0]=[sys.argv[1]]; import review_decisions as rd; from pathlib import Path; "
                "import time; t=float(sys.argv[4])\nwhile time.time()<t: pass\n"
                "print(rd.migrate_to_content_id({'track_id':'abc123'}, sys.argv[3], Path(sys.argv[2])))")
        import time
        for round_no in range(8):
            cid = f"cid{round_no}"
            start_at = str(time.time() + 1.5)  # all processes release together
            procs = [subprocess.Popen([sys.executable, "-c", code, str(WRITERS), str(self.dir), cid, start_at], stdout=subprocess.PIPE, text=True)
                     for _ in range(6)]
            outs = [p.communicate(timeout=60)[0].strip() for p in procs]
            self.assertEqual(outs.count("True"), 1, outs)  # exactly one creator
            doc = json.loads((self.dir / f"{cid}.json").read_text(encoding="utf-8"))
            self.assertEqual((doc["content_id"], doc["migrated_from"], doc["status"]), (cid, "pha_abc123.json", "approved"))
        self.assertEqual([p.name for p in self.dir.iterdir() if p.suffix == ".tmp"], [])

    def test_a_decision_the_user_saves_mid_migration_is_never_overwritten(self):
        # Provoke the exact race: the user saves a decision for the content id right after migrate checked that it did
        # not exist and before it published its copy.
        real_mkstemp = rd.tempfile.mkstemp

        def user_saves_now(*args, **kwargs):
            rd.save_decision("555", PLAN, "fp-new", {"status": "corrected", "phase_offset_beats": 2}, self.dir)
            return real_mkstemp(*args, **kwargs)

        with mock.patch.object(rd.tempfile, "mkstemp", side_effect=user_saves_now):
            created = rd.migrate_to_content_id(PLAN, "555", self.dir)
        self.assertFalse(created)
        user_doc = rd.load_decision("555", self.dir)
        self.assertEqual((user_doc["status"], user_doc["phase_offset_beats"], user_doc["fingerprint"]), ("corrected", 2, "fp-new"))
        self.assertEqual([p.name for p in self.dir.iterdir() if p.suffix == ".tmp"], [])

    def test_the_old_implementation_did_overwrite_it_in_that_race(self):
        real_read = Path.read_text

        def user_saves_now(path, *a, **k):  # the old code reads the source right after its existence check
            if path.name == "pha_abc123.json":
                rd.save_decision("555", PLAN, "fp-new", {"status": "corrected", "phase_offset_beats": 2}, self.dir)
            return real_read(path, *a, **k)

        with mock.patch.object(Path, "read_text", user_saves_now):
            self.assertTrue(old_migrate_to_content_id(PLAN, "555", self.dir))
        self.assertEqual(rd.load_decision("555", self.dir)["status"], "approved")  # the user's "corrected" was lost

    def test_readers_never_see_a_half_written_migration(self):
        reader = ("import json, sys, time, os; p=sys.argv[1]; end=time.time()+4; bad=0; seen=0\n"
                  "while time.time()<end:\n"
                  "    try:\n        txt=open(p,encoding='utf-8').read()\n    except (FileNotFoundError, PermissionError):\n        continue\n"
                  "    seen+=1\n    try:\n        json.loads(txt)\n    except ValueError:\n        bad+=1\n"
                  "print(seen, bad)")
        target = self.dir / "777.json"
        proc = subprocess.Popen([sys.executable, "-c", reader, str(target)], stdout=subprocess.PIPE, text=True)
        import time
        end = time.time() + 3.5
        created = 0
        while time.time() < end:
            if rd.migrate_to_content_id(PLAN, "777", self.dir):
                created += 1
            try:
                os.unlink(target)
            except (FileNotFoundError, PermissionError):
                pass
        seen, bad = map(int, proc.communicate(timeout=60)[0].split())
        self.assertGreater(created, 10)
        self.assertEqual(bad, 0, f"{bad} half-written reads out of {seen}")


if __name__ == "__main__":
    unittest.main()
