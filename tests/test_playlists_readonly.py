"""Playlist grouping for "Para revisar" / "Vocales" (read-only). Synthetic Rekordbox rows + a real read-only probe."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITERS = ROOT / "scripts" / "rekordbox_writers"
sys.path.insert(0, str(WRITERS))

import playlists_readonly as pl  # noqa: E402


class _Row:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _Query:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return list(self.rows)


class _Session:
    def __init__(self, playlists, links):
        self.playlists, self.links = playlists, links

    def query(self, model):
        return _Query(self.playlists if model is _Tables.DjmdPlaylist else self.links)


class _Tables:
    class DjmdPlaylist:
        pass

    class DjmdSongPlaylist:
        pass


class FolderPathTests(unittest.TestCase):
    def test_folder_hierarchy_becomes_a_path(self):
        rows = [
            _Row(ID="1", Name="Marcados", ParentID="root", Seq=1, Attribute=1),
            _Row(ID="10", Name="Close", ParentID="1", Seq=1, Attribute=0),
            _Row(ID="20", Name="Empty smart list", ParentID="root", Seq=2, Attribute=4),  # smart list: never a group
        ]
        links = [_Row(PlaylistID="10", ContentID="1")]
        out = pl.read_rekordbox_playlists(_Session(rows, links), _Tables)
        self.assertEqual(len(out), 1)  # the folder itself and the empty smart list are excluded
        self.assertEqual(out[0], {"id": "10", "name": "Close", "path": "Marcados > Close", "content_ids": ["1"]})

    def test_smart_list_with_no_stored_links_is_not_a_group(self):
        rows = [_Row(ID="1", Name="Todo", ParentID="root", Seq=1, Attribute=1), _Row(ID="2", Name="Peak", ParentID="1", Seq=1, Attribute=4)]
        out = pl.read_rekordbox_playlists(_Session(rows, []), _Tables)
        self.assertEqual(out, [])

    def test_a_playlist_without_tracks_is_not_a_group(self):
        rows = [_Row(ID="1", Name="Empty", ParentID="root", Seq=1, Attribute=0)]
        self.assertEqual(pl.read_rekordbox_playlists(_Session(rows, []), _Tables), [])


class PlaylistViewTests(unittest.TestCase):
    """read_playlist_view(): Rekordbox as it is, for the playlist screen."""

    def view(self):
        rows = {
            "DjmdPlaylist": [_Row(ID="f", Name="Todo", ParentID="root", Attribute=1, Seq=1),
                             _Row(ID="w", Name="Warm", ParentID="f", Attribute=0, Seq=2),
                             _Row(ID="old", Name="Borrada", ParentID="root", Attribute=0, Seq=3, rb_local_deleted=1),
                             _Row(ID="s", Name="Lista", ParentID="root", Attribute=4, Seq=4)],
            "DjmdSongPlaylist": [_Row(PlaylistID="w", ContentID="2", TrackNo=2), _Row(PlaylistID="w", ContentID="1", TrackNo=1),
                                 _Row(PlaylistID="w", ContentID="3", TrackNo=3, rb_local_deleted=1)],
            "DjmdCue": [_Row(ContentID="1", InMsec=500, Color=0, Comment="Voz", Kind=0),
                        _Row(ContentID="1", InMsec=900, Color=-1, Comment=None, Kind=0),
                        _Row(ContentID="1", InMsec=950, Color=4, Comment="", Kind=0, rb_local_deleted=1)],
            "DjmdContent": [_Row(ID="1", ArtistName="A", Title="Uno", BPM=12250, KeyName="Am", Rating=4, ColorID="5", Length=300, FolderPath="C:/1.wav"),
                            _Row(ID="2", ArtistName=None, Title="Dos", BPM=0, KeyName=None, Rating=153, ColorID="0", Length=0, FolderPath=None)],
        }

        class Column:
            def __eq__(self, other):
                return None

        tables = type("T", (), {name: type(name, (), {"Kind": Column(), "InMsec": None}) for name in rows})

        class Query(_Query):
            def filter(self, *_):
                return self

            def order_by(self, *_):
                return self

        session = type("S", (), {"query": lambda self, model: Query(rows[model.__name__])})()
        return pl.read_playlist_view(session, tables)

    def test_tree_keeps_rekordbox_order_and_drops_what_was_deleted(self):
        tree = self.view()["tree"]
        self.assertEqual([(n["name"], n["kind"], n["parentId"]) for n in tree],
                         [("Todo", "folder", None), ("Warm", "playlist", "f"), ("Lista", "smart", None)])
        self.assertEqual(tree[1]["contentIds"], ["1", "2"])

    def test_track_data_and_memory_cues(self):
        tracks = self.view()["tracks"]
        one, two = tracks["1"], tracks["2"]
        self.assertEqual((one["bpm"], one["key"], one["rating"], one["color"], one["durationSeconds"]), (122.5, "Am", 4, "green", 300))
        self.assertEqual([(c["ms"], c["color"]) for c in one["cues"]], [(500, "pink"), (900, None)])
        self.assertEqual((two["artist"], two["bpm"], two["key"], two["rating"], two["color"], two["durationSeconds"], two["cues"]),
                         ("", None, None, None, None, None, []))


class AssignGroupsTests(unittest.TestCase):
    def rb(self, pl_id, path, content_ids):
        return {"id": pl_id, "name": path.split(" > ")[-1], "path": path, "content_ids": content_ids}

    def test_track_in_two_rekordbox_playlists(self):
        rb = [self.rb("1", "Peak", ["100"]), self.rb("2", "Warm", ["100"])]
        tracks = [{"key": "100", "content_id": "100", "path": "a.wav", "in_rekordbox": True}]
        groups, membership = pl.assign_groups(tracks, rb, {})
        self.assertEqual(sorted(g["label"] for g in groups), ["Peak", "Warm"])
        self.assertEqual(len(membership["100"]), 2)

    def test_unimported_track_grouped_by_m3u8_name(self):
        m3u8 = {"Progressive": ["c:/dj library/bandcamp/villa.wav"]}
        tracks = [{"key": "pha_x", "content_id": None, "path": "C:\\DJ Library\\BandCamp\\Villa.wav", "in_rekordbox": False}]
        groups, membership = pl.assign_groups(tracks, [], m3u8)
        self.assertEqual(groups[0]["kind"], "m3u8")
        self.assertIn(pl.UNIMPORTED_LABEL, groups[0]["label"])
        self.assertEqual(membership["pha_x"], [groups[0]["id"]])

    # ---- 2026-10-07 (Discover "Fase 2" point 3): Registry playlist_name first, .m3u8 fallback ----
    def test_unimported_track_with_a_registry_playlist_name_is_grouped_by_it_not_m3u8(self):
        m3u8 = {"Old Tanda": ["c:/dj library/bandcamp/villa.wav"]}  # also listed here - must NOT win
        registry_names = {"c:/dj library/bandcamp/villa.wav": "PHA Nuevos"}
        tracks = [{"key": "pha_x", "content_id": None, "path": "C:\\DJ Library\\BandCamp\\Villa.wav", "in_rekordbox": False}]
        groups, membership = pl.assign_groups(tracks, [], m3u8, registry_playlist_names=registry_names)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["kind"], "registry")
        self.assertEqual(groups[0]["name"], "PHA Nuevos")
        self.assertIn(pl.UNIMPORTED_LABEL, groups[0]["label"])
        self.assertEqual(membership["pha_x"], [groups[0]["id"]])

    def test_unimported_track_with_no_registry_playlist_name_still_falls_back_to_m3u8(self):
        """The exact non-disappearing guarantee: a track the Registry doesn't know about (or knows with no
        playlist_name) is grouped exactly as it always was, via the old .m3u8 lookup."""
        m3u8 = {"Progressive": ["c:/dj library/bandcamp/villa.wav"]}
        tracks = [{"key": "pha_x", "content_id": None, "path": "C:\\DJ Library\\BandCamp\\Villa.wav", "in_rekordbox": False}]
        groups, membership = pl.assign_groups(tracks, [], m3u8, registry_playlist_names={})
        self.assertEqual(groups[0]["kind"], "m3u8")
        self.assertEqual(groups[0]["name"], "Progressive")
        self.assertEqual(membership["pha_x"], [groups[0]["id"]])

    def test_registry_playlist_names_defaults_to_none_without_breaking_old_callers(self):
        m3u8 = {"Progressive": ["a.wav"]}
        tracks = [{"key": "x", "content_id": None, "path": "a.wav", "in_rekordbox": False}]
        groups, _ = pl.assign_groups(tracks, [], m3u8)  # no registry_playlist_names kwarg at all
        self.assertEqual(groups[0]["kind"], "m3u8")

    def test_track_in_no_playlist_falls_into_sin_playlist(self):
        tracks = [{"key": "1", "content_id": "1", "path": "a.wav", "in_rekordbox": True}]
        groups, membership = pl.assign_groups(tracks, [], {})
        self.assertEqual(groups[0]["id"], pl.NO_PLAYLIST["id"])
        self.assertEqual(groups[0]["name"], "Sin playlist")

    def test_active_download_playlist_comes_first(self):
        rb = [self.rb("1", "Peak", ["1"])]
        m3u8 = {"Progressive": ["b.wav"]}
        tracks = [{"key": "1", "content_id": "1", "path": "a.wav", "in_rekordbox": True}, {"key": "2", "content_id": None, "path": "b.wav", "in_rekordbox": False}]
        groups, _ = pl.assign_groups(tracks, rb, m3u8, active="Progressive")
        self.assertEqual(groups[0]["kind"], "m3u8")
        self.assertTrue(groups[0]["active"])
        self.assertFalse(groups[1]["active"])

    def test_active_rekordbox_playlist_matched_by_last_path_segment(self):
        rb = [self.rb("1", "Marcados > Groove", ["1"])]
        tracks = [{"key": "1", "content_id": "1", "path": "a.wav", "in_rekordbox": True}]
        groups, _ = pl.assign_groups(tracks, rb, {}, active="Groove")
        self.assertTrue(groups[0]["active"])

    def test_sin_playlist_group_is_last(self):
        rb = [self.rb("1", "Peak", ["1"])]
        tracks = [{"key": "1", "content_id": "1", "path": "a.wav", "in_rekordbox": True}, {"key": "2", "content_id": "2", "path": "b.wav", "in_rekordbox": True}]
        groups, _ = pl.assign_groups(tracks, rb, {})
        self.assertEqual(groups[-1]["id"], pl.NO_PLAYLIST["id"])

    def test_group_totals_count_member_tracks(self):
        rb = [self.rb("1", "Peak", ["1", "2"])]
        tracks = [{"key": "1", "content_id": "1", "path": "a.wav", "in_rekordbox": True}, {"key": "2", "content_id": "2", "path": "b.wav", "in_rekordbox": True}]
        groups, _ = pl.assign_groups(tracks, rb, {})
        self.assertEqual(groups[0]["total"], 2)


class M3u8ReadingTests(unittest.TestCase):
    def test_reads_paths_normalized_and_skips_comments(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "Progressive.m3u8").write_text("#EXTM3U\nC:\\Music\\A.wav\n\n#comment\nC:/Music/B.mp3\n", encoding="utf-8")
            out = pl.read_m3u8_playlists(d)
            self.assertEqual(out["Progressive"], ["c:/music/a.wav", "c:/music/b.mp3"])

    def test_missing_directory_returns_empty(self):
        self.assertEqual(pl.read_m3u8_playlists(Path("/does/not/exist")), {})

    def test_active_download_playlist_from_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "pha-config.json"
            cfg.write_text('{"activeDownloadPlaylist": "Progressive"}', encoding="utf-8")
            self.assertEqual(pl.active_download_playlist(cfg), "Progressive")
            self.assertEqual(pl.active_download_playlist(Path(tmp) / "missing.json"), "")


class RegistryPlaylistNamesReadingTests(unittest.TestCase):
    """read_registry_playlist_names() - the Registry-side input to the Fase 2 point 3 fallback rule."""

    def _write(self, tmp, tracks):
        import json
        p = Path(tmp) / "track_registry.json"
        p.write_text(json.dumps({"schemaVersion": 1, "tracks": tracks}), encoding="utf-8")
        return p

    def test_reads_playlist_name_keyed_by_normalized_audio_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write(tmp, {
                "a": {"path": {"current_audio_path": "C:\\DJ Library\\BandCamp\\Villa.wav"},
                      "discover_classification": {"playlist_name": "PHA Nuevos"}},
            })
            self.assertEqual(pl.read_registry_playlist_names(p), {"c:/dj library/bandcamp/villa.wav": "PHA Nuevos"})

    def test_entries_with_no_playlist_name_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write(tmp, {
                "a": {"path": {"current_audio_path": "a.wav"}, "discover_classification": {"playlist_name": None}},
                "b": {"path": {"current_audio_path": "b.wav"}},  # no discover_classification section at all
            })
            self.assertEqual(pl.read_registry_playlist_names(p), {})

    def test_missing_or_unreadable_file_returns_empty_never_raises(self):
        self.assertEqual(pl.read_registry_playlist_names(Path("/does/not/exist/track_registry.json")), {})
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "track_registry.json"
            p.write_text("not json", encoding="utf-8")
            self.assertEqual(pl.read_registry_playlist_names(p), {})


class RealRekordboxReadOnlyTests(unittest.TestCase):
    """Reads the real master.db (Rekordbox closed, read-only session) and checks nothing is ever written."""

    def test_read_only_probe_never_flushes_or_commits(self):
        text = (WRITERS / "playlists_readonly.py").read_text(encoding="utf-8")
        for forbidden in ("session.add(", "session.commit(", "session.delete(", ".flush()"):
            self.assertNotIn(forbidden, text)

    def test_real_playlists_are_read_only_folders_and_attribute_filtering(self):
        try:
            from pyrekordbox import Rekordbox6Database
            from pyrekordbox.db6 import tables
            from pyrekordbox.db6.database import get_rekordbox_pid
        except ImportError:
            self.skipTest("pyrekordbox not available under this interpreter")
        import hashlib
        import os
        db_path = Path(os.environ["APPDATA"]) / "Pioneer" / "rekordbox" / "master.db"
        if not db_path.is_file() or get_rekordbox_pid():
            self.skipTest("master.db not available or Rekordbox is open")
        sha = lambda: hashlib.sha256(db_path.read_bytes()).hexdigest()
        before = sha()
        db = Rekordbox6Database(path=db_path, db_dir=db_path.parent)
        try:
            db.session.autoflush = False
            groups = pl.read_rekordbox_playlists(db.session, tables)
        finally:
            db.session.close()
            db.engine.dispose()
        self.assertEqual(before, sha())  # never modified by a read
        self.assertTrue(all(g["content_ids"] for g in groups))  # only playlists that actually have tracks
        self.assertTrue(all(isinstance(g["path"], str) and g["path"] for g in groups))


if __name__ == "__main__":
    unittest.main()
