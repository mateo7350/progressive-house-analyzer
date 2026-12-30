"""review_api's "section-marks": the read-only list «Encastrar fragmentos» asks for. Only the tracks whose four section
transitions are marked, and none waits to be marked again, with what Rekordbox says of each. The store is a temporary
folder and Rekordbox is a stand-in: neither mate's data nor master.db is touched."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import review_api as api  # noqa: E402
    import human_decisions_v1 as hd  # noqa: E402
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv-rekordbox-audit (not .venv)")


class SectionMarksCommandTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.store = Path(self._tmp.name)
        patched = patch.object(hd, "DEFAULT_STORE_DIR", self.store)
        patched.start()
        self.addCleanup(patched.stop)

    def _mark(self, content_id, tipo, seconds, answer="marcado"):
        hd.record(content_id, "seccion", grid_beat_index=1, seconds=seconds, plan_origin=0, question="q", answer=answer,
                  tipo=tipo, directory=self.store, source="test")

    def _rekordbox(self, rows):
        db = MagicMock()
        db.session.query.return_value.filter_by.side_effect = lambda ID: MagicMock(one_or_none=lambda: rows.get(ID))
        for name, value in (("_open_db", (db, MagicMock(), lambda: False)), ("_close", None)):
            patched = patch.object(api, name, return_value=value)
            patched.start()
            self.addCleanup(patched.stop)

    def _row(self, title, deleted=0):
        return SimpleNamespace(Title=title, ArtistName="A", KeyName="Am", BPM=12300, FolderPath="C:/m/t.mp3", rb_local_deleted=deleted)

    def _mark_all(self, content_id, skip=None, no_existe=None):
        for i, tipo in enumerate(hd.SECCION_TIPOS):
            if i != skip:
                self._mark(content_id, tipo, 10.0 * (i + 1), answer="no_existe" if i == no_existe else "marcado")

    def test_only_tracks_with_the_four_marks_that_are_still_in_rekordbox(self):
        for content_id in ("1", "4", "5"):
            self._mark_all(content_id)
        self._mark_all("2", skip=3)
        self._mark_all("3", no_existe=2)
        self._rekordbox({"1": self._row("Uno"), "2": self._row("Dos"), "3": self._row("Tres"), "4": self._row("Borrado", deleted=1)})
        self.assertEqual(api.cmd_section_marks({}), {"ok": True, "tracks": [
            {"contentId": "1", "marks": [10.0, 20.0, 30.0, 40.0], "title": "Uno", "artist": "A", "key": "Am", "bpm": 123.0, "path": "C:/m/t.mp3"}]})

    def test_a_track_marked_just_now_is_there_the_next_time(self):
        self._rekordbox({"1": self._row("Uno")})
        self.assertEqual(api.cmd_section_marks({})["tracks"], [])
        self._mark_all("1")
        self.assertEqual([t["contentId"] for t in api.cmd_section_marks({})["tracks"]], ["1"])

    def test_it_writes_nothing(self):
        self._mark("1", hd.SECCION_TIPOS[0], 10.0)
        before = {p.name: p.read_bytes() for p in self.store.iterdir()}
        api.cmd_section_marks({})
        self.assertEqual({p.name: p.read_bytes() for p in self.store.iterdir()}, before)


if __name__ == "__main__":
    unittest.main()
