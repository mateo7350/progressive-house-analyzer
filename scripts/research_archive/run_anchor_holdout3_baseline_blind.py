"""Create ANCHOR HOLDOUT3 lattices using the unchanged frozen LF clock."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.research_archive.run_downbeat_holdout2_blind import frozen_lattice

AUDIO = ROOT / "audio/anchor_holdout3"
OUT = ROOT / "output/anchor_holdout3"
BLIND = OUT / "blind"
AVAILABILITY = OUT / "gt_availability_pre_inference.json"
EXTENSIONS = {".wav", ".mp3", ".flac", ".aiff", ".aif", ".m4a", ".ogg"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> None:
    if BLIND.exists():
        raise RuntimeError(f"refusing to overwrite {BLIND}")
    availability = json.loads(AVAILABILITY.read_text(encoding="utf-8"))
    audited = {row["track"]: row["audio_sha256"] for row in availability}
    audios = sorted(
        (path for path in AUDIO.iterdir() if path.is_file() and path.suffix.lower() in EXTENSIONS),
        key=lambda path: path.name.casefold(),
    )
    if len(audios) != 15:
        raise RuntimeError(f"expected 15 tracks, found {len(audios)}")
    BLIND.mkdir(parents=True)
    for audio in audios:
        audio_hash = sha256(audio)
        if audio_hash != audited.get(audio.name):
            raise RuntimeError(f"dataset changed after audit: {audio}")
        beats, clock = frozen_lattice(audio)
        track_dir = BLIND / audio.stem
        track_dir.mkdir()
        beats_path = track_dir / "beats.csv"
        with beats_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["beat_index", "timestamp"])
            writer.writerows((index, f"{timestamp:.9f}") for index, timestamp in enumerate(beats))
        baseline = {
            "track": audio.name,
            "audio_path": str(audio.relative_to(ROOT)),
            "audio_sha256": audio_hash,
            "frozen_bpm": float(clock["bpm"]),
            "frozen_period_seconds": float(clock["period_seconds"]),
            "frozen_anchor_seconds": float(clock["anchor_seconds"]),
            "beat_count": int(len(beats)),
            "baseline_clock": clock,
            "blind": True,
            "reference_data_read": False,
        }
        (track_dir / "baseline.json").write_text(json.dumps(baseline, indent=2), encoding="utf-8")
        print(json.dumps({"track": audio.name, "baseline_complete": True}), flush=True)


if __name__ == "__main__":
    main()
