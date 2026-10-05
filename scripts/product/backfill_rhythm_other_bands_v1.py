"""Adds the three OTHER percussive bands (snare/clap, hats, shaker - docs/REVIEW_FLAGS_HUMAN_EAR_V1.md, flag 1
"Posible filtro de kick") to every library track that already has kick_bars.json but no ``other_bands_db`` yet.

Read-only on audio; never touches Rekordbox. The existing ``kick_db`` is kept exactly as it is - this only MERGES
the new bands into the SAME file (same schema, so backfill_rhythm_kick_bars_v1.py and every reader of kick_db alone
keep working unchanged whether or not a track has been through this script yet).

    python scripts/product/backfill_rhythm_other_bands_v1.py [--workers 3] [--limit N]

Same RAM note as backfill_rhythm_kick_bars_v1.py: each worker holds a whole track's HPSS decomposition in memory."""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "scripts" / "product", ROOT / "scripts" / "rekordbox_writers"):
    sys.path.insert(0, str(p))

from rhythm_kick_floor import KICK_BARS_DIR, load_kick_bars, load_other_bands, other_bands_bar_db  # noqa: E402


def _one(item):
    key, path, quads, folder = item
    dst = (folder / "kick_bars.json") if folder is not None else (KICK_BARS_DIR / f"{key}.json")
    doc = json.loads(dst.read_text(encoding="utf-8"))
    doc["other_bands_db"] = other_bands_bar_db(path, quads)
    dst.write_text(json.dumps(doc), encoding="utf-8")
    return key


def main(argv=None) -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--workers", type=int, default=3)
    a.add_argument("--limit", type=int, default=None)
    args = a.parse_args(argv)
    import vocal_questions as vq
    todo = []
    for c in vq.old_contexts() + vq.new_contexts():
        key = vq.context_key(c)
        folder = Path(c["native_path"]).parent if c["source"] == "new" else None
        quads = c["quadratures"]
        if load_kick_bars(key, quads, folder) is None:
            continue  # no kick data at all yet for this track - out of scope (backfill_rhythm_kick_bars_v1.py's job)
        if load_other_bands(key, quads, folder) is not None:
            continue  # already has the three bands
        if not Path(c["path"]).is_file():
            continue
        todo.append((key, c["path"], quads, folder))
    if args.limit is not None:
        todo = todo[: args.limit]
    print(f"{len(todo)} tracks with kick data but no other-bands data yet", flush=True)
    with ProcessPoolExecutor(args.workers) as ex:
        for i, key in enumerate(ex.map(_one, todo), 1):
            print(f"{i}/{len(todo)} {key}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
