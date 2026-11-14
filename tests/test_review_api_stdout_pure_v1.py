"""Quality gate (2026-11-13), item 3: the Node server does ``JSON.parse(stdout)`` on whatever a review_api.py command
prints (the persistent worker uses a separate protocol stream, but the ``execFile`` fallback and every CLI call
parse stdout whole). One stray ``print()`` anywhere in the call chain (a real incident: ``[dedupe] ...`` once broke
every response) makes the whole answer unparseable.

This test runs EVERY command in review_api.COMMANDS as a real subprocess INSIDE AN ISOLATED SANDBOX COPY of the code
(empty data/, no master.db, APPDATA redirected - see scripts/dev/make_gate_sandbox_v1.py), with an empty payload,
and requires: stdout is exactly one JSON object, nothing else on stdout, an ``ok`` boolean, and (when ok is false) a
string ``error`` + ``message``. Error paths matter as much as success paths: they are what the UI shows.
The real data/ and the real Rekordbox folder are snapshotted and must be byte-identical afterwards."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts" / "dev"))

from _protect_production_paths import ProductionPathsMustStayUntouched  # noqa: E402
import make_gate_sandbox_v1 as sandbox  # noqa: E402

PYTHON = ROOT / ".venv-rekordbox-audit" / "Scripts" / "python.exe"


def declared_commands() -> list[str]:
    src = (ROOT / "scripts" / "rekordbox_writers" / "review_api.py").read_text(encoding="utf-8")
    table = src[src.index("COMMANDS = {"):]
    table = table[:table.index("}")]
    return sorted(set(re.findall(r'"([a-z0-9-]+)":', table)))


@unittest.skipUnless(PYTHON.is_file(), "needs .venv-rekordbox-audit")
class ReviewApiStdoutIsPureJson(ProductionPathsMustStayUntouched, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="pha_gate_", dir=str(Path(tempfile.gettempdir())))
        cls.box = sandbox.build_sandbox(Path(cls._tmp.name) / "box", data="empty", rekordbox="none")
        cls.env = sandbox.sandbox_env(cls.box)

    @classmethod
    def tearDownClass(cls):
        sandbox.remove_sandbox(cls.box)
        cls._tmp.cleanup()

    def run_command(self, command: str, payload: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(PYTHON), str(self.box / "scripts" / "rekordbox_writers" / "review_api.py"), command],
            input=json.dumps(payload or {}).encode("utf-8"), capture_output=True, env=self.env, cwd=str(self.box), timeout=120)

    def test_the_scanner_found_the_commands(self):
        self.assertGreater(len(declared_commands()), 15)

    def test_every_command_prints_exactly_one_json_object_on_stdout(self):
        for command in declared_commands():
            with self.subTest(command=command):
                proc = self.run_command(command)
                out = proc.stdout.decode("utf-8")
                self.assertEqual(proc.returncode, 0, f"{command}: exit {proc.returncode}; stderr: {proc.stderr.decode('utf-8', 'replace')[-300:]}")
                try:
                    doc = json.loads(out)
                except json.JSONDecodeError as exc:
                    self.fail(f"{command}: stdout is not pure JSON ({exc}). First 200 chars: {out[:200]!r}")
                self.assertIsInstance(doc, dict, command)
                self.assertEqual(len(out.strip().splitlines()), 1, f"{command}: stdout has more than one line")
                self.assertIn("ok", doc, command)
                self.assertIsInstance(doc["ok"], bool, command)
                if doc["ok"] is False:
                    self.assertIsInstance(doc.get("error"), str, f"{command}: failure without an error code: {doc}")
                    self.assertIsInstance(doc.get("message"), str, f"{command}: failure without a message: {doc}")

    def test_an_unknown_command_and_a_garbage_payload_still_answer_json(self):
        proc = self.run_command("definitely-not-a-command")
        self.assertEqual(json.loads(proc.stdout.decode("utf-8"))["error"], "BAD_COMMAND")
        proc = subprocess.run([str(PYTHON), str(self.box / "scripts" / "rekordbox_writers" / "review_api.py"), "library-list"],
                              input=b"this is { not json", capture_output=True, env=self.env, cwd=str(self.box), timeout=120)
        doc = json.loads(proc.stdout.decode("utf-8"))
        self.assertIs(doc["ok"], False)
        self.assertIn("error", doc)

    def test_the_sandbox_really_was_isolated(self):
        """The commands above ran against box/data, not the repo's: a write-capable command left nothing in the real one
        (the mixin re-checks the whole real data/ and Rekordbox folder at the end, this pins the sandbox side)."""
        self.assertTrue((self.box / "data").is_dir())
        self.assertFalse((self.box / "appdata" / "Pioneer" / "rekordbox" / "master.db").exists())


if __name__ == "__main__":
    unittest.main()
