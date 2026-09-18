from pathlib import Path
import hashlib, json, shutil, xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'v1_poc_input'/'Its all on you - Ezequiel Arias.xml'
OUT=ROOT/'output'/'rekordbox_xml_fields_validation_v1'
OUT.mkdir(parents=True,exist_ok=True)
reference=OUT/'reference_input.xml'; test=OUT/'rekordbox_xml_fields_test.xml'
shutil.copy2(SRC,reference)

def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
tree=ET.parse(SRC); root=tree.getroot(); tracks=root.findall('.//TRACK')
if len(tracks)<3: raise RuntimeError('Need at least three tracks for Ratings test')

# Chosen because the first reference track has no POSITION_MARK, avoiding collisions.
cue_track=tracks[0]
colors=[
 ('000_GREEN', 0,255,0), ('001_AQUAMARINE',0,255,255),
 ('100_BLUE',48,90,255), ('101_PINK',255,0,128),
 ('010_RED',255,0,0), ('011_PURPLE',128,0,255),
 ('110_YELLOW',255,255,0), ('111_ORANGE',255,165,0),
]
written=[]
for i,(name,r,g,b) in enumerate(colors,1):
    mark=ET.SubElement(cue_track,'POSITION_MARK',{
      'Name':'XML_COLOR_TEST_'+name,'Type':'0','Start':f'{i*10:.3f}','Num':'-1',
      'Red':str(r),'Green':str(g),'Blue':str(b)})
    written.append({'timestamp_seconds':i*10,'name':name,'attributes':mark.attrib.copy()})

# Rekordbox export values observed locally: stars × 51.
ratings=[]
for track,stars in zip(tracks[:3],[1,3,5]):
    value=stars*51; track.set('Rating',str(value))
    ratings.append({'track_id':track.get('TrackID'),'name':track.get('Name'),'artist':track.get('Artist'),'stars':stars,'rating_attribute':value})
tree.write(test,encoding='UTF-8',xml_declaration=True)
report=f'''# Rekordbox XML fields validation V1

## Local-format evidence

- Reference XML: `{SRC}` (SHA-256 `{digest(SRC)}`).
- Existing local `TRACK` nodes use attribute `Rating`; observed values include `0`, `51`, `102`, `153`, `204`, `255`, consistent with star values × 51.
- Existing local Memory Cue nodes are `POSITION_MARK Type="0"`. Colored examples include attributes `Red`, `Green`, `Blue` (e.g. `Red="48" Green="90" Blue="255"`).
- Existing non-colored memory cues use `Num="-1"`; this test preserves that cue form and adds explicit RGB attributes.

## Test output

- Copied reference: `{reference}`.
- Test XML: `{test}`.
- No source XML, audio file, Rekordbox collection, or `master.db` was modified.
- Test cue target: TrackID `{cue_track.get('TrackID')}`, `{cue_track.get('Artist')} — {cue_track.get('Name')}`.
- Eight artificial memory cues at 10–80 seconds: {', '.join(x['name'] for x in written)}.
- Rating test: {', '.join(f"TrackID {x['track_id']} = ★{x['stars']} (Rating={x['rating_attribute']})" for x in ratings)}.

## Status

- `MEMORY_CUE_COLOR`: **NEEDS_MANUAL_VALIDATION**. The RGB attribute form is evidenced by locally exported XML, but Rekordbox import behavior must be observed manually.
- `RATING`: **NEEDS_MANUAL_VALIDATION**. The `Rating` field and local 51-step scale are evidenced, but import behavior must be observed manually.
'''
(OUT/'report.md').write_text(report,encoding='utf-8')
readme=f'''# Manual Rekordbox import test

1. Import **only this copied test XML** in Rekordbox:  
   `{test}`
2. Locate `TrackID {cue_track.get('TrackID')}`: **{cue_track.get('Artist')} — {cue_track.get('Name')}**.
3. In its Memory Cue list, inspect `XML_COLOR_TEST_000_GREEN` through `XML_COLOR_TEST_111_ORANGE` at 0:10 through 1:20. Expected RGB colors: green, aquamarine, blue, pink, red, purple, yellow, orange.
4. Inspect Ratings for these three imported collection entries:
   - TrackID {ratings[0]['track_id']}: expected ★1 (`Rating=51`)
   - TrackID {ratings[1]['track_id']}: expected ★3 (`Rating=153`)
   - TrackID {ratings[2]['track_id']}: expected ★5 (`Rating=255`)
5. Return screenshots of the cue list/colors and collection Rating column. State whether each expected color and star value imported exactly.

Safety: this is a copied XML only. Do not overwrite a library export or use any database-writing workflow.
'''
(OUT/'README_IMPORT_TEST.md').write_text(readme,encoding='utf-8')
(OUT/'manifest.json').write_text(json.dumps({'reference_input':str(reference),'test_xml':str(test),'source_sha256':digest(SRC),'source_unchanged_after':digest(SRC)==digest(reference),'cue_test':written,'rating_test':ratings},indent=2),encoding='utf-8')
print(json.dumps({'cues':len(written),'ratings':ratings,'test':str(test)},indent=2))
