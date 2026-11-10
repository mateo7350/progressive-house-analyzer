"""Memory Cue colours have ONE source of truth: src.rekordbox_memorycue_colors.PRODUCT_STATE_COLOR_BY_BITS.

Two historical builders (scripts/product/prepare_memory_cue_library_frozen_v1.py and
scripts/frozen_evidence/build_three_bit_timeline_v1.py) still carry an older state->colour table that disagrees with
the official one on 6 of 8 states, and the frozen outputs they produced (which the app reads) keep those old
"color" labels. These tests pin down that the app never trusts those labels: every cue colour is recomputed from its
H/V/R state bits with the official table, and the frontend colour system matches that same table. Read-only.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import rekordbox_sync as sync  # noqa: E402
from src.rekordbox_memorycue_colors import HARMONIC_COMPAT_STATE_COLOR_BY_BITS, MELODY_STATE_COLOR_BY_BITS, MEMORY_CUE_COLOR_BY_LABEL, PRODUCT_STATE_COLOR_BY_BITS  # noqa: E402

LABEL_BY_INT = {v: k for k, v in MEMORY_CUE_COLOR_BY_LABEL.items()}
OFFICIAL = {bits: LABEL_BY_INT[value] for bits, value in PRODUCT_STATE_COLOR_BY_BITS.items()}
# Mix Trainer games 5/6 (shared/colorSystem.ts) teach Melody V1's M/V/R scheme, not H/V/R - see docs/MELODY_V1.md.
OFFICIAL_MVR = {bits: LABEL_BY_INT[value] for bits, value in MELODY_STATE_COLOR_BY_BITS.items()}
# Harmonic Compatibility (2026-10-16): some HARM bit-strings ("100", "010", ...) coincide byte-for-byte with H/V/R
# ones but mean something different (digit 0-6 arc, not an H bit) - a cue must be checked against ITS OWN scheme's
# table, never the default, exactly like OFFICIAL_MVR above.
OFFICIAL_HARM = {bits: LABEL_BY_INT[value] for bits, value in HARMONIC_COMPAT_STATE_COLOR_BY_BITS.items()}
# The older table the two historical builders still use (copied here only to prove the app ignores it).
OLD_TABLE = {"000": "GREEN", "001": "AQUAMARINE", "100": "BLUE", "101": "PINK", "010": "RED", "011": "PURPLE", "110": "YELLOW", "111": "ORANGE"}


class CueColorsSingleSourceTests(unittest.TestCase):
    def test_the_old_table_really_differs_on_six_states(self):
        self.assertEqual(sum(OLD_TABLE[b] != OFFICIAL[b] for b in OFFICIAL), 6)

    def test_a_cue_carrying_an_old_label_gets_the_official_colour(self):
        for bits, old_label in OLD_TABLE.items():
            cue = sync._cue({"start_seconds": 1.0, "state_bits": bits, "color": old_label}, old_label)
            self.assertEqual(cue["color_label"], OFFICIAL[bits], bits)
            self.assertEqual(cue["source_color_label"], old_label)  # kept only as information

    def test_plans_from_the_frozen_outputs_use_only_the_official_colours(self):
        loaders = ((sync.OLD_LIBRARY, sync.plans_from_old_library_all), (sync.DEV_PROJECTION, sync.plans_from_dev_projection))
        checked = 0
        for path, load in loaders:
            if not path.is_file():
                continue
            for plan in load():
                for cue in plan["cues"]:
                    table = OFFICIAL_HARM if cue.get("state_scheme") == "HARM" else OFFICIAL
                    if cue.get("state_bits") in table:
                        self.assertEqual(cue["color_label"], table[cue["state_bits"]], (plan.get("track"), cue))
                        checked += 1
        if checked == 0:
            self.skipTest("frozen outputs not present on this machine")

    def test_frontend_colour_system_matches_the_official_melody_table(self):
        """Mix Trainer games 5/6 (Color Meaning, Color Compatibility) teach the M/V/R scheme (2026-10-05) - the one
        the app's own Memory Cues actually use for a track with stored melody evidence, not the older H/V/R."""
        ts = (ROOT / "frontend" / "src" / "mix-trainer" / "shared" / "colorSystem.ts").read_text(encoding="utf-8")
        entries = re.findall(r"\{ name: '([A-Z]+)', hex: '#[0-9a-f]{6}', letters: \[([^\]]*)\] \}", ts)
        self.assertEqual(len(entries), 8)
        for name, letters in entries:
            on = set(re.findall(r"'([MVR])'", letters))
            bits = "".join("1" if letter in on else "0" for letter in "MVR")
            self.assertEqual(OFFICIAL_MVR[bits], name, bits)


if __name__ == "__main__":
    unittest.main()
