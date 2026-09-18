"""Build a separate two-question audit; read existing WAVs without rendering."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
V1=ROOT/'output/human_harmony_preflight'
OUT=V1/'v2'

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    OUT.mkdir(exist_ok=True)
    before=[dict(path=p.relative_to(ROOT).as_posix(),sha256=digest(p)) for p in V1.rglob('*') if p.is_file() and OUT not in p.parents]
    legacy=ROOT/'human_harmony_reviewed.json'
    legacy_data=json.loads(legacy.read_text(encoding='utf-8'))
    before.append(dict(path=legacy.name,sha256=digest(legacy)))
    original=(V1/'audit.html').read_text(encoding='utf-8')
    data=json.loads(re.search(r'const DATA=(.*?);\nconst LABELS=',original,re.S).group(1))
    assert legacy_data['dataset_id']==data['dataset_id']
    hashes={p['pair_id']:p['mix_sha256'] for p in data['pairs']}
    assert len(legacy_data['rows'])==10 and {r['pair_id'] for r in legacy_data['rows']}==set(hashes)
    assert all(r['mix_sha256']==hashes[r['pair_id']] for r in legacy_data['rows'])
    counts=Counter(r['human_label'] for r in legacy_data['rows'])
    assert counts=={'HUMAN_HARMONY_PASS':3,'HUMAN_HARMONY_FAIL':4,'HUMAN_HARMONY_AMBIGUOUS':3}
    for pair in data['pairs']:pair['files']=['../'+path for path in pair['files']]
    template=(ROOT/'scripts/human_harmony_audit.html').read_text(encoding='utf-8')
    transport=template[template.index('function makeTransport('):template.index('for(const p of DATA.pairs)')]
    # Keep the tested transport byte-for-byte. Only question/storage/export UI changes.
    v2=(ROOT/'scripts/human_harmony_v2.html').read_text(encoding='utf-8')
    v2=v2.replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('</','<\\/')).replace('__TRANSPORT__',transport)
    (OUT/'audit.html').write_text(v2,encoding='utf-8')
    (OUT/'legacy_v1_status.json').write_text(json.dumps(dict(status='LEGACY_HUMAN_AUDIT_V1',verified_counts=dict(PASS=3,FAIL=4,AMBIGUOUS=3),counts_source='Original export verified against dataset ID and all ten mix hashes',original_filename=legacy.name,original_sha256=digest(legacy),interpretation='Labels mix tonal incompatibility and musical competition. FAIL must not be interpreted as out of key. No migration into V2.'),indent=2),encoding='utf-8')
    (OUT/'preserved_v1_manifest.json').write_text(json.dumps(before,indent=2),encoding='utf-8')
    assert all(digest(ROOT/e['path'])==e['sha256'] for e in before)
    print(json.dumps(dict(pairs=len(data['pairs']),audio_rendered=0,v1_files_preserved=len(before),url='http://127.0.0.1:8765/v2/audit.html')))

if __name__=='__main__':main()
