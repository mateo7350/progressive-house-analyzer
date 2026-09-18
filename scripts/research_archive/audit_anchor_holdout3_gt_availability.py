"""Pre-inference identity-only Rekordbox availability audit; never reads ANLZ content."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[2]
AUDIO = ROOT / "audio/anchor_holdout3"
DATABASE = Path(r"C:\Users\mateh\AppData\Roaming\Pioneer\rekordbox\networkAnalyze6.db")
OUT = ROOT / "output/anchor_holdout3/gt_availability_pre_inference.json"
EXTENSIONS = {".wav", ".mp3", ".flac", ".aiff", ".aif", ".m4a", ".ogg"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def filename(path: str) -> str:
    return PureWindowsPath(path.replace("/", "\\")).name.casefold()


def main() -> None:
    audios = sorted(
        (path for path in AUDIO.iterdir() if path.is_file() and path.suffix.lower() in EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )
    if len(audios) != 15:
        raise RuntimeError(f"expected exactly 15 audio tracks, found {len(audios)}")

    wanted = {audio.name.casefold(): audio for audio in audios}
    uri = DATABASE.resolve().as_uri() + "?mode=ro&immutable=1"
    connection = sqlite3.connect(uri, uri=True)
    rows = list(connection.execute("SELECT SongFilePath, AnalyzeFilePath FROM manage_tbl"))
    connection.close()

    report = []
    for key, audio in wanted.items():
        audio_hash = sha256(audio)
        candidates = []
        for song_path, analyze_path in rows:
            if filename(song_path) != key:
                continue
            source = Path(song_path)
            dat = Path(analyze_path)
            item = {
                "song_path": song_path,
                "analyze_path": analyze_path,
                "source_exists": source.is_file(),
                "anlz_dat_exists": dat.is_file(),
            }
            if source.is_file():
                item["source_audio_sha256"] = sha256(source)
                item["audio_hash_matches"] = item["source_audio_sha256"] == audio_hash
            else:
                item["audio_hash_matches"] = False
            candidates.append(item)
        exact = [candidate for candidate in candidates if candidate["audio_hash_matches"] and candidate["anlz_dat_exists"]]
        status = "YES" if len(exact) == 1 else "AMBIGUOUS" if len(exact) > 1 else "NO"
        report.append(
            {
                "track": audio.name,
                "audio_path": str(audio.relative_to(ROOT)),
                "audio_sha256": audio_hash,
                "gt_available": status,
                "exact_identity_matches": len(exact),
                "candidates": candidates,
                "anlz_content_read": False,
                "pqtz_read": False,
                "pssi_read": False,
            }
        )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps([{"track": row["track"], "gt_available": row["gt_available"]} for row in report], indent=2))


if __name__ == "__main__":
    main()
