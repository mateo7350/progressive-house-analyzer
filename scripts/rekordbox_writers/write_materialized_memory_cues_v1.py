"""DEPRECATED: delegates to ``rekordbox_sync`` (the single Rekordbox writer).

Reason: this script wrote ``start_seconds`` as InMsec with no PQTZ snap (cues
landed ~24 ms late vs. the Rekordbox grid) and trusted the plan's own colour
labels. ``rekordbox_sync`` snaps every cue to PQTZ, blocks non-canonical
colours, and reads back delta == 0. Its previous test/batch modes are gone.

Usage: python rekordbox_sync.py --source old [--write]
"""
from __future__ import annotations

import sys

from rekordbox_sync import main

if __name__ == "__main__":
    sys.stderr.write("DEPRECATED: write_materialized_memory_cues_v1 -> rekordbox_sync (dry-run unless --write)\n")
    main(["--source", "old", *sys.argv[1:]])
