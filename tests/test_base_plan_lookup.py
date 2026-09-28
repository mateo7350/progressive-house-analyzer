"""review_api._base_plan_for with a pre-built plan list (vocal-list's speed-up) must find exactly what the original
lookup found - the FIRST plan that matches, in list order - and cmd_vocal_list must build the list only once.

All data is invented in memory: nothing under data/, output/ or Rekordbox is read or written (the commands' file and
database helpers are replaced by fakes)."""
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(WRITERS))

try:
    import pyrekordbox  # noqa: F401  (review_api imports it)
    HAS_PYREKORDBOX = True
except ImportError:
    HAS_PYREKORDBOX = False


def original_base_plan_for(ctx: dict, plans: list[dict]):
    """The lookup as it was before the speed-up (it rebuilt ``plans`` = _base_plans() on every call), kept verbatim."""
    for p in plans:
        if (ctx["source"] == "old" and p.get("content_id") == ctx["content_id"]) or (ctx["source"] == "new" and p.get("track_id") == ctx["track_id"]):
            return p
    return None


def invented_plans() -> list[dict]:
    return [
        {"name": "old A (first)", "source": "old", "content_id": "100", "path": "a.wav"},
        {"name": "dev B", "source": "dev", "content_id": "200", "path": "b.wav"},
        {"name": "old A (duplicate, must lose)", "source": "old", "content_id": "100", "path": "a2.wav"},
        {"name": "new C", "source": "new", "content_id": None, "track_id": "t1", "path": "c.wav"},
        {"name": "new C (duplicate, must lose)", "source": "new", "content_id": None, "track_id": "t1", "path": "c2.wav"},
        {"name": "new D", "source": "new", "content_id": None, "track_id": "t2", "path": "d.wav"},
        {"name": "no ids", "source": "dev", "path": "e.wav"},
    ]


def invented_contexts() -> list[dict]:
    return [
        {"source": "old", "content_id": "100", "track_id": None},   # first of two duplicates
        {"source": "old", "content_id": "200", "track_id": None},   # matches a NON-old plan too (the rule never checked it)
        {"source": "new", "content_id": None, "track_id": "t1"},    # first of two duplicates
        {"source": "new", "content_id": None, "track_id": "t2"},
        {"source": "old", "content_id": "999", "track_id": None},   # no plan
        {"source": "new", "content_id": None, "track_id": "t9"},    # no plan
        {"source": "new", "content_id": None, "track_id": None},    # matches the first plan with no track_id at all
        {"source": "old", "content_id": None, "track_id": None},    # matches the first plan with no content_id
        {"source": "other", "content_id": "100", "track_id": "t1"},  # neither rule applies
    ]


@unittest.skipUnless(HAS_PYREKORDBOX, "review_api needs pyrekordbox (.venv-rekordbox-audit)")
class BasePlanLookupTests(unittest.TestCase):
    def setUp(self):
        import review_api
        self.api = review_api

    def test_same_plan_object_as_the_original_lookup_for_every_context(self):
        plans = invented_plans()
        for ctx in invented_contexts():
            with self.subTest(ctx=ctx):
                self.assertIs(self.api._base_plan_for(ctx, plans), original_base_plan_for(ctx, plans))

    def test_first_match_wins(self):
        plans = invented_plans()
        self.assertEqual(self.api._base_plan_for({"source": "old", "content_id": "100"}, plans)["name"], "old A (first)")
        self.assertEqual(self.api._base_plan_for({"source": "new", "track_id": "t1"}, plans)["name"], "new C")

    def test_without_a_list_it_still_builds_one_itself(self):
        plans = invented_plans()
        with mock.patch.object(self.api, "_base_plans", return_value=plans) as built:
            for ctx in invented_contexts():
                self.assertIs(self.api._base_plan_for(ctx), original_base_plan_for(ctx, plans))
        self.assertEqual(built.call_count, len(invented_contexts()))

    def test_vocal_list_builds_the_plan_list_once_and_looks_up_the_same_plans(self):
        api, sync, vq, pl = self.api, self.api.sync, self.api.vq, self.api.pl
        plans, ctxs = invented_plans(), [c for c in invented_contexts() if c["source"] in ("old", "new")]
        for c in ctxs:
            c.setdefault("path", "x.wav")
        looked_up = []

        def fake_find_track(session, tables, plan):
            looked_up.append(plan)
            return None, "NOT_FOUND"

        fake_db = mock.Mock()
        with mock.patch.object(api, "_base_plans", return_value=plans) as built, \
                mock.patch.object(api, "_open_db", return_value=(fake_db, mock.Mock(), lambda: None)), \
                mock.patch.object(api, "_close"), \
                mock.patch.object(api, "_read_groups", return_value=([], {}, False)), \
                mock.patch.object(sync, "sha256", return_value="same"), \
                mock.patch.object(sync, "_find_track", side_effect=fake_find_track), \
                mock.patch.object(vq, "old_contexts", return_value=[c for c in ctxs if c["source"] == "old"]), \
                mock.patch.object(vq, "new_contexts", return_value=[c for c in ctxs if c["source"] == "new"]), \
                mock.patch.object(vq, "load_policy", return_value={}), \
                mock.patch.object(vq, "build_questions", return_value=[]), \
                mock.patch.object(pl, "group_sort_index", return_value={}):
            res = api.cmd_vocal_list({"playlist": ""})
        self.assertTrue(res["ok"])
        self.assertEqual(built.call_count, 1, "the plan list is built once per vocal-list, not once per track")
        ordered = [c for c in ctxs if c["source"] == "old"] + [c for c in ctxs if c["source"] == "new"]
        expected = [p for p in (original_base_plan_for(c, plans) for c in ordered) if p is not None]
        self.assertEqual(len(looked_up), len(expected))
        for got, want in zip(looked_up, expected):
            self.assertIs(got, want)


if __name__ == "__main__":
    unittest.main()
