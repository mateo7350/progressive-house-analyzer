"""plan_restamp_verify_v1 (2026-12-22): the reusable way to clean code in a file of the plans' code fingerprint
(track_fingerprint_v1.HARM_CODE_FILES) WITHOUT blindly re-stamping the stored plans.

Editing any of those files changes ``code_fingerprint``, so every stored plan turns "desactualizado". Before telling
the app "nothing changed, just re-stamp them" this command PROVES it:

  check   RECALCULATES every plan with the current code in an isolated sandbox (own plan store, a copy of the decisions,
          the feature cache hard-linked so nothing real is rewritten), then compares each recomputed plan with the real
          stored one BYTE FOR BYTE as canonical JSON, not counting the fingerprints block and ``computed_at``. It also
          checks that the only fingerprint that moved is ``code_fingerprint`` and that the real data was not touched.
          Writes output/restamp_verify_v1/<stamp>/report.json. Exit 0 only when EVERY plan is identical.
  accept  writes the RECOMPUTED plans into the real store, also when they differ from the stored ones (what a person looked
          at and approved): needs ``--mate-ok``, a copy of the whole real store first (output/restamp_verify_v1/<stamp>/
          real_plans_before), and only takes a plan whose audio/grid/decisions fingerprints still match; every write is read back.
  apply   re-stamps the REAL plans, and ONLY when: the report says identical, it was made for the code as it is now, the
          real plan files are exactly as they were when it was made, and ``--mate-ok`` is given (mate's explicit OK;
          this command never decides that). Without ``--mate-ok`` it only prints what it would do. Only plans the report
          proved identical are touched. Like `accept`, it copies the WHOLE real store first (real_plans_before) and reads
          every written plan back (2026-12-22: it used to skip both, and a real restamp was applied without the full copy).
          A write with no backup directory is refused by the function itself, not only by the command line.

If anything differs: nothing is re-stamped, the report lists the plans and what changed, and the answer is to stop and
look. Run with the interpreter that has librosa (.venv):

    python scripts/product/plan_restamp_verify_v1.py check [--baseline --old-rev <git rev before the cleanup>]
    python scripts/product/plan_restamp_verify_v1.py apply --mate-ok   # identical only
    python scripts/product/plan_restamp_verify_v1.py accept --mate-ok   # recomputed, differences approved
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

REPORT_ROOT = ROOT / "output" / "restamp_verify_v1"
IGNORED_KEYS = ("fingerprints", "computed_at")


# ----------------------------------------------------------------------------------------------------- pure parts
def plan_files(store: Path) -> list[Path]:
    return sorted(p for p in store.glob("*.json") if ".bak" not in p.name and not p.name.endswith(".tmp"))


def canonical(doc: dict) -> bytes:
    """The plan document without the fingerprints block and the timestamp, as stable bytes."""
    kept = {k: v for k, v in doc.items() if k not in IGNORED_KEYS}
    return json.dumps(kept, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def only_code_fingerprint_moved(real_fp: dict | None, new_fp: dict | None) -> bool:
    if real_fp is None or new_fp is None:
        return real_fp == new_fp
    keys = set(real_fp) | set(new_fp)
    return all(real_fp.get(k) == new_fp.get(k) for k in keys if k != "code_fingerprint")


def store_state(store: Path) -> dict[str, str]:
    """sha256 of every plan file: proves later that nothing real moved between the check and the apply."""
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in plan_files(store)}


def compare_stores(real: Path, sandbox: Path, in_batch: set[str] | None = None) -> list[dict]:
    """One result per real plan: identical / differs / missing_in_sandbox, plus whether only the code fingerprint moved.
    A real plan the batch never recalculates (a duplicate of another track, deduped by audio identity) is
    ``not_in_batch``: it cannot be proven identical, so it is listed and never re-stamped."""
    out = []
    for p in plan_files(real):
        cid = p.stem
        if in_batch is not None and cid not in in_batch:
            out.append({"content_id": cid, "result": "not_in_batch"})
            continue
        r = json.loads(p.read_text(encoding="utf-8"))
        s_path = sandbox / p.name
        if not s_path.is_file():
            out.append({"content_id": cid, "result": "missing_in_sandbox"})
            continue
        s = json.loads(s_path.read_text(encoding="utf-8"))
        same = canonical(r) == canonical(s)
        fp_ok = only_code_fingerprint_moved(r.get("fingerprints"), s.get("fingerprints"))
        entry = {"content_id": cid, "result": "identical" if same and fp_ok else "differs", "fingerprints_ok": fp_ok}
        if not same:
            entry["changed_keys"] = sorted(k for k in set(r) | set(s) if k not in IGNORED_KEYS and r.get(k) != s.get(k))
        out.append(entry)
    return out


def all_identical(results: list[dict]) -> bool:
    """Every plan the batch recalculated is identical (and at least one was)."""
    judged = [r for r in results if r["result"] != "not_in_batch"]
    return bool(judged) and all(r["result"] == "identical" for r in judged)


def refusal(report: dict, real: Path, new_code_fp: str, mate_ok: bool) -> str | None:
    """Why `apply` must not write (None = it may)."""
    if not report.get("identical"):
        return "the report is not identical: nothing is re-stamped, look at the differences first"
    if report.get("new_code_fingerprint") != new_code_fp:
        return "the report was made for different code than the code that is there now: run check again"
    if report.get("real_plans_state") != store_state(real):
        return "the real plan files changed since the report was made: run check again"
    if not report.get("real_data_untouched", False):
        return "the check itself touched real data: it is not trusted"
    if not mate_ok:
        return "mate's OK (--mate-ok) is required to write"
    return None


def restamp(real: Path, verified: set[str], new_code_fp: str, apply: bool, backup_dir: Path | None = None) -> dict:
    """Moves ``code_fingerprint`` of every VERIFIED-identical real plan to `new_code_fp`. Nothing else in the document
    changes. "Identical" already means the recomputed plan equals the stored one in everything but the code fingerprint
    (compare_stores), so a plan that was stale for another reason is never in `verified`. A plan that is not verified is
    counted and left alone. This is the ONLY way a stored plan gets a new code fingerprint without being recomputed: the
    recomputation happened, in the sandbox, and matched. A real write (apply=True) needs `backup_dir`: the whole store is
    copied there before the first write and every written plan is read back after (same guarantee as accept_plans)."""
    import harm_plan_store_v1 as hps
    if apply:
        if backup_dir is None:
            raise ValueError("a backup directory is required to write")
        if Path(backup_dir).exists():
            raise ValueError("the backup directory already exists: nothing is written")
        shutil.copytree(real, backup_dir)
    done, skipped, expected = [], [], {}
    for p in plan_files(real):
        if p.stem not in verified:
            skipped.append(p.stem)
            continue
        doc = json.loads(p.read_text(encoding="utf-8"))
        fps = doc.get("fingerprints")
        if not fps:
            skipped.append(p.stem)
            continue
        new_fps = {**fps, "code_fingerprint": new_code_fp}
        if apply:
            expected[p.stem] = {**doc, "fingerprints": new_fps}
            hps._write(p.stem, expected[p.stem], real)
        done.append(p.stem)
    readback_ok = all(hps.load(cid, real) == d for cid, d in expected.items()) if apply else None
    return {"restamped": done, "left_alone": skipped, "applied": apply, "backup": str(backup_dir) if apply else None,
            "readback_ok": readback_ok}


def accept_refusal(report: dict, real: Path, new_code_fp: str, mate_ok: bool) -> str | None:
    """Why `accept` must not write (None = it may). Unlike `apply`, the report does NOT have to be identical: accepting is
    for the case where the recomputed plans differ and the differences were looked at (and approved) by a person."""
    if report.get("batch", {}).get("n_errors"):
        return "the recompute had errors: nothing is accepted"
    if report.get("new_code_fingerprint") != new_code_fp:
        return "the report was made for different code than the code that is there now: run check again"
    if report.get("real_plans_state") != store_state(real):
        return "the real plan files changed since the report was made: run check again"
    if not report.get("real_data_untouched", False):
        return "the check itself touched real data: it is not trusted"
    if not mate_ok:
        return "mate's OK (--mate-ok) is required to write"
    return None


def accept_plans(real: Path, sandbox: Path, results: list[dict], new_code_fp: str, decisions_fp_of, apply: bool,
                 backup_dir: Path | None = None) -> dict:
    """Replaces the real stored plans with the ones RECOMPUTED in the sandbox (recompute -> compare -> accept).
    A plan is accepted only when the recompute moved nothing but the code fingerprint among the fingerprints (same audio, same
    grid), carries the code fingerprint of the code that is there now, and its decisions fingerprint is still what the real
    decisions give today (a decision answered since the check means the recompute is old). Before writing, the whole real store
    is copied to `backup_dir`; each write keeps harm_plan_store_v1's atomic write and .bak; every written plan is read back
    and compared with the sandbox document."""
    import harm_plan_store_v1 as hps
    todo, left = [], []
    for r in results:
        cid = r["content_id"]
        if r["result"] not in ("identical", "differs") or not r.get("fingerprints_ok"):
            left.append({"content_id": cid, "why": r["result"] if r["result"] != "differs" else "another fingerprint moved"})
            continue
        doc = json.loads((sandbox / f"{cid}.json").read_text(encoding="utf-8"))
        fps = doc.get("fingerprints") or {}
        if fps.get("code_fingerprint") != new_code_fp:
            left.append({"content_id": cid, "why": "recomputed with other code"})
        elif fps.get("decisions_fingerprint") != decisions_fp_of(cid):
            left.append({"content_id": cid, "why": "a decision changed since the check"})
        else:
            todo.append((cid, doc))
    out = {"accepted": [c for c, _ in todo], "left_alone": left, "applied": apply, "backup": None, "readback_ok": None}
    if not apply:
        return out
    if backup_dir is None:
        raise ValueError("a backup directory is required to write")
    shutil.copytree(real, backup_dir)
    for cid, doc in todo:
        hps._write(cid, doc, real)
    out["backup"] = str(backup_dir)
    out["readback_ok"] = all(hps.load(cid, real) == doc for cid, doc in todo)
    return out


def install_old_code(rev: str) -> list[str]:
    """Makes the files of tf.HARM_CODE_FILES that changed since git revision `rev` load AS THEY WERE at `rev` (an in-memory
    module per file, registered before anything imports it). Used for the baseline: what did the code BEFORE the cleanup
    compute? Returns the module names replaced. Nothing on disk changes."""
    import subprocess
    import types
    import track_fingerprint_v1 as tf
    replaced = []
    for rel in tf.HARM_CODE_FILES:
        old = subprocess.run(["git", "show", f"{rev}:{rel}"], cwd=ROOT, capture_output=True)
        if old.returncode != 0:
            continue
        now = (ROOT / rel).read_bytes()
        if old.stdout.replace(b"\r\n", b"\n") == now.replace(b"\r\n", b"\n"):
            continue
        name = Path(rel).stem
        module = types.ModuleType(name)
        module.__file__ = str(ROOT / rel)
        sys.modules[name] = module
        exec(compile(old.stdout.decode("utf-8"), f"{rev}:{rel}", "exec"), module.__dict__)  # noqa: S102 - our own code from git
        replaced.append(name)
    return replaced


def load_old_code(rev: str, cache: Path, probe: Path):
    """The whole plan code as it was at `rev`, pointed at the sandbox's caches. Returns (replaced, batch, cache, probe)
    modules. Everything is dropped first and installed twice, so no module keeps a reference to the code of today: until
    2026-12-26 the batch was read again from disk after installing, ran new against old and failed on 213 plans."""
    import importlib
    import track_fingerprint_v1 as tf
    for rel in tf.HARM_CODE_FILES:
        sys.modules.pop(Path(rel).stem, None)
    replaced = install_old_code(rev)
    install_old_code(rev)
    hlb, hfc, ap = (importlib.import_module(n) for n in ("harm_library_batch_v1", "harm_feature_cache_v1", "audio_probe"))
    hfc.DEFAULT_CACHE_DIR, ap.CACHE = cache, probe
    return replaced, hlb, hfc, ap


# ------------------------------------------------------------------------------------------------------ the sandbox
def _tree_state(path: Path) -> dict[str, tuple[int, int]]:
    return {str(p.relative_to(path)): (p.stat().st_size, p.stat().st_mtime_ns) for p in sorted(path.rglob("*")) if p.is_file()}


def _link_tree(src: Path, dst: Path) -> None:
    for p in src.rglob("*"):
        if p.is_file():
            target = dst / p.relative_to(src)
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(p, target)  # hard link: no copy, and a later write goes to a NEW file, never into the original
            except OSError:
                shutil.copy2(p, target)


def _sandbox_batch(hlb, hfc, ap, pdp, sbx: Path, only: list[str] | None, name: str) -> tuple[Path, dict]:
    store, logs, decisions = sbx / name / "plans", sbx / name / "logs", sbx / name / "decisions"
    for d in (store, logs):
        d.mkdir(parents=True, exist_ok=True)
    shutil.copytree(pdp.HUMAN_DECISIONS_DIR, decisions)
    batch = hlb.run_batch(only_content_ids=only, store_dir=store, log_dir=logs, decisions_dir=decisions,
                          lock_path=sbx / name / "batch.lock")
    return store, batch


def run_check(old_rev: str, only: list[str] | None = None, baseline: bool = False) -> dict:
    """`baseline`: ALSO recompute with the code as it was at `old_rev` and compare the two recomputations, which tells
    apart "the cleanup changed a plan" from "the stored plan already differed from what the old code computes"."""
    os.environ["PHA_REAL_DATA_ACCESS"] = "1"   # reads of the real stores; every WRITE below goes to explicit sandbox paths
    import harm_feature_cache_v1 as hfc
    import audio_probe as ap
    import pha_data_paths_v1 as pdp
    import track_fingerprint_v1 as tf

    real_plans = pdp.HARM_PLAN_STORE_DIR
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sbx = Path(os.environ.get("PHA_VERIFY_SANDBOX_ROOT", "C:/phc")) / f"restamp_verify_{stamp}"
    cache = sbx / "feature_cache"
    sbx.mkdir(parents=True, exist_ok=True)
    _link_tree(hfc.DEFAULT_CACHE_DIR, cache)
    probe = sbx / "audio_probe.json"
    if ap.CACHE.is_file():
        shutil.copy2(ap.CACHE, probe)
    real_cache = hfc.DEFAULT_CACHE_DIR
    hfc.DEFAULT_CACHE_DIR, ap.CACHE = cache, probe

    watched = {"harm_plans": real_plans, "human_decisions": pdp.HUMAN_DECISIONS_DIR, "harm_feature_cache": real_cache,
               "rekordbox_write_snapshots": pdp.REKORDBOX_WRITE_SNAPSHOT_DIR}
    before = {k: _tree_state(v) for k, v in watched.items() if v.is_dir()}
    state_before = store_state(real_plans)
    new_fp = tf.code_fingerprint()

    import harm_library_batch_v1 as hlb
    new_store, batch = _sandbox_batch(hlb, hfc, ap, pdp, sbx, only, "new_code")
    in_batch = {e["content_id"] for e in hlb._canonical_index(new_store)}
    results = compare_stores(real_plans, new_store, in_batch)
    base_results, base_info = None, None
    if baseline:
        replaced, hlb_old, hfc_old, ap_old = load_old_code(old_rev, cache, probe)
        base_store, base_batch = _sandbox_batch(hlb_old, hfc_old, ap_old, pdp, sbx, only, "old_code")
        base_results = compare_stores(base_store, new_store)             # old-code recompute vs new-code recompute
        vs_real = [r for r in compare_stores(real_plans, base_store, in_batch) if not only or r["content_id"] in set(only)]
        base_info = {"modules_loaded_as_they_were": replaced, "batch": {k: base_batch[k] for k in ("total", "counts", "n_errors")},
                     "old_code_vs_new_code_identical": all_identical(base_results),
                     "n_old_vs_new_differing": sum(r["result"] != "identical" for r in base_results),
                     "n_real_vs_old_code_differing": sum(r["result"] not in ("identical", "not_in_batch") for r in vs_real),
                     "old_vs_new_differences": [r for r in base_results if r["result"] != "identical"][:30]}
    if only:
        results = [r for r in results if r["content_id"] in set(only)]
    after = {k: _tree_state(v) for k, v in watched.items() if v.is_dir()}
    report = {"stamp": stamp, "old_rev": old_rev, "new_code_fingerprint": new_fp,
              "sandbox": str(sbx), "batch": {k: batch[k] for k in ("total", "counts", "n_errors")},
              "n_plans": len(results), "n_identical": sum(r["result"] == "identical" for r in results),
              "n_not_in_batch": sum(r["result"] == "not_in_batch" for r in results),
              "identical": all_identical(results) and batch["n_errors"] == 0,
              "baseline": base_info,
              "real_data_untouched": before == after and state_before == store_state(real_plans),
              "real_plans_state": state_before, "results": results}
    out = REPORT_ROOT / stamp
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (REPORT_ROOT / "latest.json").write_text(json.dumps({"path": str(out / "report.json")}), encoding="utf-8")
    report["report_path"] = str(out / "report.json")
    return report


def summary(report: dict) -> str:
    bad = [r for r in report["results"] if r["result"] != "identical"]
    lines = [f"plans compared: {report['n_plans']}  identical: {report['n_identical']}  not recalculated by the batch (duplicates): "
             f"{report['n_not_in_batch']}  differing/missing: {len(bad) - report['n_not_in_batch']}",
             f"batch errors: {report['batch']['n_errors']}   real data untouched: {report['real_data_untouched']}",
             *( [f"BASELINE (code before the cleanup vs code now): identical={report['baseline']['old_code_vs_new_code_identical']}, "
                f"{report['baseline']['n_old_vs_new_differing']} plans differ between the two recomputations; stored plans that "
                f"already differ from what the OLD code computes: {report['baseline']['n_real_vs_old_code_differing']}"]
                if report.get("baseline") else [] ),
             f"VERDICT: {'IDENTICAL - ask mate for the OK, then apply' if report['identical'] else 'NOT IDENTICAL - stop, nothing is re-stamped'}"]
    lines += [f"  {r['content_id']}: {r['result']} {r.get('changed_keys', '')}" for r in bad[:30]]
    return "\n".join(lines)


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap_ = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap_.add_argument("command", choices=("check", "apply", "accept"))
    ap_.add_argument("--old-rev", default="HEAD", help="git revision of the code BEFORE the cleanup (only for --baseline)")
    ap_.add_argument("--baseline", action="store_true", help="check: also recompute with the code as it was at --old-rev")
    ap_.add_argument("--content-id", action="append", default=None, help="check only these plans (a trial run)")
    ap_.add_argument("--report", type=Path, default=None, help="apply: the report to trust (default: the latest)")
    ap_.add_argument("--mate-ok", action="store_true", help="apply: mate's explicit OK to write the real plans")
    args = ap_.parse_args(argv)
    if args.command == "check":
        report = run_check(args.old_rev, args.content_id, args.baseline)
        print(summary(report))
        print("report:", report["report_path"])
        return 0 if report["identical"] else 1
    os.environ["PHA_REAL_DATA_ACCESS"] = "1"
    import pha_data_paths_v1 as pdp
    import track_fingerprint_v1 as tf
    if args.command == "accept":
        path = args.report or Path(json.loads((REPORT_ROOT / "latest.json").read_text(encoding="utf-8"))["path"])
        report = json.loads(path.read_text(encoding="utf-8"))
        why = accept_refusal(report, pdp.HARM_PLAN_STORE_DIR, tf.code_fingerprint(), args.mate_ok)
        if why is not None and not (why.startswith("mate's OK") and args.mate_ok is False):
            print("REFUSED:", why)
            return 2
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        result = accept_plans(pdp.HARM_PLAN_STORE_DIR, Path(report["sandbox"]) / "new_code" / "plans", report["results"],
                              tf.code_fingerprint(), tf.decisions_fingerprint, apply=args.mate_ok,
                              backup_dir=REPORT_ROOT / stamp / "real_plans_before" if args.mate_ok else None)
        print(("APPLIED" if args.mate_ok else "DRY RUN (add --mate-ok to write)") + f": {len(result['accepted'])} plans accepted, "
              f"{len(result['left_alone'])} left alone, backup: {result['backup']}, readback ok: {result['readback_ok']}")
        for r in result["left_alone"][:30]:
            print("  left alone:", r)
        return 0 if result["readback_ok"] in (None, True) else 3
    path = args.report or Path(json.loads((REPORT_ROOT / "latest.json").read_text(encoding="utf-8"))["path"])
    report = json.loads(path.read_text(encoding="utf-8"))
    new_fp = tf.code_fingerprint()
    why = refusal(report, pdp.HARM_PLAN_STORE_DIR, new_fp, args.mate_ok)
    if why is not None and not (why.startswith("mate's OK") and args.mate_ok is False):
        print("REFUSED:", why)
        return 2
    verified = {r["content_id"] for r in report["results"] if r["result"] == "identical"}
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    result = restamp(pdp.HARM_PLAN_STORE_DIR, verified, new_fp, apply=args.mate_ok,
                     backup_dir=REPORT_ROOT / stamp / "real_plans_before" if args.mate_ok else None)
    print(("APPLIED" if args.mate_ok else "DRY RUN (add --mate-ok to write)") + f": {len(result['restamped'])} plans re-stamped, "
          f"{len(result['left_alone'])} left alone, backup: {result['backup']}, readback ok: {result['readback_ok']}")
    return 0 if result["readback_ok"] in (None, True) else 3


if __name__ == "__main__":
    sys.exit(main())
