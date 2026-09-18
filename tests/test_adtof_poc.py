import unittest,sys,json
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'/'research_archive'))
try:
    from run_adtof_poc import OUT,MAP,event_counts,adtof
except ModuleNotFoundError as exc:
    if exc.name in ('torch','pretty_midi','importlib_resources','mido'):
        raise unittest.SkipTest('ADTOF tests require the isolated experimental runtime') from exc
    raise

class AdtofPocTest(unittest.TestCase):
    def test_half_open_event_counts(self):
        np.testing.assert_array_equal(event_counts([-1,0,1,2],[0,1,2]),[1,1])
    def test_default_picker_is_novelty_not_probability_threshold(self):
        constant=np.ones((100,5),dtype=np.float32)
        self.assertTrue(all(len(v)==0 for v in adtof.PeakPicker().pick(constant)[0].values()))
        impulse=np.zeros((100,5),dtype=np.float32);impulse[50,1]=1
        self.assertEqual(adtof.PeakPicker().pick(impulse)[0][38],[.5])
    def test_saved_events_match_raw_default_picker_and_source_clock(self):
        for id in ('deadly_valentine','neurotransmitter','lane8'):
            track=json.loads((OUT/f'{id}.json').read_text(encoding='utf-8'));raw=np.load(OUT/f'{id}_raw.npz')
            picked=adtof.PeakPicker().pick(raw['activations'])[0]
            self.assertEqual(raw['activations'].shape[1],5)
            self.assertTrue(np.isfinite(raw['activations']).all())
            np.testing.assert_allclose(raw['source_times'],np.arange(len(raw['source_times']))/100+track['offset'])
            for name,d in track['classes'].items():
                ev=np.array(picked[d['midi']])+track['offset'];ev=ev[(ev>=track['range'][0])&(ev<track['range'][1])]
                np.testing.assert_array_equal(ev,d['events']);self.assertEqual(sum(d['count']),len(ev))
    def test_rms_and_activity_are_unchanged_and_not_fused(self):
        for id in ('deadly_valentine','neurotransmitter','lane8'):
            t=json.loads((OUT/f'{id}.json').read_text(encoding='utf-8'))
            original=json.loads((MAP/f'{id}.json').read_text(encoding='utf-8'))
            activity=json.loads((MAP/f'activity_poc/{id}.json').read_text(encoding='utf-8'))
            self.assertEqual(set(t['classes']['cymbals']['rms']),{'ride','crash'})
            for d in t['classes'].values():
                for comp,v in d['rms'].items():self.assertEqual(v,original['signals'][comp+'_rms'])
                for comp,v in d['activity'].items():self.assertEqual(v,activity['components'][comp]['curves']['flux_mean'])

if __name__=='__main__':unittest.main()
