"""loop_inputs_build_v1 (2026-12-23): the data the loop playlists are judged with, made by the app itself.

For every stored plan it runs loop_inputs_v1 over the chroma the plan run left in data/harm_feature_cache (no audio is
analysed) and keeps the result in output/loop_inputs_v1/inputs.json. An entry is kept while its plan (``computed_at``) and
the code that judges it are the same; anything else is made again. Writes only that file.

``pending`` needs no audio library, so the review API (pyrekordbox interpreter) can ask it and then run this file with the
audio interpreter:

    python scripts/product/loop_inputs_build_v1.py [--out FILE]
prints one JSON line: {"computed": n, "kept": n}
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pickle
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
if __name__ == "__main__":  # a real entry point, like review_api: before anything reads it (never on import)
    os.environ.setdefault("PHA_REAL_DATA_ACCESS", "1")

import pha_data_paths_v1 as pdp  # noqa: E402

INPUTS = ROOT / "output" / "loop_inputs_v1" / "inputs.json"
CODE_FILES = ("loop_inputs_build_v1.py", "loop_inputs_v1.py", "harmonic_compat_color_v1.py")

NO_PLAN, BLOCKED, NO_CACHE, UNREADABLE = "sin_plan", "bloqueado", "sin_cache", "error"
RETRIED = (NO_CACHE, UNREADABLE)   # can fix themselves without the plan changing, so they are tried again


def code_stamp() -> str:
    here = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for name in CODE_FILES:
        digest.update((here / name).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


def plan_files(plans_dir: Path | None = None) -> dict[str, Path]:
    directory = plans_dir or pdp.HARM_PLAN_STORE_DIR
    return {p.stem: p for p in sorted(directory.glob("*.json")) if ".bak" not in p.name}


def plan_stamp(content_id: str, plans_dir: Path | None = None) -> str | None:
    path = (plans_dir or pdp.HARM_PLAN_STORE_DIR) / f"{content_id}.json"
    return json.loads(path.read_text(encoding="utf-8")).get("computed_at") if path.is_file() else None


def load_entries(path: Path | None = None) -> dict[str, dict]:
    """{content id: entry}; empty when the file is missing or unreadable (it is only a cache: it is made again)."""
    path = path or INPUTS
    try:
        return {str(t["content_id"]): t for t in json.loads(path.read_text(encoding="utf-8"))}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _current(entry: dict | None, stamp: str | None, code: str) -> bool:
    return (entry is not None and entry.get("code") == code and entry.get("plan_computed_at") == stamp
            and entry.get("skipped") not in RETRIED)


def pending(path: Path | None = None, plans_dir: Path | None = None) -> list[str]:
    """Content ids whose stored plan has no up to date entry."""
    entries, code = load_entries(path), code_stamp()
    return [cid for cid in plan_files(plans_dir) if not _current(entries.get(cid), plan_stamp(cid, plans_dir), code)]


def load_cached_track(audio_sha256: str):
    import harm_feature_cache_v1 as hfc
    path = hfc.cache_dir() / f"track_{hfc._key(hfc.track_key(audio_sha256))}.pkl"
    return pickle.loads(path.read_bytes()) if path.is_file() else None


def sections_state(content_id: str) -> dict:
    """complete = the 4 transitions are answered (marcado / no_existe) and none is waiting to be re-marked."""
    import human_decisions_v1 as hd
    dec = hd.section_decisions(content_id)
    answered = {t: (d or {}).get("answer") for t, d in dec.items()}
    complete = all(a in hd.SECCION_ANSWERS for a in answered.values()) and hd.sections_to_remark(content_id) is None
    main = None
    b, m = dec.get("buildup_main"), dec.get("main_builddown")
    if b and m and b.get("answer") == "marcado" and m.get("answer") == "marcado":
        main = [float(b["seconds"]), float(m["seconds"])]
    return {"answers": answered, "complete": complete, "main": main}


def track_inputs(path: Path) -> dict:
    """The entry of one stored plan record: its quadratures judged, or why they cannot be (``skipped``)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    plan, cid = data.get("plan"), str(data["content_id"])
    base = {"content_id": cid, "plan_computed_at": data.get("computed_at")}
    if data.get("blocked_info") or (plan and plan.get("blocked")):   # waiting for an answer: the record holds no plan
        return {**base, "skipped": BLOCKED}
    if not plan or not plan.get("rows"):
        return {**base, "skipped": NO_PLAN}
    track = load_cached_track(data["fingerprints"]["audio_sha256"])
    if track is None:
        return {**base, "skipped": NO_CACHE}
    import loop_inputs_v1 as li
    quads, mismatch = [], 0
    for r in plan["rows"]:
        bits = r["state_bits"]
        voice = bits[1] == "1"
        rec = li.quadrature_inputs(track, r["quadrature"], r["start_seconds"], r["end_seconds"], voice)
        stored = r.get("voice_arc", "0") if voice else bits[0]
        if stored != rec["digit"]:
            rec["differs_from_plan"] = {"plan": stored, "now": rec["digit"]}
            mismatch += 1
        quads.append(rec)
    return {**base, "sections": sections_state(cid), "quadratures": quads, "mismatch": mismatch}


def refresh(path: Path | None = None, plans_dir: Path | None = None) -> dict:
    """Makes the pending entries and writes the file again (atomically). One broken track never stops the others."""
    path = path or INPUTS
    old, code = load_entries(path), code_stamp()
    out, computed, kept = [], 0, 0
    for cid, plan_path in plan_files(plans_dir).items():
        entry = old.get(cid)
        stamp = plan_stamp(cid, plans_dir)
        if _current(entry, stamp, code):
            kept += 1
        else:
            try:
                entry = track_inputs(plan_path)
            except Exception as exc:  # noqa: BLE001 - reported on the entry, shown by the panel
                entry = {"content_id": cid, "plan_computed_at": stamp, "skipped": UNREADABLE, "detail": repr(exc)[:300]}
            entry["code"] = code
            computed += 1
        out.append(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(path)
    return {"computed": computed, "kept": kept}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=INPUTS)
    args = parser.parse_args()
    print(json.dumps(refresh(args.out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
