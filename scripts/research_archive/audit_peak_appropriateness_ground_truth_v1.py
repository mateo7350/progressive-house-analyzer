"""Read-only explicit set-function and Rating encoding audit for Peak Appropriateness."""
from __future__ import annotations

import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from pyrekordbox import Rekordbox6Database
from pyrekordbox.db6 import tables
from sqlalchemy import inspect

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "peak_appropriateness_ground_truth_audit_v1"
DB_PATH = Path.home() / "AppData" / "Roaming" / "Pioneer" / "rekordbox" / "master.db"
MANIFEST = ROOT / "output" / "rhythmic_energy_batch_v1" / "playlist_rating_validation_manifest.json"
PAIRS = ROOT / "output" / "track_energy_poc_v1" / "playlist_rating_validation_20260913" / "pairwise_candidates.json"
RESPONSES = ROOT / "output" / "track_energy_poc_v1" / "playlist_rating_validation_20260913" / "human_validation" / "responses .json"
RATING_CODE = ROOT / "src" / "rhythmic_energy_v1.py"

CANONICAL = {"warm": "Warm", "build up": "Build_up", "peak": "Peak", "after peak": "After_peak", "close": "Close"}
ORDERED = {"Warm": 0, "Build_up": 1, "Peak": 2}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""): h.update(b)
    return h.hexdigest()


def dump(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader(); w.writerows(rows)


def name(track: dict) -> str:
    return (f"{track.get('artist') or ''} — {track.get('title') or ''}").strip(" —")


def canonical(value: object) -> str | None:
    return CANONICAL.get(str(value or "").strip().casefold())


def unique_human_pairs() -> list[dict]:
    source = json.loads(PAIRS.read_text(encoding="utf-8"))
    answers = json.loads(RESPONSES.read_text(encoding="utf-8"))["responses"]
    by_id = {f"{r['candidate']}__{r['phase']}__{r['pair']}": r for r in source}
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for answer in answers:
        row = by_id.get(answer["pair_id"])
        if row is None: raise RuntimeError(f"unknown response {answer['pair_id']}")
        a, b = row["track_A"], row["track_B"]
        ids = tuple(sorted((str(a["content_id"]), str(b["content_id"])), key=int))
        groups[ids].append({"pair_id": answer["pair_id"], "answer": answer["answer"], "selected": answer.get("selected_track_identity")})
    if len(groups) != 16: raise RuntimeError(f"expected 16 unique pairs, got {len(groups)}")
    result=[]
    for (a,b), xs in sorted(groups.items(), key=lambda x: tuple(map(int, x[0]))):
        answers_set={x["answer"] for x in xs}; selected={x["selected"] for x in xs if x["selected"]}
        if len(answers_set) != 1 or (answers_set != {"SIMILAR"} and len(selected) != 1):
            raise RuntimeError(f"inconsistent repeated pair {a}/{b}")
        result.append({"pair_id": f"{a}__{b}", "track_a_content_id":a, "track_b_content_id":b,
                       "human_answer": next(iter(answers_set)), "human_selected_content_id": next(iter(selected), ""),
                       "source_presentations":" | ".join(x["pair_id"] for x in xs)})
    return result


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    validation_ids={str(x["content_id"]) for x in json.loads(MANIFEST.read_text(encoding="utf-8"))["entries"]}
    before=sha256(DB_PATH)
    db=Rekordbox6Database(path=DB_PATH, db_dir=DB_PATH.parent); db.session.autoflush=False
    try:
        tracks=db.session.query(tables.DjmdContent).all(); by_id={str(t.ID):t for t in tracks}
        tags={str(x.ID):str(x.Name or "").strip() for x in db.session.query(tables.DjmdMyTag).all()}
        memberships=defaultdict(list)
        for row in db.session.query(tables.DjmdSongMyTag).all(): memberships[str(row.ContentID)].append(tags.get(str(row.MyTagID), ""))
        label_rows=[]; label_lookup={}; counts=Counter(); conflicts=[]
        for t in tracks:
            tid=str(t.ID); mytags=sorted(x for x in memberships[tid] if x); comment=str(t.Commnt or "").strip()
            sources=defaultdict(list)
            for value in mytags:
                lab=canonical(value)
                if lab: sources[lab].append(f"MyTag:{value}")
            lab=canonical(comment)
            if lab: sources[lab].append(f"Comment:{comment}")
            labels=sorted(sources, key=lambda x:(ORDERED.get(x,99),x))
            for x in labels: counts[x]+=1
            if len(labels)==0: status="NO_EXPLICIT_SET_FUNCTION_LABEL"
            elif len(labels)==1: status="SINGLE_CLEAR_CATEGORY"
            else: status="MULTIPLE_POTENTIALLY_CONFLICTING_CATEGORIES"
            row={"ContentID":tid,"artist":str(t.ArtistName or ""),"title":str(t.Title or ""),"path":str(t.FolderPath or ""),
                 "MyTag_values":" | ".join(mytags),"Comments":comment,"explicit_set_function_labels":" | ".join(labels),
                 "label_sources":" | ".join(f"{k}=[{', '.join(v)}]" for k,v in sources.items()),"label_status":status,
                 "in_validation30":tid in validation_ids}
            label_rows.append(row); label_lookup[tid]=row
            if len(labels)>1: conflicts.append({**row,"conflict_reason":"more than one distinct explicit narrative category; deliberately unresolved"})
        label_fields=["ContentID","artist","title","path","MyTag_values","Comments","explicit_set_function_labels","label_sources","label_status","in_validation30"]
        write_csv(OUT/"explicit_set_function_labels.csv",label_rows,label_fields)
        write_csv(OUT/"label_conflicts.csv",conflicts,label_fields+["conflict_reason"])

        rating_col=inspect(tables.DjmdContent).columns["Rating"]
        raw_distribution=Counter(int(t.Rating or 0) for t in tracks)
        rb_values={0:0,51:1,102:2,153:3,204:4,255:5}
        rating_153=[{"ContentID":str(t.ID),"artist":str(t.ArtistName or ""),"title":str(t.Title or ""),"path":str(t.FolderPath or ""),"raw_rating":int(t.Rating or 0)} for t in tracks if int(t.Rating or 0)==153]
        rating_audit={"physical_field":{"table":"DjmdContent","column":"Rating","sql_type":str(rating_col.type),"nullable":rating_col.nullable,"schema_enum_or_check":None},
                      "raw_distribution":dict(sorted(raw_distribution.items())),"validation30_raw_distribution":dict(sorted(Counter(int(by_id[x].Rating or 0) for x in validation_ids).items())),
                      "local_PHA_writer_contract":{"source":str(RATING_CODE),"mapping":{"0":0,"51":1,"102":2,"153":3,"204":4,"255":5},
                                                   "evidence":"RATING_VALUES constant and frozen writer pipeline define these output values; not evidence that pre-existing raw 1–5 are UI stars."},
                      "raw_153_tracks":rating_153,
                      "conclusion":{"153":"matches the local PHA writer's explicit ★3 output value", "raw_1_to_5":"stored integer values with no local DB/schema evidence that they are Rekordbox UI ★ values", "historical_semantics_known":False,"usable_now":False}}
        dump(OUT/"rating_encoding_audit.json",rating_audit)

        pair_rows=[]; comparable=compatible=incompatible=0
        for pair in unique_human_pairs():
            a=label_lookup.get(pair["track_a_content_id"]); b=label_lookup.get(pair["track_b_content_id"])
            a_labels=[x for x in a["explicit_set_function_labels"].split(" | ") if x] if a else []
            b_labels=[x for x in b["explicit_set_function_labels"].split(" | ") if x] if b else []
            status="NOT_COMPARABLE_MISSING_OR_UNDEFINED_LABEL"; expected=""; outcome=""
            if len(a_labels)==1 and len(b_labels)==1 and a_labels[0] in ORDERED and b_labels[0] in ORDERED:
                if a_labels[0] == b_labels[0]: status="NOT_COMPARABLE_SAME_PARTIAL_ORDER_LEVEL"
                else:
                    comparable+=1; status="COMPARABLE_PARTIAL_ORDER"
                    expected=pair["track_a_content_id"] if ORDERED[a_labels[0]]>ORDERED[b_labels[0]] else pair["track_b_content_id"]
                    if pair["human_selected_content_id"] == expected:
                        outcome="COMPATIBLE"; compatible+=1
                    else:
                        outcome="INCOMPATIBLE"; incompatible+=1
            pair_rows.append({**pair,"track_a":name(a),"track_b":name(b),"track_a_labels":" | ".join(a_labels),"track_b_labels":" | ".join(b_labels),
                              "comparison_status":status,"partial_order_expected_closer_to_peak_content_id":expected,"partial_order_outcome":outcome})
        pair_fields=["pair_id","track_a_content_id","track_a","track_a_labels","track_b_content_id","track_b","track_b_labels","human_answer","human_selected_content_id","comparison_status","partial_order_expected_closer_to_peak_content_id","partial_order_outcome","source_presentations"]
        write_csv(OUT/"validation_pair_label_crosscheck.csv",pair_rows,pair_fields)
        summary={"schema_version":"peak_appropriateness_ground_truth_audit_v1","read_only":True,"db_sha256_before":before,"db_sha256_after":None,"db_mutated":None,
                 "rating":{"raw_field":"DjmdContent.Rating","historical_semantics_known":False,"usable_now":False,"raw_distribution":dict(sorted(raw_distribution.items())),"raw_153_count":len(rating_153)},
                 "explicit_labels":{"tracks_with_any_label":sum(bool(r["explicit_set_function_labels"]) for r in label_rows),"category_counts":dict(counts),"conflicts":len(conflicts),"validation30_with_any_label":sum(bool(label_lookup[x]["explicit_set_function_labels"]) for x in validation_ids)},
                 "pair_crosscheck":{"unique_pairs":len(pair_rows),"comparable_pairs":comparable,"compatible":compatible,"incompatible":incompatible,"compatibility_rate":compatible/(compatible+incompatible) if comparable else None,
                                    "partial_order":"Warm < Build_up < Peak; After_peak and Close deliberately excluded"}}
    finally:
        db.session.close()
    after=sha256(DB_PATH); summary["db_sha256_after"]=after; summary["db_mutated"]=(before!=after)
    dump(OUT/"summary.json",summary)
    if before!=after: raise RuntimeError("DB hash changed during read-only audit")


if __name__=="__main__": main()
