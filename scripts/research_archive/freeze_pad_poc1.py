"""Freeze PAD POC 1 development artifacts."""
from __future__ import annotations
import hashlib,json
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'output/pad_poc1'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
files=sorted(p for p in OUT.rglob('*') if p.is_file() and p.name!='freeze_manifest.json')
m={'status':'PAD_POC1_LOCAL_MIR_DEVELOPMENT_OUTPUTS_FROZEN','timestamp':datetime.now(timezone.utc).isoformat(),'script_sha256':sha(Path(__file__)),'source_melody_freeze_sha256':sha(ROOT/'output/melody_poc1/freeze_manifest.json'),'files':[{'path':str(p.relative_to(ROOT)).replace('\\','/'),'size':p.stat().st_size,'sha256':sha(p)} for p in files]}
(OUT/'freeze_manifest.json').write_text(json.dumps(m,indent=2),encoding='utf-8')
bad=[x['path'] for x in m['files'] if sha(ROOT/x['path'])!=x['sha256']]
print(json.dumps({'files':len(files),'mismatches':len(bad),'manifest_sha256':sha(OUT/'freeze_manifest.json')}))
