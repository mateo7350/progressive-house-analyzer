"""Prepare MP3-only, non-destructive DJ Tagger benchmark inputs.

Existing MP3 paths are referenced in the manifest.  WAV sources are converted
once to 320 kbps CBR MP3 copies under the benchmark output directory.  Audio
sources are never written, moved, tagged, or renamed.
"""

from __future__ import annotations

import csv
import hashlib
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "output" / "peak_rating_reopen_model_v1" / "01_dataset.csv"
OUT = ROOT / "output" / "external_energy_benchmark_v1"
TEMP = OUT / "dj_tagger_temp_audio"
MANIFEST = OUT / "dj_tagger_benchmark_audio_manifest.csv"


def safe_name(content_id: str, path: Path) -> str:
    digest = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:10]
    return f"{content_id}_{digest}.mp3"


def valid_mp3(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 4096


def main() -> int:
    TEMP.mkdir(parents=True, exist_ok=True)
    with DATASET.open("r", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))

    results: list[dict[str, str]] = []
    failures = 0
    total_wav = sum(Path(r["file_path"]).suffix.lower() == ".wav" for r in rows)
    wav_index = 0
    for idx, row in enumerate(rows, start=1):
        source = Path(row["file_path"])
        suffix = source.suffix.lower()
        benchmark_path = source
        transcoded = False
        status = "READY_DIRECT_MP3"
        detail = ""
        if not source.is_file():
            status = "FAILED_SOURCE_MISSING"
            detail = "source path does not exist"
            failures += 1
        elif suffix == ".wav":
            wav_index += 1
            benchmark_path = TEMP / safe_name(row["ContentID"], source)
            transcoded = True
            if valid_mp3(benchmark_path):
                status = "READY_TRANSCODE_CACHE_HIT"
            else:
                print(f"[{idx}/{len(rows)}] WAV {wav_index}/{total_wav}: {row['artist']} - {row['title']}", flush=True)
                cmd = [
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(source), "-map_metadata", "-1", "-vn",
                    "-codec:a", "libmp3lame", "-b:a", "320k", "-f", "mp3",
                    str(benchmark_path),
                ]
                completed = subprocess.run(cmd, capture_output=True, text=True)
                if completed.returncode != 0 or not valid_mp3(benchmark_path):
                    status = "FAILED_TRANSCODE"
                    detail = (completed.stderr or "ffmpeg output missing").strip()[:1000]
                    failures += 1
                else:
                    status = "READY_TRANSCODED_320K_CBR"
        elif suffix != ".mp3":
            status = "FAILED_UNSUPPORTED_SOURCE_FORMAT"
            detail = suffix or "no extension"
            failures += 1
        results.append({
            "ContentID": row["ContentID"], "artist": row["artist"], "title": row["title"],
            "original_path": str(source), "benchmark_path": str(benchmark_path),
            "was_transcoded": str(transcoded).lower(), "status": status, "detail": detail,
        })

    with MANIFEST.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(results[0]))
        writer.writeheader()
        writer.writerows(results)
    print(f"prepared={len(results) - failures} failed={failures} manifest={MANIFEST}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
