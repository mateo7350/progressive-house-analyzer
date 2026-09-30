"""Computes the per-bar kick values (rhythm_kick_floor.kick_bar_db) for every library track that has none yet, into
output/rhythm_kick_bars_v1/<key>.json. Read-only on audio and on every existing analysis; never touches Rekordbox.
New Library tracks analyzed from 2026-09-30 on already have kick_bars.json in their own folder.

    python scripts/product/backfill_rhythm_kick_bars_v1.py [--workers 3]

Each worker holds a whole track's HPSS in memory (2-3 GB for a 7-minute track at its native sample rate): keep the
worker count low enough for the free RAM (3 was safe with ~13 GB free)."""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers"):
    sys.path.insert(0, str(p))

from rhythm_kick_floor import KICK_BARS_DIR, kick_bar_db, kick_bars_payload, load_kick_bars  # noqa: E402


def _one(item):
    key, path, quads = item
    dst = KICK_BARS_DIR / f"{key}.json"
    dst.write_text(json.dumps(kick_bars_payload(quads, kick_bar_db(path, quads))), encoding="utf-8")
    return key


def main(argv=None) -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--workers", type=int, default=3)
    args = a.parse_args(argv)
    import vocal_questions as vq
    todo = []
    for c in vq.old_contexts() + vq.new_contexts():
        key = vq.context_key(c)
        folder = Path(c["native_path"]).parent if c["source"] == "new" else None
        if Path(c["path"]).is_file() and load_kick_bars(key, c["quadratures"], folder) is None:
            todo.append((key, c["path"], c["quadratures"]))
    KICK_BARS_DIR.mkdir(parents=True, exist_ok=True)
    print(f"{len(todo)} tracks without kick values", flush=True)
    with ProcessPoolExecutor(args.workers) as ex:
        for i, key in enumerate(ex.map(_one, todo), 1):
            print(f"{i}/{len(todo)} {key}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
