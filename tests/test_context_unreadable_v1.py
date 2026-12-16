"""docs/PENDIENTES.md (2026-10-05): a track whose vocal-scores file can't be read must be flagged visibly, never
silently shown with frozen/old cues. Synthetic library folder (temp dir, never the real output/); no model run, no
Rekordbox, no DB."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

import review_flags as rf  # noqa: E402


def make_library(tmp: Path, tracks: list[dict]) -> Path:
    """tracks: [{content_id, track, path, audio_sha256, has_vocal_file}]. Builds summary.json + vocal/<sha>.json for
    every track with has_vocal_file True; the others are left out on purpose (the exact condition old_contexts()
    checks)."""
    lib = tmp / "lib"
    (lib / "vocal").mkdir(parents=True)
    rows = []
    for t in tracks:
        rows.append({"content_id": t["content_id"], "track": t["track"], "path": t["path"], "audio_sha256": t["audio_sha256"], "quadratures": []})
        if t["has_vocal_file"]:
            (lib / "vocal" / f"{t['audio_sha256']}.json").write_text(json.dumps({"native": []}), encoding="utf-8")
    (lib / "summary.json").write_text(json.dumps({"tracks": rows}), encoding="utf-8")
    return lib


class ReviewFlagWiringTests(unittest.TestCase):
    def test_context_unreadable_flag_text_and_severity(self):
        plan = {"cues": [], "context_unreadable": "No se encuentra el archivo de voz (vocal/shaB.json)."}
        flags = rf.compute_flags(plan, grid=None, in_rekordbox=False)
        f = next(x for x in flags if x["code"] == "CONTEXT_UNREADABLE")
        self.assertEqual(f["severity"], rf.REVIEW)
        self.assertIn("se muestran cues guardadas", f["reason_es"])
        self.assertIn("vocal/shaB.json", f["reason_es"])
        self.assertIn("CONTEXT_UNREADABLE", rf.REVIEW_CODES)
        self.assertNotIn("CONTEXT_UNREADABLE", rf.BLOCKER_CODES)

    def test_no_flag_when_the_context_is_readable(self):
        plan = {"cues": []}
        flags = rf.compute_flags(plan, grid=None, in_rekordbox=False)
        self.assertFalse(any(f["code"] == "CONTEXT_UNREADABLE" for f in flags))

    def test_coexists_with_every_other_flag_the_track_would_otherwise_get(self):
        """An unreadable context is still NOT_IN_REKORDBOX if it isn't in Rekordbox either - both show."""
        # NO_CUES removed entirely (2026-10-21, FRENTE 2) - this plan's empty cues no longer add a third code.
        plan = {"cues": [], "context_unreadable": "No se encuentra el archivo de voz (x)."}
        flags = rf.compute_flags(plan, grid=None, in_rekordbox=False)
        codes = {f["code"] for f in flags}
        self.assertEqual(codes, {"CONTEXT_UNREADABLE", "NOT_IN_REKORDBOX"})


if __name__ == "__main__":
    unittest.main()
