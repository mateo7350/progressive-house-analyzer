"""Prepare ten development candidates for HUMAN HARMONY ONLY.

No tonal features, transposition search, harmonic verdict, or competition GT.
"""
import csv
import hashlib
import html
import json
from collections import Counter
from pathlib import Path
from prepare_human_harmony_pool import base, OUT

SPECS = [
    ('H01', 'FUERTE_FUERTE_CANDIDATE', 'lane8_3', 'dixie_2'),
    ('H02', 'FUERTE_FUERTE_CANDIDATE', 'lane8_4', 'dixie_4'),
    ('H03', 'FUERTE_FUERTE_CANDIDATE', 'mos_3', 'yashar_1'),
    ('H04', 'FUERTE_SUAVE_CANDIDATE', 'lane8_2', 'dixie_2'),
    ('H05', 'FUERTE_SUAVE_CANDIDATE', 'lane8_3', 'dixie_4'),
    ('H06', 'FUERTE_SUAVE_CANDIDATE', 'mos_2', 'yashar_4'),
    ('H07', 'SUAVE_SUAVE_CANDIDATE', 'lane8_1', 'dixie_4'),
    ('H08', 'SUAVE_SUAVE_CANDIDATE', 'mos_1', 'yashar_1'),
    ('H09', 'DIFICIL_CANDIDATE', 'lane8_1', 'dixie_2'),
    ('H10', 'DIFICIL_CANDIDATE', 'mos_4', 'yashar_4'),
]

def entry(path):
    return dict(path=path.relative_to(base.ROOT).as_posix(),sha256=base.sha256(path),size=path.stat().st_size)

def protected_paths():
    files=[base.ROOT/'main.py',base.ROOT/'.gitignore',base.ROOT/'scripts/build_melody_pair_gt.py',base.ROOT/'scripts/run_melody_poc1.py']
    for folder in ('src','frontend','output/melody_pair_gt','output/tonal_preflight_cens_poc'):
        files.extend(p for p in (base.ROOT/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts and 'node_modules' not in p.parts)
    return [p for p in files if p.exists()]

def freeze():
    files=[entry(p) for p in sorted(OUT.rglob('*')) if p.is_file() and p.name!='freeze_manifest.json' and 'browser-profile' not in p.parts and p.suffix!='.log']
    generators=[entry(base.ROOT/'scripts'/name) for name in ('build_human_harmony_preflight.py','prepare_human_harmony_pool.py','human_harmony_audit.html','validate_human_harmony_preflight.py','build_melody_pair_gt.py','run_melody_poc1.py')]
    (OUT/'freeze_manifest.json').write_text(json.dumps(dict(status='HUMAN_HARMONY_PENDING',dataset='DEVELOPMENT_CONTAMINATED',pair_count=10,generators=generators,files=files),indent=2),encoding='utf-8')

def main():
    if (OUT/'technical_report.json').exists():
        raise RuntimeError('Existing stimuli: do not regenerate a frozen batch.')
    protected=[entry(p) for p in protected_paths()]
    (OUT/'protected_before.json').write_text(json.dumps(protected,indent=2),encoding='utf-8')
    pool={p['id']:p for p in json.loads((OUT/'selection.json').read_text(encoding='utf-8'))}
    tracks={key:base.load_track(key) for key in ('lane8','dixie','mos','yashar')}
    # Only redirect the already-tested stimulus helpers; never call old main/UI.
    base.OUT=OUT
    base.CLIPS=OUT/'clips';base.MIXES=OUT/'mixes'
    base.CLIPS.mkdir(exist_ok=True);base.MIXES.mkdir(exist_ok=True)
    pairs=[]
    old=json.loads((base.ROOT/'output/melody_pair_gt/technical_report.json').read_text(encoding='utf-8'))
    old_signatures={(p['source_a'],p['start_a'],p['source_b'],p['start_b']) for p in old}
    for pair_id,bucket,a_id,b_id in SPECS:
        a,b=pool[a_id],pool[b_id]
        pair=base.build_pair((pair_id,bucket,a['track_id'],a['fraction'],b['track_id'],b['fraction'],0.0),tracks)
        assert (pair['source_a'],pair['start_a'],pair['source_b'],pair['start_b']) not in old_signatures
        pair.update(selection_a=a_id,selection_b=b_id,melody_evidence_a=a,melody_evidence_b=b,
                    human_label='',notes='',pitch_shift_a_semitones=0.0,
                    selection_basis='Manual combinations of a bounded fixed pool; existing global metadata is only a coarse filter.',
                    sampling_caveat='Buckets are listening intentions from arrangement position, not verified intensity labels. SegNet supports presence, not prominence. Softer evidence especially on B remains a limitation.',
                    structural_alignment='Frozen beat_index mod 32 = 0; tempo/beat lattice aligned. Musical phrase/downbeat validity requires human listening.',
                    technical_status='PREPARED_HUMAN_HARMONY_PENDING',
                    harmony_numeric_pass=False,
                    gate='Only HUMAN_HARMONY_PASS can later enter a separate competition audit.')
        pairs.append(pair)
        print(pair_id,a_id,b_id,flush=True)
    base.write_pairs_csv(pairs)
    (OUT/'technical_report.json').write_text(json.dumps(pairs,indent=2),encoding='utf-8')
    dataset_id=hashlib.sha256(''.join(p['mix']['sha256'] for p in pairs).encode()).hexdigest()[:16]
    ui=[]
    for p in pairs:
        row={k:p[k] for k in ('pair_id','track_a','track_b','start_a','end_a','start_b','end_b','bpm_a','stretch_rate_b')}
        row.update(duration=p['clip_a']['duration'],files=[p[k]['path'] for k in ('clip_a','clip_b','mix')],mix_sha256=p['mix']['sha256'])
        ui.append(row)
    template=(base.ROOT/'scripts/human_harmony_audit.html').read_text(encoding='utf-8')
    (OUT/'audit.html').write_text(template.replace('__DATA__',json.dumps(dict(dataset_id=dataset_id,pairs=ui),ensure_ascii=False).replace('</','<\\/')),encoding='utf-8')
    sections='\n'.join(f"| {p['pair_id']} | {p['track_a']} {p['start_a']:.3f}–{p['end_a']:.3f} | {p['track_b']} {p['start_b']:.3f}–{p['end_b']:.3f} | {p['selection_bucket']} |" for p in pairs)
    readme=f'''# Human Harmony Preflight — pending human audit

10 NEW candidates, 30 listening WAVs, four contaminated development tracks.
URL: http://127.0.0.1:8765/audit.html (server root is this directory).

Only harmony is judged. No human labels have been assigned. No competition audit exists here.
HUMAN_HARMONY_PASS means no perceived tonal clash invalidates the experiment, even if the melodies sound busy or compete.
FAIL: discard. AMBIGUOUS: not GT. TECHNICAL_INVALID: repair or discard, never interpret as harmonic conflict.

## Sampling and limitations

16 fixed 32-beat windows (25/42/60/78% of four previously used tracks) were examined with the existing frozen Melodic SegNet adapter/checkpoint.
No model installation, threshold tuning, harmonic inference, or automatic harmonic acceptance.
12 distinct windows selected. Weaker Dixieland 1/3 and Yashar 2/3 were not used.
Means for selected melody existence span 0.198–0.763; this is descriptive presence evidence, not a calibrated presence gate and not a prominence measure.
Lane 8 may include vocal melody: SegNet cannot establish instrumental lead identity. Human listening remains necessary.
Buckets are 3 stronger+stronger, 3 stronger+softer, 2 softer+softer, 2 difficult sampling INTENTIONS; actual intensity variety has not been human-verified.
They are hidden from the audit and must not become foreground/background GT. No candidates are represented as harmonic passes.
Global key metadata was reused, not re-estimated: Lane 8/Dixieland F Major (7B); M.O.S. F# Minor (11A)/Yashar B Minor (10A).
Numerical survival does not imply harmonic validity. The previous ten failed pairs were neither repaired nor overwritten.

## Technical preparation

44.1 kHz stereo PCM16; 32 common beats on existing LF Clock V1 → Anchor V2 lattices.
B is stretched to A using the existing librosa pitch-preserving phase vocoder (at most 4.171%). ZERO pitch shifts.
Solos matched to -18 LUFS, equal -6.0206 dB components in A+B, clipping checked after writing; safety attenuation documented if needed.
No EQ, ducking, limiter, or musical-content manipulation. Exact timestamps, source/lattice/audio hashes, gains, loudness, stretch and metadata provenance are in technical_report.json and pairs.csv.
Frozen beat phase is provisional, not human-confirmed phrase alignment. Audible timing/stretch issues use TECHNICAL_INVALID.

One Web Audio clock per playing pair: all three rendered modes start at the same scheduled time; switching changes only gains and never seeks the clock.
Loop enabled by default; switching pairs pauses the previous pair. Local storage and CSV/JSON export include dataset ID and mix hashes.
Export the completed responses for review; only HUMAN_HARMONY_PASS may advance in a later stage.

| Pair | A / seconds | B / seconds | Sampling intention |
|---|---|---|---|
{sections}

STOP HARMONIC NUMERIC RESEARCH remains active. No fresh holdout, production, Energy, Memory Cues, main frontend, or commit.
'''
    (OUT/'README.md').write_text(readme,encoding='utf-8')
    mismatches=[p['path'] for p in protected if base.sha256(base.ROOT/p['path'])!=p['sha256']]
    assert not mismatches,mismatches
    (OUT/'integrity.json').write_text(json.dumps(dict(protected_files=len(protected),mismatches=mismatches),indent=2),encoding='utf-8')
    freeze()

if __name__=='__main__':
    main()
