"""review_rows_v1: a kept row is exactly the row built from scratch, and anything it looks at rebuilds it.
Temp data folder and a fake Rekordbox only."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import harm_plan_store_v1 as hps  # noqa: E402
import harm_review_v1 as hrv  # noqa: E402
import pha_data_paths_v1 as paths  # noqa: E402
import rekordbox_adapter_v1 as ra  # noqa: E402
import review_rows_v1 as rrw  # noqa: E402

GRID = [{"time_ms": i * 500, "beat_in_bar": i % 4 + 1} for i in range(40)]
PLAN = {"blocked": False, "unified_phase": {"production_delta": 0, "origin": 0, "severity": "ninguna"},
        "windows": [], "projected_cues": [{"start_seconds": 0.0, "state_bits": "100", "state_scheme": "HARM"}],
        "harm_review_flags": {}, "harm_compressed": False, "vocal_meta": [], "human_vocal_conflicts": []}


class RowsTests(unittest.TestCase):
    def setUp(self):
        self.assertNotEqual(paths._DATA_ROOT, ROOT / "data")  # never the real data folder
        rrw.store_path().unlink(missing_ok=True)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.audio = {}
        for cid in ("901", "902"):
            path = Path(tmp.name) / f"{cid}.wav"
            path.write_bytes(b"RIFF" + cid.encode() * 100)
            self.audio[cid] = str(path)
            hps.save_plan(cid, PLAN, {"audio": "x"})
            self.addCleanup(hps._path(cid).unlink, missing_ok=True)
        self.adapter = ra.FakeRekordboxAdapter()

    def one_list(self, names=None):
        """(rows as the list returns them, ids that had to be built)."""
        built = []
        real = hrv.track_entry

        def spy(cid, *args):
            built.append(cid)
            return real(cid, *args)

        with patch.object(hrv, "track_entry", spy):
            rows = rrw.Rows(self.adapter)
            out = {cid: rows.get(cid, (names or {}).get(cid, cid), path, GRID) for cid, path in self.audio.items()}
            rows.save()
        return out, built

    def from_scratch(self, names=None):
        with patch.dict(os.environ, {rrw.ENV_OFF: "off"}):
            out, built = self.one_list(names)
        self.assertEqual(built, ["901", "902"])
        return json.loads(json.dumps(out, default=str))

    def assert_only_rebuilds(self, expected, names=None):
        out, built = self.one_list(names)
        self.assertEqual(built, expected)
        self.assertEqual(json.loads(json.dumps(out, default=str)), self.from_scratch(names))

    def test_an_untouched_list_builds_nothing_and_says_the_same(self):
        self.assert_only_rebuilds(["901", "902"])
        self.assert_only_rebuilds([])

    def test_each_thing_a_row_looks_at_rebuilds_that_row_only(self):
        self.one_list()
        hps.save_plan("901", {**PLAN, "harm_compressed": True}, {"audio": "x", "more": "y"})
        self.assert_only_rebuilds(["901"])
        self.adapter.seed_cues("902", [{"id": "1", "uuid": "u", "position_ms": 0, "color": 4, "comment": "Am"}])
        self.assert_only_rebuilds(["902"])
        self.adapter.seed_hot_cues("901", [{"id": "2", "uuid": "v", "kind": 1, "position_ms": 0, "color": -1,
                                            "color_table_index": 1, "comment": "Intro"}])
        self.assert_only_rebuilds(["901"])
        with open(self.audio["902"], "ab") as f:
            f.write(b"more")
        self.assert_only_rebuilds(["902"])
        self.assert_only_rebuilds(["901"], names={"901": "Otro nombre"})

    def test_a_change_of_code_or_of_library_rebuilds_every_row(self):
        self.one_list()
        with patch.object(rrw, "code_signature", lambda: "other code"):
            self.assert_only_rebuilds(["901", "902"])
        self.adapter._db_identity = {"path": "other library"}
        self.assert_only_rebuilds(["901", "902"])

    def test_a_damaged_store_and_a_track_without_a_plan_are_built(self):
        self.one_list()
        rrw.store_path().write_text("{half", encoding="utf-8")
        self.assert_only_rebuilds(["901", "902"])
        hps._path("902").unlink()
        self.assert_only_rebuilds(["902"])
        self.assert_only_rebuilds(["902"])


if __name__ == "__main__":
    unittest.main()
