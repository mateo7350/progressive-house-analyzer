"""Fabricates track STATES on a quality-gate SANDBOX copy (never on real data) so the contract sample covers states the
real library does not happen to contain. Refuses to run anywhere that is not a sandbox built by
make_gate_sandbox_v1.py (it looks for the ``.gate_sandbox`` marker next to ``scripts/``).

  python fabricate_gate_states_v1.py block   <contentId> <donorBlockedContentId>   # plan -> BLOQUEADO (compás sin resolver)
  python fabricate_gate_states_v1.py donor                                         # a content id whose plan IS blocked (for `block`)
  python fabricate_gate_states_v1.py unplan  <contentId>                           # plan removed -> pendiente de reanálisis
  python fabricate_gate_states_v1.py nocues  <contentId>                           # vigente plan with 0 projected cues
  python fabricate_gate_states_v1.py stale   <contentId>                           # same plan, marked as computed by older code
  python fabricate_gate_states_v1.py cuedelete <contentId>                         # one cue removed by the person
  python fabricate_gate_states_v1.py gridoffset <contentId>                        # a plan whose kicks sit 115 ms before the grid (stale, so fix-grid recomputes it)
  python fabricate_gate_states_v1.py recompute <contentId>                         # plan thrown away and computed again
  python fabricate_gate_states_v1.py livecues <contentId>                          # cues in the sandbox master.db copy
  python fabricate_gate_states_v1.py movehotcue <contentId> <pad> <ms>             # the user moves a hot cue in "Rekordbox"
  python fabricate_gate_states_v1.py undo    <contentId>                           # undo the last write of that track

Each operation prints one JSON object. Run it with APPDATA pointing at the sandbox (make_gate_sandbox_v1.sandbox_env)."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / ".gate_sandbox").is_file():
    print(json.dumps({"ok": False, "error": "NOT_A_SANDBOX", "message": f"{ROOT} is not a quality-gate sandbox; refusing to touch it."}))
    sys.exit(3)
if os.environ.get("PHA_REAL_DATA_ACCESS") == "1":
    # pha_data_paths_v1 would point at ROOT/data (the sandbox's own) - fine - but never let a stray real-data flag leak in
    pass
os.environ["PHA_REAL_DATA_ACCESS"] = "1"  # = "use ROOT/data", and ROOT is the sandbox (checked above)
for sub in ("scripts/product", "scripts/rekordbox_writers", "src"):
    sys.path.insert(0, str(ROOT / sub))

import harm_plan_store_v1 as hps  # noqa: E402
import harm_write_v1 as hw  # noqa: E402
import rekordbox_sync as rs  # noqa: E402


def main(argv: list[str]) -> dict:
    op = argv[0]
    if op == "donor":
        for path in sorted(hps.store_dir().glob("*.json")):
            doc = hps.load(path.stem) if ".bak." not in path.name else None
            if doc and doc.get("blocked_info"):
                return {"ok": True, "op": op, "contentId": path.stem}
        return {"ok": False, "error": "NO_DONOR", "message": "no plan with blocked_info in this store"}
    cid = argv[1]
    if op == "block":
        donor = hps.load(argv[2])
        info = (donor or {}).get("blocked_info")
        mine = hps.load(cid)
        if not info or not mine:
            return {"ok": False, "error": "BAD_ARGS", "message": "donor has no blocked_info or the track has no plan"}
        hps.save_blocked(cid, info, mine["fingerprints"])
        return {"ok": True, "op": op, "contentId": cid, "status": hps.load(cid) and "blocked saved"}
    if op == "unplan":
        path = hps.store_dir() / f"{cid}.json" if hasattr(hps, "store_dir") else None
        path = path or (ROOT / "data" / "harm_plans" / f"{cid}.json")
        path.unlink()
        return {"ok": True, "op": op, "contentId": cid}
    if op == "stale":
        # the plan as it is, but computed by "other code": PHA must call it out of date
        doc = hps.load(cid)
        hps.save_plan(cid, doc["plan"], {**doc["fingerprints"], "code_fingerprint": "gate-stale"})
        return {"ok": True, "op": op, "contentId": cid}
    if op == "nocues":
        doc = hps.load(cid)
        plan = doc["plan"]
        plan["projected_cues"] = []
        plan["rows"] = []
        hps.save_plan(cid, plan, doc["fingerprints"])
        return {"ok": True, "op": op, "contentId": cid}
    if op == "cuedelete":
        import review_questions_v1 as rqv
        doc = hps.load(cid)
        cues = [c for c in ((doc or {}).get("plan") or {}).get("projected_cues") or []
                if not c.get("is_first_section") and float(c["start_seconds"]) > 5]
        if not cues:
            return {"ok": False, "error": "NO_CUE", "message": "the track has no removable cue"}
        cue = cues[len(cues) // 2]
        rqv.hd.record_cue_delete(cid, float(cue["start_seconds"]), 0, cue["state_bits"], (doc.get("fingerprints") or {}).get("grid_fingerprint"))
        res = rqv.recompute_one_track(cid)
        return {"ok": bool(res["ok"]), "op": op, "contentId": cid, "stderr": (res.get("stderr") or "")[-400:]}
    if op == "gridoffset":
        doc = hps.load(cid)
        plan = doc["plan"]
        plan["grid_offset_review"] = {"unmeasurable": False, "flagged": True, "kind": "corregible", "calibrated_ms": -115.0, "mad_ms": 3.0,
                                      "n": 100, "segments": [], "segment_spread_ms": 1.0, "first_beat_ms": 115.0, "proposed_first_beat_ms": 0.0}
        # marked stale by default: "Corregí la grilla" only recomputes a track whose plan is not vigente (here the grid itself
        # does not change). "fresh" keeps the plan up to date, so the app shows the question instead of recalculating on open.
        fingerprints = dict(doc.get("fingerprints") or {})
        if argv[2:] != ["fresh"]:
            fingerprints["code_fingerprint"] = "gridoffset"
        hps._write(cid, {**doc, "plan": plan, "fingerprints": fingerprints}, None)
        return {"ok": True, "op": op, "contentId": cid}
    if op == "recompute":
        import review_questions_v1 as rqv
        # marked stale, never deleted: the screen may ask for this track meanwhile, and the app never removes a plan
        doc = hps.load(cid)
        hps._write(cid, {**doc, "fingerprints": {**(doc.get("fingerprints") or {}), "code_fingerprint": "recompute"}}, None)
        res = rqv.recompute_one_track(cid)
        again = (hps.load(cid) or {}).get("fingerprints") or {}
        return {"ok": bool(res["ok"] and again.get("code_fingerprint") != "recompute"), "op": op, "contentId": cid,
                "stderr": (res.get("stderr") or "")[-400:]}
    if op in ("livecues", "movehotcue"):
        Rekordbox6Database, tables, _pid = rs._db_modules()
        db_path = rs.db_path_or_default(None)
        db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
        try:
            rows = [c for c in db.session.query(tables.DjmdCue).filter_by(ContentID=str(cid)).all()
                    if not getattr(c, "rb_local_deleted", 0)]
            if op == "livecues":
                return {"ok": True, "memory": sorted(int(c.InMsec) for c in rows if c.Kind == 0),
                        "hot": {str(c.Kind): int(c.InMsec) for c in rows if c.Kind}}
            kind = {"A": 1, "B": 2, "C": 3, "D": 5, "E": 6}[argv[2]]
            row = next(c for c in rows if c.Kind == kind)
            row.InMsec = int(argv[3])
            row.InFrame = rs.frame_from_ms(int(argv[3]))
            db.session.flush()
            db.commit()
            return {"ok": True, "op": op, "contentId": cid}
        finally:
            rs._release_db(db)
    if op == "usercue":
        # a memory cue of the USER's own (not a "PHA xxx" comment) on the sandbox master.db copy - PHA must keep it
        import uuid
        Rekordbox6Database, tables, _pid = rs._db_modules()
        db_path = rs.db_path_or_default(None)
        db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
        try:
            track = db.session.query(tables.DjmdContent).filter_by(ID=str(cid)).one()
            ms = 5000
            db.session.add(tables.DjmdCue(ID=str(db.generate_unused_id(tables.DjmdCue, is_28_bit=False)), UUID=str(uuid.uuid4()),
                                          ContentID=track.ID, ContentUUID=track.UUID, InMsec=ms, InFrame=rs.frame_from_ms(ms),
                                          InMpegFrame=0, InMpegAbs=0, OutMsec=-1, OutFrame=0, OutMpegFrame=0, OutMpegAbs=0,
                                          Kind=0, Color=9, ColorTableIndex=None, ActiveLoop=None, Comment="mi cue"))
            db.session.flush()
            db.commit()
        finally:
            rs._release_db(db)
        return {"ok": True, "op": op, "contentId": cid}
    if op == "undo":
        import harm_write_v2 as hw2
        db_path, snapshots = rs.db_path_or_default(None), ROOT / "data" / "rekordbox_write_snapshots"
        record = hw.last_write_info(db_path, snapshots)  # the whole last write is undone, this track among it
        result = (hw2.undo(db_path, record["written_at"], snapshots) if record
                  else {"restored": False, "reason": "NOTHING_TO_UNDO"})
        return {"ok": True, "op": op, "contentId": cid, "result": result}
    return {"ok": False, "error": "BAD_OP", "message": op}


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1:]), default=str))
