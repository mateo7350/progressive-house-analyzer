"""Direct DB6 write of already-materialized Memory Cue projections only.

No H/V/R data, state->color mapping, beat grid, rating, or track metadata is
recomputed.  The projection's own timestamp/color/state fields are the sole
write plan.  ``test`` writes one explicit ContentID; ``batch`` writes the
remaining READY records in one transaction after a passing test artifact.
"""
from __future__ import annotations

import argparse, hashlib, json, os, re, shutil, sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
from pyrekordbox.db6.database import get_rekordbox_pid
from sqlalchemy import text
from src.rekordbox_memorycue_colors import memory_cue_color

DB = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
PREP = ROOT / "output" / "memory_cue_library_preparation_v1" / "full_frozen_hvr_v1" / "summary.json"
OUT = ROOT / "output" / "memory_cue_library_preparation_v1" / "direct_write_v1"
PHA = re.compile(r"^PHA [01]{3}$")
TEST_ID = "21633593"

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1<<20),b""): h.update(b)
    return h.hexdigest()
def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def plain(x): return x.isoformat() if isinstance(x,datetime) else x
def snapshot_track(t): return {k:plain(v) for k,v in t.to_dict().items()}
def cue_snapshot(c): return {k:plain(getattr(c,k)) for k in ("ID","UUID","ContentID","ContentUUID","InMsec","InFrame","Kind","Color","ColorTableIndex","Comment")}
def cache_item(c, now):
    return {"ID":c.ID,"ContentID":c.ContentID,"ContentUUID":c.ContentUUID,"InMsec":c.InMsec,"InFrame":c.InFrame,"InMpegFrame":0,"InMpegAbs":0,"OutMsec":-1,"OutFrame":0,"OutMpegFrame":0,"OutMpegAbs":0,"Kind":0,"Color":c.Color,"Comment":c.Comment,"UUID":c.UUID,"created_at":now.isoformat(),"updated_at":now.isoformat()}
def plan():
    s=json.loads(PREP.read_text(encoding="utf-8")); return [x for x in s["tracks"] if not x["needs_manual_review"]]
def backup():
    stamp=datetime.now().strftime("%Y%m%d_%H%M%S"); target=DB.with_name(f"master.db.pha_direct_materialized_{stamp}.bak"); shutil.copy2(DB,target)
    if sha(target)!=sha(DB): raise RuntimeError("BACKUP_HASH_MISMATCH")
    return target
def verify_plan(row):
    cues=row["projected_cues"]
    if len(cues)>10: raise RuntimeError("PLAN_OVER_10")
    expected=[]
    for cue in cues:
        if cue.get("color") is None or cue.get("state_bits") is None: raise RuntimeError("PLAN_MISSING_MATERIALIZED_COLOR_OR_STATE")
        expected.append({"ms":round(float(cue["start_seconds"])*1000),"color":int(memory_cue_color(cue["color"])),"comment":f"PHA {cue['state_bits']}","source_color":cue["color"]})
    if len({x["ms"] for x in expected})!=len(expected): raise RuntimeError("PLAN_DUPLICATE_TIMESTAMPS")
    return expected
def preflight(db,row):
    expected=verify_plan(row); tracks=db.session.query(tables.DjmdContent).filter_by(ID=str(row["content_id"])).all()
    if len(tracks)!=1: raise RuntimeError(f"CONTENT_ID_MATCH={len(tracks)}")
    track=tracks[0]
    if Path(track.FolderPath).resolve()!=Path(row["path"]).resolve(): raise RuntimeError("CONTENT_PATH_MISMATCH")
    allc=db.session.query(tables.DjmdCue).filter_by(ContentID=track.ID).all(); memory=[c for c in allc if int(c.Kind)==0]; hot=[c for c in allc if int(c.Kind)!=0]
    nonpha=[c for c in memory if not c.Comment or not PHA.fullmatch(c.Comment)]
    if len(nonpha)+len(expected)>10: raise RuntimeError("MEMORY_CUE_LIMIT_WITH_PRESERVED_MANUAL_CUES")
    caches=db.session.query(tables.ContentCue).filter_by(ContentID=track.ID).all()
    if len(caches)>1: raise RuntimeError(f"CONTENTCUE_ROWS={len(caches)}")
    return track,memory,hot,(caches[0] if caches else None),expected,nonpha
def write_rows(db, rows):
    audit=[]
    for row in rows:
        track,old,hot,cache,expected,nonpha=preflight(db,row); before=snapshot_track(track); old_ids={c.ID for c in old}; now=datetime.now(timezone.utc)
        if cache is None:
            # Rekordbox stores its serialized Memory Cue cache here.  This is
            # cue data only; no DjmdContent field is created or changed.
            cache=tables.ContentCue(ID=track.UUID,ContentID=track.ID,Cues="[]",rb_cue_count=0,UUID=str(uuid4()))
            db.session.add(cache)
        for c in old:
            if c not in nonpha: db.delete(c)
        new=[]
        for x in expected:
            c=tables.DjmdCue(ID=str(db.generate_unused_id(tables.DjmdCue,is_28_bit=False)),UUID=str(uuid4()),ContentID=track.ID,ContentUUID=track.UUID,InMsec=x["ms"],InFrame=round(x["ms"]*150/1000),InMpegFrame=0,InMpegAbs=0,OutMsec=-1,OutFrame=0,OutMpegFrame=0,OutMpegAbs=0,Kind=0,Color=x["color"],ColorTableIndex=None,ActiveLoop=None,Comment=x["comment"]); db.session.add(c); new.append(c)
        cache.Cues=json.dumps([cache_item(c,now) for c in [*nonpha,*new]],separators=(",",":"),ensure_ascii=False); cache.rb_cue_count=len(nonpha)+len(new)
        audit.append({"content_id":str(track.ID),"track":row["track"],"expected":expected,"before_track":before,"old_pha_ids":list(old_ids),"hot_before":[cue_snapshot(c) for c in hot],"manual_before":[cue_snapshot(c) for c in nonpha]})
    return audit
def readback(db,audit):
    results=[]
    for item in audit:
        t=db.session.query(tables.DjmdContent).filter_by(ID=item["content_id"]).one(); allc=db.session.query(tables.DjmdCue).filter_by(ContentID=t.ID).all(); memory=sorted([c for c in allc if int(c.Kind)==0],key=lambda c:int(c.InMsec)); hot=[c for c in allc if int(c.Kind)!=0]; cache=db.session.query(tables.ContentCue).filter_by(ContentID=t.ID).one(); payload=json.loads(cache.Cues or "[]")
        actual=[{"ms":int(c.InMsec),"color":int(c.Color),"comment":c.Comment} for c in memory if c.Comment and PHA.fullmatch(c.Comment)]; expected=[{"ms":x["ms"],"color":x["color"],"comment":x["comment"]} for x in item["expected"]]
        changed={k:{"before":item["before_track"].get(k),"after":snapshot_track(t).get(k)} for k in set(item["before_track"])|set(snapshot_track(t)) if item["before_track"].get(k)!=snapshot_track(t).get(k)}
        technical={"rb_local_usn","updated_at"}; noncue={k:v for k,v in changed.items() if k not in technical}
        hot_same=[cue_snapshot(c) for c in hot]==item["hot_before"]; manual=[cue_snapshot(c) for c in memory if not c.Comment or not PHA.fullmatch(c.Comment)]; manual_same=manual==item["manual_before"]
        cache_ok=len(payload)==len(memory) and int(cache.rb_cue_count)==len(memory)
        ok=actual==expected and hot_same and manual_same and not noncue and cache_ok
        results.append({"content_id":item["content_id"],"track":item["track"],"expected_cues":len(expected),"verified_cues":len(actual),"colors_exact_match":actual==expected,"hot_cues_unchanged":hot_same,"manual_memory_cues_unchanged":manual_same,"non_cue_fields_changed":noncue,"contentcue_consistent":cache_ok,"ok":ok})
    return results
def main():
    p=argparse.ArgumentParser(); p.add_argument("mode",choices=("test","batch")); args=p.parse_args()
    if get_rekordbox_pid(): raise RuntimeError("BLOCKED_REKORDBOX_OPEN")
    rows=plan(); test=next(x for x in rows if str(x["content_id"])==TEST_ID)
    if args.mode=="test": selected=[test]
    else:
        artifact=json.loads((OUT/"test_result.json").read_text(encoding="utf-8"))
        if not artifact.get("passed"): raise RuntimeError("TEST_NOT_VALIDATED")
        selected=[x for x in rows if str(x["content_id"])!=TEST_ID]
    OUT.mkdir(parents=True,exist_ok=True); b=backup() if args.mode=="test" else Path(json.loads((OUT/"test_result.json").read_text())["backup_path"])
    before_sha=sha(DB); db=Rekordbox6Database(path=DB,db_dir=DB.parent)
    try:
        audit=write_rows(db,selected)
        if get_rekordbox_pid(): raise RuntimeError("BLOCKED_REKORDBOX_OPEN_BEFORE_COMMIT")
        try: db.commit()
        except Exception: db.rollback(); raise
    finally: db.close()
    db=Rekordbox6Database(path=DB,db_dir=DB.parent)
    try:
        result=readback(db,audit); integrity=db.session.execute(text("PRAGMA integrity_check")).scalar()
    finally: db.close()
    passed=all(x["ok"] for x in result) and integrity=="ok"; payload={"mode":args.mode,"backup_path":str(b),"backup_sha256":sha(b),"db_sha256_before":before_sha,"db_sha256_after":sha(DB),"requested":len(selected),"written":len(result),"expected_cues":sum(x["expected_cues"] for x in result),"verified_cues":sum(x["verified_cues"] for x in result),"integrity":integrity,"passed":passed,"results":result}
    dump(OUT/("test_result.json" if args.mode=="test" else "batch_result.json"),payload)
    if not passed: raise RuntimeError("POST_WRITE_VALIDATION_FAILED")
    print(json.dumps(payload,ensure_ascii=False))
if __name__=="__main__": main()
