import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

import audio_identity_v1 as aid  # noqa: E402
import perf_counters_v1 as perf  # noqa: E402
import rekordbox_sync as sync  # noqa: E402
import track_fingerprint_v1 as tf  # noqa: E402

SOUND = bytes(range(256)) * 64


def chunk(tag: bytes, payload: bytes, order: str) -> bytes:
    return tag + len(payload).to_bytes(4, order) + payload + (b"\0" if len(payload) & 1 else b"")


def wav(sound: bytes, title: str) -> bytes:
    body = b"WAVE" + chunk(b"fmt ", b"\1\0\2\0" + b"\0" * 12, "little") + chunk(b"LIST", title.encode(), "little") + chunk(b"data", sound, "little")
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def aiff(sound: bytes, title: str) -> bytes:
    body = b"AIFF" + chunk(b"COMM", b"\0" * 18, "big") + chunk(b"NAME", title.encode(), "big") + chunk(b"SSND", sound, "big")
    return b"FORM" + len(body).to_bytes(4, "big") + body


def mp3(sound: bytes, title: str) -> bytes:
    tag = title.encode()
    size = len(tag)
    head = b"ID3\3\0\0" + bytes([(size >> 21) & 127, (size >> 14) & 127, (size >> 7) & 127, size & 127])
    return head + tag + b"\xff\xfb" + sound + b"TAG" + title.encode().ljust(125, b"\0")[:125]


def flac(sound: bytes, title: str) -> bytes:
    info = b"\0" + (34).to_bytes(3, "big") + b"\5" * 34
    comment = bytes([0x84]) + len(title.encode()).to_bytes(3, "big") + title.encode()
    return b"fLaC" + info + comment + b"\xff\xf8" + sound


def m4a(sound: bytes, title: str) -> bytes:
    box = lambda t, p: (len(p) + 8).to_bytes(4, "big") + t + p  # noqa: E731
    return box(b"ftyp", b"M4A \0\0\0\0") + box(b"moov", title.encode()) + box(b"mdat", sound)


MAKERS = {".wav": wav, ".aiff": aiff, ".mp3": mp3, ".flac": flac, ".m4a": m4a}


class AudioIdentityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="pha_aid_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patch = mock.patch.object(aid, "cache_path", lambda: self.tmp / "cache.json")
        patch.start()
        self.addCleanup(patch.stop)
        aid._loaded = aid._loaded_from = None

    def write(self, name: str, data: bytes, mtime_ns: int | None = None) -> Path:
        p = self.tmp / name
        p.write_bytes(data)
        if mtime_ns is not None:
            os.utime(p, ns=(mtime_ns, mtime_ns))
        return p

    def reads(self, call):
        before = perf.COUNTS["audio_read"]
        value = call()
        return value, perf.COUNTS["audio_read"] - before

    def test_first_time_is_the_hash_of_the_whole_file_as_stored_plans_hold_it(self):
        p = self.write("a.wav", wav(SOUND, "one"))
        self.assertEqual(aid.identity(p), hashlib.sha256(p.read_bytes()).hexdigest())

    def test_an_unchanged_file_is_not_read_again(self):
        p = self.write("a.wav", wav(SOUND, "one"))
        first, n = self.reads(lambda: aid.identity(p))
        self.assertEqual(n, 1)
        aid._loaded = aid._loaded_from = None  # another process: only what is on disk
        again, n = self.reads(lambda: aid.identity(p))
        self.assertEqual((again, n), (first, 0))

    def test_editing_a_title_keeps_the_identity_in_every_format(self):
        for suffix, make in MAKERS.items():
            with self.subTest(suffix):
                p = self.write(f"t{suffix}", make(SOUND, "a title"))
                before = aid.identity(p)
                self.write(f"t{suffix}", make(SOUND, "a much longer title than before"))
                after, n = self.reads(lambda: aid.identity(p))
                self.assertEqual((after, n), (before, 1))

    def test_other_sound_is_another_identity_in_every_format(self):
        for suffix, make in MAKERS.items():
            with self.subTest(suffix):
                p = self.write(f"s{suffix}", make(SOUND, "t"))
                before = aid.identity(p)
                self.write(f"s{suffix}", make(SOUND[:-1] + b"\x07", "t"), mtime_ns=1_000_000_000)
                self.assertNotEqual(aid.identity(p), before)

    def test_same_size_and_date_is_only_noticed_by_the_read_before_writing(self):
        p = self.write("a.wav", wav(SOUND, "t"), mtime_ns=5_000_000_000)
        before = aid.identity(p)
        self.write("a.wav", wav(SOUND[::-1], "t"), mtime_ns=5_000_000_000)
        self.assertEqual(aid.identity(p), before)
        self.assertNotEqual(aid.identity(p, reread=True), before)
        self.assertNotEqual(aid.identity(p), before)  # and it stays noticed

    def test_a_renamed_file_with_a_new_title_keeps_the_identity(self):
        p = self.write("old.mp3", mp3(SOUND, "t"))
        before = aid.identity(p)
        p.unlink()
        self.assertEqual(aid.identity(self.write("new.mp3", mp3(SOUND, "another title"))), before)

    def test_two_files_that_both_exist_are_not_merged(self):
        a = self.write("a.mp3", mp3(SOUND, "a"))
        b = self.write("b.mp3", mp3(SOUND, "b"))
        self.assertNotEqual(aid.identity(a), aid.identity(b))

    def test_a_missing_file_raises_instead_of_looking_changed(self):
        with self.assertRaises(OSError):
            aid.identity(self.tmp / "gone.wav")

    def test_the_plan_fingerprint_survives_a_tag_edit(self):
        p = self.write("a.wav", wav(SOUND, "t"))
        stored = tf.track_identity("1", p)
        self.write("a.wav", wav(SOUND, "a new title"))
        self.assertEqual(tf.track_identity("1", p), stored)

    def test_the_hash_of_anything_that_is_not_audio_is_untouched(self):
        p = self.write("master.db", b"abc")
        self.assertEqual(sync.sha256(p), hashlib.sha256(b"abc").hexdigest())
        self.write("master.db", b"abd", mtime_ns=1)
        self.assertEqual(sync.sha256(p), hashlib.sha256(b"abd").hexdigest())


if __name__ == "__main__":
    unittest.main()
