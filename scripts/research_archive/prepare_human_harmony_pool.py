"""Bounded melody-presence sampling; no harmonic inference or pair verdicts."""
import json
from pathlib import Path
import importlib.util
import sys
import numpy as np
import soundfile as sf
# Reuse the existing pure-Python package, without mixing binary site-packages.
package = Path(__file__).resolve().parents[2] / '.venv/Lib/site-packages/pyloudnorm/__init__.py'
spec = importlib.util.spec_from_file_location('pyloudnorm', package)
module = importlib.util.module_from_spec(spec)
sys.modules['pyloudnorm'] = module
spec.loader.exec_module(module)
import build_melody_pair_gt as base
from run_melody_poc1 import run_melodic_segnet

OUT = base.ROOT / 'output/human_harmony_preflight'

def main():
    pool = OUT / 'selection'
    pool.mkdir(parents=True, exist_ok=True)
    rows = []
    for track_id in ('lane8', 'dixie', 'mos', 'yashar'):
        track = base.load_track(track_id)
        for index, fraction in enumerate((0.25, 0.42, 0.60, 0.78)):
            name = f'{track_id}_{index+1}'
            window = base.choose_window(track, fraction)
            wav, raw = pool / f'{name}.wav', pool / f'{name}.npz'
            if not raw.exists():
                sf.write(wav, base.read_window(track, window), base.TARGET_SR, subtype='FLOAT')
                run_melodic_segnet(wav, raw)
            meta = json.loads(raw.with_suffix('.json').read_text(encoding='utf-8'))
            with np.load(raw) as data:
                existence = data['melody_existence']
                quarters = [float(np.mean(x)) for x in np.array_split(existence, 4)]
            row = dict(id=name, track_id=track_id, fraction=fraction, window=window,
                       source=track['source'], source_sha256=track['source_sha256'],
                       lattice=track['lattice'], lattice_sha256=base.sha256(base.ROOT / track['lattice']),
                       audio_sha256=base.sha256(wav), raw_sha256=base.sha256(raw),
                       melody_existence_mean=meta['melody_existence_mean'],
                       melody_existence_quarter_means=quarters,
                       checkpoint_sha256=meta['checkpoint_sha256'],
                       note='Presence evidence only; not prominence, harmony, or human GT.')
            rows.append(row)
            (OUT / 'selection.json').write_text(json.dumps(rows, indent=2), encoding='utf-8')
            print(name, round(row['melody_existence_mean'],3), quarters, flush=True)

if __name__ == '__main__':
    main()
