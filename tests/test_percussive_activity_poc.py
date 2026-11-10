"""Physical properties and time semantics, not labels fitted to development."""
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'/'research_archive'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from percussive_activity_poc import features,summarize_native,acf_at,HOP
    _MISSING_DEP = None
except ImportError as e:
    _MISSING_DEP = str(e)

from venv_guard import skip_module_if_missing  # noqa: E402


def setUpModule():
    skip_module_if_missing(_MISSING_DEP, ".venv (not .venv-rekordbox-audit)")


class PercussiveActivityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sr=44100
        t=np.arange(cls.sr*3)/cls.sr
        cls.tone=.1*np.sin(2*np.pi*100*t)
        cls.pulsed=cls.tone*np.exp(-30*(t%.5))
        cls.steady=features(cls.tone,cls.sr)[0]
        cls.attack=features(cls.pulsed,cls.sr)[0]

    def test_silence_has_no_events_or_activity(self):
        data,peaks,prom,candidates=features(np.zeros(44100),44100)
        self.assertEqual(len(candidates),0)
        self.assertEqual(len(peaks),0)
        self.assertTrue(all(np.all(x==0) for x in data.values()))

    def test_attacks_distinguish_steady_tone_despite_lower_rms(self):
        keep=slice(100,-100)
        self.assertLess(self.attack['short_rms'][keep].mean(),self.steady['short_rms'][keep].mean())
        self.assertGreater(self.attack['flux'][keep].mean(),self.steady['flux'][keep].mean())
        self.assertGreater(self.attack['rms_attack'][keep].mean(),self.steady['rms_attack'][keep].mean())

    def test_linear_evidence_retains_gain_not_probability(self):
        scaled=features(self.pulsed*.25,self.sr)[0]
        for key in ('flux','flux_low','flux_mid','flux_high','rms_attack','short_rms'):
            np.testing.assert_allclose(scaled[key],self.attack[key]*.25,rtol=1e-6,atol=1e-10)

    def test_half_open_event_boundaries(self):
        times=np.arange(0,2,HOP/44100)
        data={'onset':np.ones(len(times)),'flux':np.ones(len(times)),'rms_attack':np.ones(len(times))}
        events=dict(candidate_times=np.array([0.,1.,2.]),candidate_rms=np.ones(3),peak_times=np.array([0.,1.,2.]),peak_prominence=np.ones(3))
        result=summarize_native(times,data,events,np.array([0.,1.,2.]))
        np.testing.assert_array_equal(result['event_count'],[1,1])
        np.testing.assert_array_equal(result['prominence_rate'],[1,1])

    def test_periodicity_not_defined_for_flat_or_too_short(self):
        self.assertIsNone(acf_at(np.ones(100),10))
        self.assertIsNone(acf_at(np.arange(3),10))

    def test_periodicity_recovers_repetition_without_activity_gate(self):
        x=np.tile([1.,0.,0.,0.],20)
        self.assertAlmostEqual(acf_at(x,4),1.)
        self.assertAlmostEqual(acf_at(x*1e-6,4),1.)

if __name__=='__main__':unittest.main()
