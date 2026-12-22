"""The one-off listening tool: simultaneous mix, answers saved at once, comparison with the rule's prediction."""
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "dev"))
import loop_listening_v1 as ll  # noqa: E402


class MixTests(unittest.TestCase):
    def test_the_pad_and_the_excerpt_sound_at_the_same_time(self):
        fr = np.sin(np.linspace(0, 200, 4000)) * 0.3
        pad = np.cos(np.linspace(0, 90, 4000))
        out = ll.mix_simultaneous(fr, pad)
        self.assertEqual(len(out), 4000)
        # sample by sample: removing the excerpt leaves exactly the scaled pad (never one after the other)
        scaled = ll.rms(fr) * 10 ** (ll.PAD_DB / 20) * pad / ll.rms(pad)
        self.assertTrue(np.allclose(out, fr + scaled))

    def test_the_peak_stays_under_minus_one_dbfs(self):
        out = ll.mix_simultaneous(np.ones(1000) * 0.95, np.ones(1000))
        self.assertLessEqual(float(np.abs(out).max()), 0.89 + 1e-9)

    def test_a_shorter_pad_cuts_the_mix_to_its_length(self):
        self.assertEqual(len(ll.mix_simultaneous(np.ones(100) * 0.2, np.ones(60))), 60)


class AnswersTests(unittest.TestCase):
    def test_answers_are_saved_and_can_be_changed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.json"
            ll.save_answer(p, "case_1", "compatible")
            ll.save_answer(p, "case_2", "choca")
            data = ll.save_answer(p, "case_1", "choca")
            self.assertEqual({k: v["answer"] for k, v in data.items()}, {"case_1": "choca", "case_2": "choca"})

    def test_only_the_two_answers_are_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                ll.save_answer(Path(d) / "a.json", "case_1", "tal vez")

    def test_compare_matches_compatible_with_compatible_and_choca_with_real_mix(self):
        key = [{"id": "case_1", "predicted": "compatible", "artist": "A", "title": "T"},
               {"id": "case_2", "predicted": "mezcla", "artist": "B", "title": "U"},
               {"id": "case_3", "predicted": "mezcla", "artist": "C", "title": "V"}]
        rows = ll.compare(key, {"case_1": {"answer": "compatible"}, "case_2": {"answer": "compatible"}})
        self.assertEqual([r["agree"] for r in rows], [True, False, None])


class ServerTests(unittest.TestCase):
    def test_a_click_is_saved_by_the_server_and_a_bad_one_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            base, site = Path(d), Path(d) / "site"
            site.mkdir()
            (site / "cases_public.json").write_text(json.dumps([{"id": "case_1"}]), encoding="utf-8")
            old = ll.BASE, ll.SITE
            ll.BASE, ll.SITE = base, site
            server = ThreadingHTTPServer(("127.0.0.1", 0), ll.Handler)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                url = f"http://127.0.0.1:{server.server_address[1]}"

                def post(body):
                    req = urllib.request.Request(url + "/answer", data=json.dumps(body).encode(), method="POST")
                    return urllib.request.urlopen(req).status

                self.assertEqual(post({"id": "case_1", "answer": "choca"}), 200)
                self.assertEqual(json.loads(urllib.request.urlopen(url + "/answers").read())["case_1"]["answer"], "choca")
                for bad in ({"id": "case_9", "answer": "choca"}, {"id": "case_1", "answer": "x"}):
                    with self.assertRaises(urllib.error.HTTPError) as ctx:
                        post(bad)
                    self.assertEqual(ctx.exception.code, 400)
            finally:
                server.shutdown()
                server.server_close()
                ll.BASE, ll.SITE = old


if __name__ == "__main__":
    unittest.main()
