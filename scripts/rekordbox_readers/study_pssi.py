"""Read-only PSSI/PQTZ study for copied Rekordbox analysis files."""
from __future__ import annotations
import csv, json, struct, sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.research_archive.benchmark_stable_lattice import load_pqtz
OUT=ROOT/"output/pssi_study"
MASK=[0xCB,0xE1,0xEE,0xFA,0xE5,0xEE,0xAD,0xEE,0xE9,0xD2,0xE9,0xEB,0xE1,0xE9,0xF3,0xE8,0xE9,0xF4,0xE1]
MOODS={1:"high",2:"mid",3:"low"}; BANKS={0:"default/cool",1:"cool",2:"natural",3:"hot",4:"subtle",5:"warm",6:"vivid",7:"club 1",8:"club 2"}
LABELS={"high":{1:"Intro",2:"Up",3:"Down",5:"Chorus",6:"Outro"},"mid":{1:"Intro",2:"Verse 1",3:"Verse 2",4:"Verse 3",5:"Verse 4",6:"Verse 5",7:"Verse 6",8:"Bridge",9:"Chorus",10:"Outro"},"low":{1:"Intro",2:"Verse 1",3:"Verse 1",4:"Verse 1",5:"Verse 2",6:"Verse 2",7:"Verse 2",8:"Bridge",9:"Chorus",10:"Outro"}}
def find_tag(path,magic=b"PSSI"):
 data=path.read_bytes(); off=struct.unpack_from(">I",data,4)[0]
 while off<len(data):
  hs,size=struct.unpack_from(">II",data,off+4)
  if data[off:off+4]==magic:return bytearray(data[off:off+size])
  if hs<12 or size<hs:raise ValueError(f"invalid tag at {off}")
  off+=size
 raise ValueError(f"{magic.decode()} not found in {path}")
def label(mood,kind,k1,k2,k3):
 base=LABELS.get(mood,{}).get(kind,f"Unknown {kind}")
 if mood!="high":return base
 if kind in (1,5,6):return f"{base} {1 if k1==1 else 2}"
 if kind==2:return f"Up {3 if k2==1 and k3==0 else (2 if k2==0 and k3==1 else 1)}"
 return base
def parse_pssi(path):
 tag=find_tag(path); entry_len=struct.unpack_from(">I",tag,12)[0]; count=struct.unpack_from(">H",tag,16)[0]
 if struct.unpack_from(">H",tag,18)[0]>20:
  for i in range(18,len(tag)):tag[i]^=(MASK[(i-18)%len(MASK)]+count)&0xff
 mood_id=struct.unpack_from(">H",tag,18)[0]; end_beat=struct.unpack_from(">H",tag,26)[0]; bank=tag[30]
 entries=[]
 for n in range(count):
  o=32+n*entry_len; index,beat,kind=struct.unpack_from(">HHH",tag,o); k1=tag[o+7]; k2=tag[o+9]; b=tag[o+11]; beat2,beat3,beat4=struct.unpack_from(">HHH",tag,o+12); k3=tag[o+19]; fill=tag[o+21]; beat_fill=struct.unpack_from(">H",tag,o+22)[0]
  entries.append({"phrase_index":index,"start_beat":beat,"kind_id":kind,"kind":label(MOODS.get(mood_id,f"unknown-{mood_id}"),kind,k1,k2,k3),"k1":k1,"k2":k2,"k3":k3,"b":b,"beat2":beat2,"beat3":beat3,"beat4":beat4,"fill_flag":fill,"fill_start_beat":beat_fill if fill else None})
 return {"mood_id":mood_id,"mood":MOODS.get(mood_id,f"unknown-{mood_id}"),"bank_id":bank,"bank":BANKS.get(bank,f"unknown-{bank}"),"end_beat":end_beat,"entry_length":entry_len,"phrase_count":count,"entries":entries}
def track(name,ext,dat,audio_path=None,known_error=None):
 p=parse_pssi(ext); rb=load_pqtz(dat); rows=[]
 for i,e in enumerate(p["entries"]):
  end=p["entries"][i+1]["start_beat"] if i+1<len(p["entries"]) else p["end_beat"]; beats=end-e["start_beat"]; rbrow=rb[e["start_beat"]-1] if 1<=e["start_beat"]<=len(rb) else None; fillbeats=end-e["fill_start_beat"] if e["fill_flag"] and e["fill_start_beat"] is not None else None
  rows.append({**e,"start_timestamp":rbrow["timestamp"] if rbrow else None,"pqtz_beat_position":rbrow["beat_in_bar"] if rbrow else None,"is_downbeat":bool(rbrow and rbrow["beat_in_bar"]==1),"bar_ordinal":((e["start_beat"]-1)//4)+1,"beat_modulo_4":(e["start_beat"]-1)%4,"end_beat_exclusive":end,"duration_beats":beats,"duration_bars":beats/4,"fill_duration_beats":fillbeats,"fill_duration_bars":fillbeats/4 if fillbeats is not None else None})
 td=OUT/name;td.mkdir(parents=True,exist_ok=True); fields=list(rows[0]);
 with (td/"phrases.csv").open("w",newline="",encoding="utf-8") as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 first_phrase=rows[0]; first_down=next((r for r in rb if r["beat_in_bar"]==1),None); summary={"track":name,"ext_path":str(ext.resolve()),"dat_path":str(dat.resolve()),"audio_path":str(audio_path.resolve()) if audio_path and audio_path.exists() else str(audio_path) if audio_path else None,**{k:v for k,v in p.items() if k!="entries"},"phrases":rows,"length_distribution_beats":dict(sorted(Counter(r["duration_beats"] for r in rows).items())),"all_phrase_starts_on_downbeat":all(r["is_downbeat"] for r in rows),"fills":sum(bool(r["fill_flag"]) for r in rows),"start":{"first_pqtz_timestamp":rb[0]["timestamp"],"first_pqtz_position":rb[0]["beat_in_bar"],"audio_before_first_pqtz":rb[0]["timestamp"]>0,"first_downbeat_timestamp":first_down["timestamp"] if first_down else None,"first_phrase_beat":first_phrase["start_beat"],"first_phrase_timestamp":first_phrase["start_timestamp"],"beats_before_first_phrase":first_phrase["start_beat"]-1,"bars_before_first_phrase":(first_phrase["start_beat"]-1)/4,"pssi_starts_at_first_pqtz_beat":first_phrase["start_beat"]==1},"known_frozen_error":known_error}
 (td/"phrases.json").write_text(json.dumps(summary,indent=2),encoding="utf-8");return summary
def main():
 specs=[("Escape Velocity",ROOT/"reference/rekordbox/ANLZ0000.EXT",ROOT/"reference/rekordbox/ANLZ0000.DAT",ROOT/"audio/test.wav","previous lowfreq result: 4/4 and quadrature correct"),
  ("anzoo__original_mix_",ROOT/"reference/rekordbox/newvalidation/anzoo__original_mix_/ANLZ0000.EXT",ROOT/"reference/rekordbox/newvalidation/anzoo__original_mix_/ANLZ0000.DAT",ROOT/"audio/newvalidation/anzoo__original_mix_.mp3","oracle 4/4 +1 beat"),
  ("John Digweed - Randall Jones & Ariaano - Thunderbird",ROOT/"reference/rekordbox/newvalidation/John Digweed - Randall Jones & Ariaano - Thunderbird/ANLZ0000.EXT",ROOT/"reference/rekordbox/newvalidation/John Digweed - Randall Jones & Ariaano - Thunderbird/ANLZ0000.DAT",ROOT/"audio/newvalidation/John Digweed - Randall Jones & Ariaano - Thunderbird.wav","oracle 4/4 +1 beat"),
  ("Nick Warren - Loveland",ROOT/"reference/rekordbox/newvalidation/Nick Warren - Loveland/ANLZ0000.EXT",ROOT/"reference/rekordbox/newvalidation/Nick Warren - Loveland/ANLZ0000.DAT",ROOT/"audio/newvalidation/Nick Warren - Loveland.wav","4/4 correct; quadrature +1 bar"),
  ("spacious__original_mix_",ROOT/"reference/rekordbox/newvalidation/spacious__original_mix_/ANLZ0000.EXT",ROOT/"reference/rekordbox/newvalidation/spacious__original_mix_/ANLZ0000.DAT",ROOT/"audio/newvalidation/spacious__original_mix_.mp3","4/4 correct; quadrature +1 bar"),
  ("the_control__extended_mix_",ROOT/"reference/rekordbox/newvalidation/the_control__extended_mix_/ANLZ0000.EXT",ROOT/"reference/rekordbox/newvalidation/the_control__extended_mix_/ANLZ0000.DAT",ROOT/"audio/newvalidation/the_control__extended_mix_.mp3","4/4 and quadrature correct")]
 results=[track(*s) for s in specs]; aggregate=Counter()
 for r in results:aggregate.update({int(k):v for k,v in r["length_distribution_beats"].items()})
 (OUT/"summary.json").write_text(json.dumps({"read_only_sources":True,"tracks":results,"aggregate_length_distribution_beats":dict(sorted(aggregate.items()))},indent=2),encoding="utf-8");print(json.dumps([{"track":r["track"],"mood":r["mood"],"phrases":r["phrase_count"],"fills":r["fills"],"all_downbeats":r["all_phrase_starts_on_downbeat"],"lengths":r["length_distribution_beats"]} for r in results],indent=2))
if __name__=="__main__":main()
