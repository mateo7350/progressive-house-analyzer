"""Alignment guarantees for the development-only unified map."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'/'frozen_evidence'))
from build_unified_layer_map import integrate,cells

class UnifiedLayerMapTest(unittest.TestCase):
    def test_partial_frames_are_duration_weighted(self):
        values,coverage=integrate([0,.3],[.3,1],[0,1],[0,.5,1])
        np.testing.assert_allclose(values,[.4,1]);np.testing.assert_allclose(coverage,[1,1])

    def test_missing_evidence_is_not_silence(self):
        values,coverage=integrate([0,2],[1,3],[.7,np.nan],[0,1,2,3])
        self.assertEqual(values[0],.7);self.assertTrue(np.isnan(values[1:]).all())
        np.testing.assert_allclose(coverage,[1,0,0])

    def test_native_centers_do_not_add_fft_delay(self):
        starts,ends=cells([1,1.05,1.1]);np.testing.assert_allclose(starts,[.975,1.025,1.075]);np.testing.assert_allclose(ends,[1.025,1.075,1.125])

    def test_beat_intervals_have_no_boundary_double_count(self):
        values,coverage=integrate([0,1],[1,2],[2,4],[0,1,2]);np.testing.assert_allclose(values,[2,4]);np.testing.assert_allclose(coverage,[1,1])

    def test_artifacts_preserve_grid_coverage_and_units(self):
        total=0
        for name in ('deadly_valentine','neurotransmitter','lane8'):
            p=ROOT/'output/unified_layer_map'/name
            data=json.loads(p.with_suffix('.json').read_text(encoding='utf-8'));raw=np.load(p.with_suffix('.npz'))
            grid=data['grid'];n=len(grid['beat_index']);total+=n
            np.testing.assert_allclose(grid['beat_end_seconds'][:-1],grid['beat_start_seconds'][1:])
            self.assertEqual(len(data['signals']),27)
            for key,values in data['signals'].items():
                self.assertEqual(len(values),n);self.assertTrue(np.isfinite(values).all())
                np.testing.assert_allclose(values,raw[key]);self.assertGreater(min(data['coverage'][key]),.999)
            for key in ('vocal_probability','melody_probability'):
                self.assertTrue(all(0<=v<=1 for v in data['signals'][key]))
            for key in ('pad_score','percussion_probability','energy','texture_score','fx_probability'):
                self.assertNotIn(key,data['signals'])
        self.assertEqual(total,512)

if __name__=='__main__':unittest.main()
