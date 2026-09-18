import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'output/unified_layer_map/adtof_poc'
tracks=[json.loads((OUT/f'{id}.json').read_text(encoding='utf-8')) for id in ('deadly_valentine','neurotransmitter','lane8')]
template=(ROOT/'scripts/adtof_audit.html').read_text(encoding='utf-8')
(OUT/'audit.html').write_text(template.replace('__DATA__',json.dumps(tracks,ensure_ascii=False)),encoding='utf-8')
print('ADTOF audit built')
