"""Tests for scripts/rekordbox_writers/wav_info_tags.py - read-only RIFF LIST/INFO tag reading (IART/INAM),
used by send_to_rekordbox_v1.py (2026-10-07, Joggen title fix) to source Title/Artist from the actual WAV
tags. Mirrors the same chunk layout frontend/devserver/wavMetadata.ts writes."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

from wav_info_tags import read_wav_info_tags  # noqa: E402


def _subchunk(cid: str, text: str) -> bytes:
    body = text.encode("utf-8") + b"\x00"
    if len(body) % 2:
        body += b"\x00"
    return cid.encode("ascii") + len(body).to_bytes(4, "little") + body


def _wav(info_fields: list[tuple[str, str]] | None = None) -> bytes:
    fmt = b"fmt " + (16).to_bytes(4, "little") + (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + \
        (44100).to_bytes(4, "little") + (88200).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
    data = b"data" + (4).to_bytes(4, "little") + b"\x00\x00\x00\x00"
    chunks = fmt + data
    if info_fields:
        info_body = b"INFO" + b"".join(_subchunk(cid, v) for cid, v in info_fields)
        chunks += b"LIST" + len(info_body).to_bytes(4, "little") + info_body
    return b"RIFF" + (4 + len(chunks)).to_bytes(4, "little") + b"WAVE" + chunks


class ReadWavInfoTagsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def _file(self, data: bytes, name="t.wav") -> Path:
        p = self.dir / name
        p.write_bytes(data)
        return p

    def test_reads_title_and_artist(self):
        p = self._file(_wav([("INAM", "Joggen"), ("IART", "Agustin Buttini")]))
        self.assertEqual(read_wav_info_tags(p), {"INAM": "Joggen", "IART": "Agustin Buttini"})

    def test_no_info_chunk_returns_empty(self):
        p = self._file(_wav(None))
        self.assertEqual(read_wav_info_tags(p), {})

    def test_only_title_present(self):
        p = self._file(_wav([("INAM", "Joggen")]))
        self.assertEqual(read_wav_info_tags(p), {"INAM": "Joggen"})

    def test_non_wav_file_returns_empty(self):
        p = self._file(b"not a wav at all")
        self.assertEqual(read_wav_info_tags(p), {})

    def test_missing_file_returns_empty_never_raises(self):
        self.assertEqual(read_wav_info_tags(self.dir / "does_not_exist.wav"), {})

    def test_truncated_chunk_returns_whatever_could_be_parsed(self):
        data = _wav([("INAM", "Joggen"), ("IART", "Agustin Buttini")])
        p = self._file(data[:-6])  # cuts off mid chunk
        out = read_wav_info_tags(p)
        self.assertIsInstance(out, dict)  # never raises, whatever it got back is fine


if __name__ == "__main__":
    unittest.main()
