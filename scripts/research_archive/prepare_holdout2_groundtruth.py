"""Post-freeze read-only ANLZ mapping by embedded PPTH plus source-audio SHA256."""
from __future__ import annotations
import hashlib, json, shutil, sqlite3, struct
from pathlib import Path, PureWindowsPath
ROOT=Path(__file__).resolve().parents[2]; AUDIO=ROOT/"audio/newvalidation2"; DEST=ROOT/"reference/rekordbox/newvalidation2"; STORE=Path(r"C:\Users\mateh\AppData\Roaming\Pioneer\rekordbox\share\PIONEER\USBANLZ")
DATABASE=Path(r"C:\Users\mateh\AppData\Roaming\Pioneer\rekordbox\networkAnalyze6.db")
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def tags(path):
 data=path.read_bytes();off=struct.unpack_from(">I",data,4)[0];out={}
 while off<len(data):
  name=data[off:off+4].decode("ascii",errors="replace");hs,size=struct.unpack_from(">II",data,off+4)
  if hs<12 or size<hs or off+size>len(data):raise ValueError(f"invalid ANLZ tag {path} at {off}")
  out[name]=(off,size,data[off:off+size]);off+=size
 return out
def ppth(path):
 section=tags(path).get("PPTH")
 if not section:return None
 data=section[2];n=struct.unpack_from(">I",data,12)[0];return bytes(data[16:16+max(0,n-2)]).decode("utf-16be").rstrip("\0")
def main():
 audios=sorted(AUDIO.iterdir(),key=lambda p:p.name.lower());wanted={p.name.casefold():p for p in audios};matches={k:[] for k in wanted}
 for dat in STORE.rglob("ANLZ0000.DAT"):
  try:path=ppth(dat)
  except Exception:continue
  if path:
   name=PureWindowsPath(path.replace("/","\\")).name.casefold()
   if name in matches:matches[name].append((dat,path))
 uri=DATABASE.resolve().as_uri()+"?mode=ro&immutable=1";connection=sqlite3.connect(uri,uri=True);dbrows={PureWindowsPath(row[0].replace("/","\\")).name.casefold():row for row in connection.execute("SELECT SongFilePath, AnalyzeFilePath FROM manage_tbl") if PureWindowsPath(row[0].replace("/","\\")).name.casefold() in wanted};connection.close()
 report=[];DEST.mkdir(parents=True,exist_ok=True)
 for key,audio in wanted.items():
  candidates=matches[key];item={"track":audio.name,"holdout_audio":str(audio.resolve()),"holdout_sha256":sha(audio),"candidate_count":len(candidates),"status":"unresolved"};verified=[]
  if key in dbrows:
   song_path,analyze_path=dbrows[key];source=Path(song_path);dat=Path(analyze_path)
   if source.exists() and dat.exists():verified.append((dat,song_path,source,sha(source)))
  exact=[x for x in verified if x[3]==item["holdout_sha256"]]
  if len(exact)==1:
   dat,path,source,source_hash=exact[0];td=DEST/audio.stem
   if td.exists():raise RuntimeError(f"destination already exists: {td}")
   td.mkdir();copied=[]
   for ext in (".DAT",".EXT",".2EX",".3EX"):
    src=dat.with_suffix(ext)
    if src.exists():shutil.copy2(src,td/src.name);copied.append({"name":src.name,"source":str(src),"source_sha256":sha(src),"copy_sha256":sha(td/src.name)})
   item.update({"status":"resolved","embedded_song_path":path,"source_audio_sha256":source_hash,"original_anlz_directory":str(dat.parent),"copied":copied})
  else:item["candidates"]=[{"dat":str(x[0]),"embedded_path":x[1]} for x in candidates]
  report.append(item)
 (DEST/"mapping.json").write_text(json.dumps(report,indent=2),encoding="utf-8");print(json.dumps([{"track":x["track"],"status":x["status"],"candidates":x["candidate_count"],"files":len(x.get("copied",[]))} for x in report],indent=2))
if __name__=="__main__":main()
