"""Health check (read-only, never deletes), iniciar_pha.bat and the daily-use guide."""
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

import health_check as hc  # noqa: E402

try:
    import review_api  # noqa: F401
    _HAVE_REVIEW_API = True
except ImportError:
    _HAVE_REVIEW_API = False

GB = 1024 ** 3


class HealthCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        for rel in (".venv-rekordbox-audit/Scripts/python.exe", ".venv/Scripts/python.exe"):
            f = self.root / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"")
        self.rb = Path(self.tmp.name) / "rekordbox"
        self.rb.mkdir()
        self.db = self.rb / "master.db"
        self.db.write_bytes(b"x" * 8_000_000)
        self.kw = dict(root=self.root, db_path=self.db, processes=lambda: iter([(1, "python.exe")]),
                       disk_usage=lambda p: SimpleNamespace(free=50 * GB), which=lambda n: "C:/ffmpeg.exe",
                       run=lambda *a, **k: SimpleNamespace(returncode=0), import_module=lambda n: SimpleNamespace(__version__="9.9"))

    def status(self, report, cid):
        return next(c for c in report["checks"] if c["id"] == cid)["status"]

    def test_everything_ok(self):
        r = hc.run_checks(**self.kw)
        self.assertTrue(r["ok"])
        self.assertTrue(r["ready_to_write"])
        self.assertEqual({c["status"] for c in r["checks"]}, {"ok"})
        self.assertIn("Todo listo", r["summary"])

    def test_the_names_shown_while_checking_are_the_checks_own(self):
        """Ajustes lists what is being looked at before the answer arrives: the same ids and words as here."""
        texts = (ROOT / "frontend/src/texts/prepare.ts").read_text(encoding="utf-8")
        listed = dict(re.findall(r"^      (\w+): '([^']*)',$", texts.split("queSeRevisa: {", 1)[1].split("\n    },", 1)[0], re.M))
        self.assertEqual(listed, {c["id"]: c["label"] for c in hc.run_checks(**self.kw)["checks"]})

    def test_missing_rekordbox_venv_fails_with_a_fix(self):
        (self.root / ".venv-rekordbox-audit/Scripts/python.exe").unlink()  # test fixture only
        r = hc.run_checks(**self.kw)
        self.assertEqual(self.status(r, "venv_rekordbox"), "fail")
        self.assertFalse(r["ready_to_write"])
        self.assertTrue(next(c for c in r["checks"] if c["id"] == "venv_rekordbox")["fix"])

    def test_missing_main_venv_is_only_a_warning(self):
        (self.root / ".venv/Scripts/python.exe").unlink()
        r = hc.run_checks(**self.kw)
        self.assertEqual(self.status(r, "venv_main"), "warn")
        self.assertTrue(r["ready_to_write"])

    def test_pyrekordbox_missing_fails(self):
        def imp(name):
            if name == "pyrekordbox":
                raise ImportError(name)
            return SimpleNamespace()

        r = hc.run_checks(**{**self.kw, "import_module": imp})
        self.assertEqual(self.status(r, "pyrekordbox"), "fail")
        self.assertFalse(r["ok"])

    def test_missing_ffmpeg_warns_but_does_not_block(self):
        r = hc.run_checks(**{**self.kw, "which": lambda n: None})
        self.assertEqual(self.status(r, "ffmpeg"), "warn")
        self.assertIn("mp3", next(c for c in r["checks"] if c["id"] == "ffmpeg")["message"])
        self.assertTrue(r["ready_to_write"])

    def test_rekordbox_or_its_agent_open_blocks_writing(self):
        for name in ("rekordbox.exe", "rekordboxAgent.exe"):
            r = hc.run_checks(**{**self.kw, "processes": lambda n=name: iter([(7, n)])})
            self.assertEqual(self.status(r, "rekordbox_closed"), "warn", name)
            self.assertFalse(r["ready_to_write"], name)
            self.assertIn("Cerrá Rekordbox", next(c for c in r["checks"] if c["id"] == "rekordbox_closed")["fix"])

    def test_not_enough_disk_for_a_backup_fails(self):
        r = hc.run_checks(**{**self.kw, "disk_usage": lambda p: SimpleNamespace(free=50 * 1024 * 1024)})
        self.assertEqual(self.status(r, "disk_space"), "fail")
        self.assertFalse(r["ready_to_write"])

    def test_missing_master_db_fails(self):
        self.db.unlink()  # fixture only
        r = hc.run_checks(**self.kw)
        self.assertEqual(self.status(r, "master_db"), "fail")
        self.assertNotIn("backups", [c["id"] for c in r["checks"]])  # nothing else is inspected without the db

    def test_backups_are_listed_never_deleted(self):
        baks = []
        for i in range(25):
            f = self.rb / f"master.db.pha_sync_2026092{i % 10}_{i:06d}.bak"
            f.write_bytes(b"b" * 1000)
            baks.append(f)
        r = hc.run_checks(**self.kw)
        self.assertEqual(self.status(r, "backups"), "warn")  # more than 20
        self.assertEqual(r["backups"]["count"], 25)
        self.assertEqual(len(r["backups"]["files"]), 25)
        self.assertTrue(all(f.exists() for f in baks))  # the check only lists
        self.assertTrue(self.db.exists())
        self.assertIn("Nunca las borro", next(c for c in r["checks"] if c["id"] == "backups")["fix"])

    def test_few_backups_are_fine(self):
        for i in range(3):
            (self.rb / f"master.db.x{i}.bak").write_bytes(b"b")
        self.assertEqual(self.status(hc.run_checks(**self.kw), "backups"), "ok")

    def test_source_has_no_way_to_delete_or_repair(self):
        text = (WRITERS / "health_check.py").read_text(encoding="utf-8")
        for forbidden in (".unlink(", "rmtree", "os.remove", "shutil.move", "os.rename", ".write_text(", ".write_bytes(", "pip install"):
            self.assertNotIn(forbidden, text)

    @unittest.skipUnless(_HAVE_REVIEW_API, "review_api needs pyrekordbox - run under .venv-rekordbox-audit"
                         " (not .venv)")
    def test_api_exposes_the_check_as_a_read_only_command(self):
        import review_api

        self.assertIn("health", review_api.COMMANDS)
        out = review_api.cmd_health({})
        self.assertTrue(out["ok"])
        self.assertIn("checks", out["health"])


class PermanenceFilesTests(unittest.TestCase):
    def test_bat_launcher(self):
        raw = (ROOT / "iniciar_pha.bat").read_bytes()
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))  # CRLF only
        raw.decode("ascii")  # no codepage surprises in cmd.exe
        text = raw.decode("ascii")
        self.assertIn("npm", text)
        self.assertIn("run dev", text)
        self.assertIn("http://localhost:5173/app.html", text)
        self.assertIn("--strictPort", text)  # the browser URL must match the port
        self.assertIn(".tools", text)  # portable Node fallback
        for forbidden in ("rekordbox_sync", "--write", "master.db", "del ", "rmdir"):
            self.assertNotIn(forbidden, text)

    def test_daily_guide_covers_the_required_topics(self):
        text = (ROOT / "docs" / "USO_DIARIO.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 60)  # one page
        low = text.lower()
        for topic in ("iniciar_pha.bat", "Pendientes", "Listos para escribir", "Completos", "obligatorias antes de escribir", "Cerrá Rekordbox",
                      "Qué decidió PHA", "Escrito en Rekordbox", "Deshacer la última escritura", "copias de seguridad", "restaurar",
                      "data\\review_decisions", "Revisar el sistema", "NO hacer", "Rekordbox abierto"):
            self.assertIn(topic.lower(), low, topic)
        for name in ("Importar en Rekordbox", "Analizar en Rekordbox", "Cambiaste algo en Rekordbox", "Grilla corrida", "Más de 10 cues",
                     "errores del sistema", "Archivos sin analizar"):
            self.assertIn(name, text, name)
        self.assertIn("nunca se borran solas", low)
        # control characters once sneaked into the paths (a backslash-r / backslash-v written as real CR/VT bytes)
        raw = (ROOT / "docs" / "USO_DIARIO.md").read_bytes().replace(bytes([13, 10]), bytes([10]))
        self.assertNotIn(bytes([13]), raw)  # a lone CR
        self.assertNotIn(bytes([11]), raw)  # a vertical tab

    def test_settings_screen_has_the_health_button(self):
        settings = (ROOT / "frontend" / "src" / "settings" / "SettingsView.tsx").read_text(encoding="utf-8")
        self.assertIn("HealthCheckPanel", settings)
        panel = (ROOT / "frontend" / "src" / "prepare" / "HealthCheckPanel.tsx").read_text(encoding="utf-8")
        self.assertIn("revisarElSistema: 'Revisar el sistema'", (ROOT / "frontend" / "src" / "texts" / "prepare.ts").read_text(encoding="utf-8"))  # the words live in the catalog
        self.assertNotIn("DELETE", panel)  # the panel only reads; there is no delete/repair call
        self.assertNotIn("method: 'POST'", panel)


if __name__ == "__main__":
    unittest.main()
