"""scripts/rekordbox_writers/review_worker.py - the long-lived worker for review_api's read-only commands.

- Whitelist: write, delete, decision, vocal-answer (and every other writing command, and saving the vocal policy)
  are refused and never executed - checked both in-process with spies and against the real worker process.
- Protocol: ready line, ids echoed, ping/invalidate, unreadable lines, results identical to the CLI.
- stdout stays protocol-only even when a command prints (Python-level and C-level writes).
- Shutdown: exits on stdin EOF and when its parent process dies (no orphans on Windows).
The real-worker cases only send refused commands or read-only ones (library-list, vocal-policy without a rule); the
print/shutdown cases use a fake review_api module, so data/ and master.db are never written.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
WORKER = WRITERS / "review_worker.py"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

import review_worker as rw  # noqa: E402

WRITE_COMMANDS = {"write", "delete", "delete-batch", "decision", "vocal-answer", "vocal-undo", "vocal-batch-answer",
                  "vocal-batch-undo", "vocal-mark-beat", "forget-track", "forget-batch", "library-create",
                  "library-rename", "library-delete", "library-assign"}
RB_PYTHON = ROOT / ".venv-rekordbox-audit" / "Scripts" / "python.exe"
try:
    import psutil  # noqa: F401  (the worker's parent watchdog needs it; present in .venv-rekordbox-audit)
    HAS_PSUTIL = True
except ImportError:
    HAS_PSUTIL = False
try:
    import pyrekordbox  # noqa: F401  (review_api imports it)
    HAS_PYREKORDBOX = True
except ImportError:
    HAS_PYREKORDBOX = False


class FakeApi:
    class ApiError(Exception):
        def __init__(self, code, message):
            super().__init__(message)
            self.code, self.message = code, message

    def __init__(self):
        self.calls = []
        self.resets = 0
        self.COMMANDS = {name: self._spy(name) for name in rw.ALLOWED_COMMANDS | WRITE_COMMANDS}

    def _spy(self, name):
        def run(payload):
            self.calls.append(name)
            return {"ok": True, "ran": name}
        return run

    def _reset_plans_cache(self):
        self.resets += 1


class WhitelistTests(unittest.TestCase):
    def test_write_commands_are_refused_and_never_executed(self):
        api = FakeApi()
        for command in ("write", "delete", "decision", "vocal-answer", *sorted(WRITE_COMMANDS)):
            result = rw.handle(api, {"id": 1, "command": command, "payload": {"key": "1", "confirm": True}})
            self.assertEqual(result["error"], "COMMAND_NOT_ALLOWED", command)
        self.assertEqual(api.calls, [])  # not one of them ran

    def test_saving_the_vocal_policy_is_refused_but_reading_it_runs(self):
        api = FakeApi()
        self.assertEqual(rw.handle(api, {"command": "vocal-policy", "payload": {"rule": "v2"}})["error"], "COMMAND_NOT_ALLOWED")
        self.assertEqual(api.calls, [])
        self.assertEqual(rw.handle(api, {"command": "vocal-policy", "payload": {}}), {"ok": True, "ran": "vocal-policy"})

    def test_unknown_and_malformed_requests_are_refused(self):
        api = FakeApi()
        self.assertEqual(rw.handle(api, {"command": "rm -rf", "payload": {}})["error"], "COMMAND_NOT_ALLOWED")
        self.assertEqual(rw.handle(api, {"command": None})["error"], "COMMAND_NOT_ALLOWED")
        self.assertEqual(rw.handle(api, {"command": "status", "payload": ["x"]})["error"], "BAD_REQUEST")
        self.assertEqual(api.calls, [])

    @unittest.skipUnless(HAS_PYREKORDBOX, "review_api needs pyrekordbox (.venv-rekordbox-audit)")
    def test_every_review_api_command_is_either_whitelisted_or_a_known_write(self):
        # A command added to review_api later stays out of the worker until someone classifies it on purpose.
        import review_api
        self.assertEqual(set(review_api.COMMANDS) - rw.ALLOWED_COMMANDS, WRITE_COMMANDS)
        self.assertTrue(rw.ALLOWED_COMMANDS <= set(review_api.COMMANDS))

    def test_invalidate_resets_the_plans_cache(self):
        api = FakeApi()
        self.assertEqual(rw.handle(api, {"control": "invalidate"}), {"ok": True})
        self.assertEqual(api.resets, 1)


@unittest.skipUnless(HAS_PYREKORDBOX, "review_api needs pyrekordbox (.venv-rekordbox-audit)")
class PlansCacheSignatureTests(unittest.TestCase):
    """In a long-lived worker, all_plans() must reuse its cache only while none of its input files changed."""

    def setUp(self):
        from unittest import mock
        import review_api as api
        self.api = api
        tmp = Path(tempfile.mkdtemp())
        self.answers, self.library, self.new_library = tmp / "vocal_answers", tmp / "library", tmp / "new_library_analysis"
        for d in (self.answers, self.library / "vocal", self.new_library / "track1"):
            d.mkdir(parents=True)
        self.forgotten = tmp / "review_decisions" / "_forgotten.json"
        self.builds = 0

        def fake_base_plans():
            self.builds += 1
            return []

        patches = [mock.patch.object(api.vq, "ANSWERS_DIR", self.answers), mock.patch.object(api.vq, "LIBRARY", self.library),
                   mock.patch.object(api.vq, "NEW_LIBRARY", self.new_library), mock.patch.object(api.sync, "NEW_LIBRARY", self.new_library),
                   mock.patch.object(api.sync, "OLD_LIBRARY", tmp / "old_summary.json"),
                   mock.patch.object(api.sync, "DEV_PROJECTION", tmp / "dev_summary.json"),
                   mock.patch.object(api.sync, "DEV_WRITE_PLAN", tmp / "dev_plan.json"),
                   mock.patch.object(api.ft, "FORGOTTEN_PATH", self.forgotten),
                   mock.patch.object(api, "_base_plans", fake_base_plans),
                   mock.patch.object(api, "_vocal_contexts", lambda: ({}, {}))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        api._reset_plans_cache()
        self.addCleanup(api._reset_plans_cache)

    def test_reused_while_unchanged_rebuilt_when_another_process_changes_an_input(self):
        self.api.all_plans(); self.api.all_plans()
        self.assertEqual(self.builds, 1)  # cached
        steps = [lambda: (self.answers / "123.json").write_text("{}"),                     # a new vocal answer
                 lambda: (self.answers / "123.json").write_text('{"answers": []}'),        # an edited one
                 lambda: (self.answers / "_policy.json").write_text('{"old_library_auto_rule": "v2"}'),
                 lambda: (self.forgotten.parent.mkdir(exist_ok=True), self.forgotten.write_text("{}")),  # forget
                 lambda: (self.new_library / "track1" / "summary.json").write_text("{}"),  # a new analysis
                 lambda: (self.library / "vocal" / "abc.json").write_text("[]"),
                 lambda: (self.answers / "123.json").unlink()]                             # an answer removed
        for i, change in enumerate(steps, start=2):
            change()
            self.api.all_plans(); self.api.all_plans()
            self.assertEqual(self.builds, i, f"step {i - 1} was not detected")


@unittest.skipUnless(RB_PYTHON.is_file(), ".venv-rekordbox-audit not available")
class RealWorkerProcessTests(unittest.TestCase):
    def setUp(self):
        self.proc = subprocess.Popen([str(RB_PYTHON), str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, cwd=ROOT)
        self.addCleanup(self._stop)
        ready = json.loads(self.proc.stdout.readline())
        self.assertEqual((ready["id"], ready["ready"]), (None, True))
        self.assertIsInstance(ready["pid"], int)

    def _stop(self):
        # Graceful first (stdin EOF). Proc.kill() alone would only kill the venv launcher on Windows, not the real
        # interpreter it runs as a child - so if a kill is ever needed, take down the whole tree.
        if self.proc.poll() is None:
            self.proc.stdin.close()
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                import psutil
                for child in psutil.Process(self.proc.pid).children(recursive=True):
                    child.kill()
                self.proc.kill()
                self.proc.wait(timeout=30)
        self.proc.stdout.close()

    def ask(self, message):
        self.proc.stdin.write((json.dumps(message) + "\n").encode()); self.proc.stdin.flush()
        return json.loads(self.proc.stdout.readline().decode("utf-8"))

    def test_the_real_worker_refuses_write_delete_decision_and_vocal_answer(self):
        for i, command in enumerate(("write", "delete", "decision", "vocal-answer")):
            reply = self.ask({"id": i, "command": command, "payload": {"key": "999999999", "confirm": True}})
            self.assertEqual((reply["id"], reply["result"]["error"]), (i, "COMMAND_NOT_ALLOWED"))

    def test_protocol_ids_controls_bad_lines_and_same_result_as_the_cli(self):
        self.assertEqual(self.ask({"id": "a", "control": "ping"}), {"id": "a", "result": {"ok": True}})
        self.assertEqual(self.ask({"id": 7, "control": "invalidate"}), {"id": 7, "result": {"ok": True}})
        self.proc.stdin.write(b"this is not json\n"); self.proc.stdin.flush()
        self.assertEqual(json.loads(self.proc.stdout.readline())["result"]["error"], "BAD_REQUEST")
        for command in ("library-list", "vocal-policy"):
            cli = subprocess.run([str(RB_PYTHON), str(WRITERS / "review_api.py"), command], input=b"{}", capture_output=True, cwd=ROOT)
            self.assertEqual(self.ask({"id": 9, "command": command, "payload": {}})["result"], json.loads(cli.stdout.decode("utf-8")))

    def test_it_exits_when_stdin_is_closed(self):
        self.proc.stdin.close()
        self.assertEqual(self.proc.wait(timeout=30), 0)


FAKE_API_WORKER = r"""
import os, sys, types
sys.path.insert(0, sys.argv[1])
fake = types.ModuleType("review_api")
class ApiError(Exception):
    pass
def noisy(payload):
    print("a stray print from a command")
    os.write(1, b"a C-level write to fd 1\n")
    sys.stderr.write("some warning\n")
    return {"ok": True, "noisy": True}
fake.ApiError = ApiError
fake.COMMANDS = {"status": noisy}
fake._reset_plans_cache = lambda: None
sys.modules["review_api"] = fake
import review_worker
sys.exit(review_worker.main(sys.argv[2:]))
"""


class IsolationAndShutdownTests(unittest.TestCase):
    def start_fake_worker(self, *extra):
        script = Path(tempfile.mkdtemp()) / "fake_worker.py"
        script.write_text(FAKE_API_WORKER, encoding="utf-8")
        return subprocess.Popen([sys.executable, str(script), str(WRITERS), *extra], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_prints_inside_a_command_never_reach_the_protocol_stream(self):
        proc = self.start_fake_worker()
        out, err = proc.communicate(input=b'{"id": 1, "command": "status", "payload": {}}\n{"id": 2, "control": "ping"}\n', timeout=60)
        lines = out.decode().splitlines()
        self.assertEqual([json.loads(l) for l in lines],
                         [{"id": None, "ready": True, "pid": json.loads(lines[0])["pid"]}, {"id": 1, "result": {"ok": True, "noisy": True}}, {"id": 2, "result": {"ok": True}}])
        self.assertIn(b"a stray print", err)
        self.assertIn(b"a C-level write", err)

    @unittest.skipUnless(HAS_PSUTIL, "the parent watchdog needs psutil (.venv-rekordbox-audit)")
    def test_it_exits_on_its_own_when_its_parent_process_dies(self):
        launcher = ("import subprocess, sys, time, os\n"
                    "p = subprocess.Popen([sys.executable, sys.argv[1], sys.argv[2], '--parent-pid', str(os.getpid())], "
                    "stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
                    "print(p.pid, flush=True)\ntime.sleep(120)\n")
        script = Path(tempfile.mkdtemp()) / "fake_worker.py"
        script.write_text(FAKE_API_WORKER, encoding="utf-8")
        parent = subprocess.Popen([sys.executable, "-c", launcher, str(script), str(WRITERS)], stdout=subprocess.PIPE, text=True)
        self.addCleanup(parent.stdout.close)
        worker_pid = int(parent.stdout.readline())
        import psutil
        # On Windows a venv's python.exe is a launcher that runs the real interpreter as a child: check the whole tree.
        time.sleep(1.0)
        tree = [worker_pid] + [c.pid for c in psutil.Process(worker_pid).children(recursive=True)]
        if os.name == "nt" and sys.prefix != sys.base_prefix:
            self.assertGreaterEqual(len(tree), 2, "expected the venv launcher and the real interpreter")
        self.assertTrue(all(psutil.pid_exists(pid) for pid in tree))
        parent.kill()  # abrupt death, like closing the console window
        parent.wait(timeout=30)
        deadline = time.time() + 15
        while time.time() < deadline and any(psutil.pid_exists(pid) for pid in tree):
            time.sleep(0.25)
        self.assertEqual([pid for pid in tree if psutil.pid_exists(pid)], [], "worker process(es) survived their parent")


if __name__ == "__main__":
    unittest.main()
