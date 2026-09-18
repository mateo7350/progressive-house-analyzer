"""Rebuild only the static HTML from frozen POC CSV/MIDI artifacts."""
import csv, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"scripts"))
import run_audiosep_yourmt3_poc_v1 as p
rows=list(csv.DictReader((p.OUT/"features.csv").open(encoding="utf-8")))
selected={}
for r in csv.DictReader((p.OUT/"candidate_scores.csv").open(encoding="utf-8")):
    if r["selected"].lower()=="true":
        for k in ("rms_relative_master","drum_envelope_correlation","selection_score"): r[k]=float(r[k])
        selected[r["track_id"]]=r
events={}
for item in p.ITEMS:
    for source, stem in (("OTHER", f'{item["id"]}_stem.mid'), ("AUDIOSEP", f'{item["id"]}_audiosep.mid')):
        events[(item["id"],source)]=p.mt3.parse_midi(p.OUT/"model_output"/stem) if hasattr(p,"mt3") else []
if not all(events.values()):
    import run_yourmt3_event_features_poc_v1 as mt3
    sys.path[:0]=[str(mt3.SOURCE),str(mt3.SOURCE/"amt/src")]
    for item in p.ITEMS:
        events[(item["id"],"OTHER")]=mt3.parse_midi(ROOT/"output/yourmt3_event_features_poc_v1/model_output"/f'{item["id"]}_stem.mid')
        events[(item["id"],"AUDIOSEP")]=mt3.parse_midi(p.OUT/"model_output"/f'{item["id"]}_audiosep.mid')
p.make_audit(rows,events,selected)
