"""Compute the cue plan of tracks PHA analysed that have none yet (a Discover import once Rekordbox has analysed it).

Before this, nothing in the app ever did it: plans only existed for tracks somebody had run the batch for by hand.
The app's plan poller (frontend/devserver/harmPlanPoller.ts) calls this with the candidates it sees in the registry.

Run under .venv-rekordbox-audit. Reads Rekordbox (also while it is open), never writes it. For each track: export
its real grid, add it to the batch's index, then recompute that one track with harm_library_batch_v1 (.venv).
A track that already has a stored plan record - also a failed one - is left alone unless --refresh asks to bring its stale
plan up to date (the grid is read again first).

    python scripts/product/harm_plan_new_v1.py --content-id ID [--content-id ID ...] [--refresh]
prints one JSON line: {"ok", "computed": [ids], "failed": [{"contentId", "reason"}], "waiting": [{...}], "skipped": [ids]}

    python scripts/product/harm_plan_new_v1.py --list
prints {"ok", "pending": [ids], "stale": [ids]}. stale: new music whose stored plan is out of date (recalc_baseline_v1).
pending: every track PHA analysed that has no plan record, whether PHA imported it or mate added it
to Rekordbox by hand (the poller's own registry check only sees the first kind).
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
import plan_stages_v1 as stages  # noqa: E402
from texts_v1 import TXT  # noqa: E402

os.environ.setdefault("PHA_REAL_DATA_ACCESS", "1")  # a real entry point, like review_api - before anything reads it

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))


@contextmanager
def _index_turn(cache_dir: Path):
    """Waits for its turn to change the grid index: several tracks are calculated at once."""
    import harm_write_v1 as hw
    lock = cache_dir / "index.lock"
    deadline = time.monotonic() + 60
    while True:
        try:
            hw.acquire_lock(lock)
            break
        except hw.AnotherRunInProgress:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)
    try:
        yield
    finally:
        hw.release_lock(lock)


def upsert_index(entry: dict, cache_dir: Path) -> None:
    """Adds (or replaces) one track in the grid index the batch reads its universe from."""
    with _index_turn(cache_dir):
        _upsert_index(entry, cache_dir)


def _upsert_index(entry: dict, cache_dir: Path) -> None:
    path = cache_dir / "index.json"
    doc = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"tracks": []}
    doc["tracks"] = [t for t in doc["tracks"] if str(t.get("content_id")) != str(entry["content_id"])] + [entry]
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def pending_ids(known: list[dict], has_record, has_voice) -> list[str]:
    """The same tracks the screen reports as analysed and without a plan: what still has to be computed."""
    out: list[str] = []
    for t in known:
        cid, path = str(t.get("content_id") or ""), t.get("path")
        if cid and cid not in out and not has_record(cid) and path and Path(path).is_file() and has_voice(path):
            out.append(cid)
    return out


def stale_ids(known: list[dict], baseline: set[str], has_record, is_stale) -> list[str]:
    """New music (not in the baseline) whose stored plan no longer matches: brought up to date in the background."""
    out: list[str] = []
    for t in known:
        cid, path = str(t.get("content_id") or ""), t.get("path")
        if cid and cid not in out and cid not in baseline and has_record(cid) and path and Path(path).is_file() and is_stale(cid, path):
            out.append(cid)
    return out


def warm_audio(content_id: str) -> None:
    """The heavy half, without the batch lock, so several tracks run it at once (harm_library_batch_v1 --warm, .venv).
    Its stage lines go straight to our stderr. A failure here is not reported: the plan step computes what is missing
    and says what is wrong."""
    import review_questions_v1 as rqv
    subprocess.run([str(rqv.DEFAULT_VENV_PYTHON), str(rqv.DEFAULT_BATCH_SCRIPT), "--warm", "--content-id", content_id],
                   stdout=subprocess.DEVNULL, check=False)


def compute(content_ids: list[str], known: list[dict], has_record, has_voice, export, recompute, cache_dir: Path,
            refresh: bool = False, warm=None) -> dict:
    """Pure orchestration (every external thing is passed in, so it is testable without Rekordbox or audio)."""
    by_id = {str(t["content_id"]): t for t in known if t.get("content_id")}
    out = {"ok": True, "computed": [], "failed": [], "waiting": [], "skipped": []}
    for cid in [str(c) for c in content_ids]:
        t = by_id.get(cid)
        if t is None or (has_record(cid) and not refresh):
            out["skipped"].append(cid)
            continue
        if not t.get("path") or not Path(t["path"]).is_file():
            out["failed"].append({"contentId": cid, "reason": TXT.harm_plan_new_v1.falta_el_archivo_de_audio})
            continue
        if not has_record(cid) and not has_voice(t["path"]):  # a stored plan already had its voice evidence
            out["failed"].append({"contentId": cid, "reason": TXT.harm_plan_new_v1.pha_no_tiene_el_analisis})
            continue
        exported = export(cid)
        if not exported["hasGrid"]:
            out["waiting"].append({"contentId": cid, "reason": exported["reason"]})  # Rekordbox has not analysed it yet
            continue
        upsert_index({"content_id": cid, "track": t["track"], "path": t["path"], "source": t["source"],
                      "hasGrid": True, "reason": None}, cache_dir)
        if warm:
            warm(cid)
        with stages.stage(cid, "cues"):
            done = recompute(cid)
        if done["ok"] and has_record(cid):
            out["computed"].append(cid)
        else:
            out["failed"].append({"contentId": cid, "reason": (done.get("stderr") or done.get("stdout") or TXT.harm_plan_new_v1.el_calculo_no_dejo_ningun)[-500:]})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    what = parser.add_mutually_exclusive_group(required=True)
    what.add_argument("--content-id", action="append")
    what.add_argument("--list", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()

    import forgotten_tracks as ft
    import harm_grid_export_v1 as hgx
    import harm_plan_store_v1 as hps
    import recalc_baseline_v1 as rcb
    import track_fingerprint_v1 as tf
    import rekordbox_sync as sync
    import review_api as api
    import review_questions_v1 as rqv
    import vocal_questions as vq

    db_path = sync.db_path_or_default(None)
    Rekordbox6Database, tables, _ = sync._db_modules()
    db = Rekordbox6Database(path=str(db_path), db_dir=str(db_path.parent))
    try:
        known = api.hrv.known_tracks(sync, ft.forgotten_keys(), api._dedupe_by_path,
                                     content_id_by_path=api.hrv.content_ids_by_path(db.session, tables))
    finally:
        db.session.close()
        engine = getattr(db, "engine", None)
        if engine is not None:
            engine.dispose()
    hgx.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if args.list:
        def is_stale(cid: str, path: str) -> bool:
            exported = hgx.export_single(cid)  # the grid as Rekordbox has it now
            if not exported["hasGrid"]:
                return False
            grid = json.loads((hgx.CACHE_DIR / f"{cid}.json").read_text(encoding="utf-8"))["grid"]
            return hps.status(cid, tf.compute_fingerprints(cid, path, grid))["status"] == hps.DESACTUALIZADO

        has_record = lambda cid: hps.load(cid) is not None  # noqa: E731
        print(json.dumps({"ok": True,
                          "pending": pending_ids(known, has_record=has_record, has_voice=lambda p: vq.new_library_native_file(p) is not None),
                          "stale": stale_ids(known, rcb.ensure(), has_record, is_stale)}))
        return 0
    result = compute(args.content_id, known, has_record=lambda cid: hps.load(cid) is not None,
                     has_voice=lambda p: vq.new_library_native_file(p) is not None,
                     export=hgx.export_single, recompute=rqv.recompute_one_track, cache_dir=hgx.CACHE_DIR, refresh=args.refresh,
                     warm=warm_audio)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import perf_counters_v1 as perf  # sys.path already points at rekordbox_writers
    with perf.command("plan-new"):
        code = main()
    raise SystemExit(code)
