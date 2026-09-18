"""Frozen RHYTHMIC_ENERGY V1 signal, cache, and library-ranking primitives."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import math
from pathlib import Path
from typing import Iterable


AUDIO_SUFFIXES = {".wav", ".mp3"}
MINIMUM_LIBRARY_SIZE = 25
RATING_VALUES = {1: 51, 2: 102, 3: 153, 4: 204, 5: 255}
N_FFT = 2048
HOP_LENGTH = 512
PIPELINE_SCHEMA = "rhythmic_energy_v1_batch_1"


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_sha256(path: str | Path) -> str:
    return sha256_file(path)


def pipeline_signature() -> str:
    """Hash every frozen component/parameter that can alter a raw result."""
    root = Path(__file__).resolve().parents[1]
    components = {
        "schema": PIPELINE_SCHEMA,
        "timing": {"clock": "LF Clock V1", "clock_source_sha256": source_sha256(root / "src" / "beat_clock.py"),
                   "anchor": "Anchor V2", "anchor_source_sha256": source_sha256(root / "src" / "beat_anchor.py"),
                   "beat_this_version": "1.1.0", "beat_this_checkpoint": "final0",
                   "beat_this_checkpoint_sha256": "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331"},
        "audio_loading_source_sha256": source_sha256(root / "src" / "audio_loader.py"),
        "quadrature": "complete consecutive 32-beat blocks from Anchor V2 lattice",
        "rhythm": {"hpss": "librosa defaults", "n_fft": N_FFT, "hop_length": HOP_LENGTH,
                   "onset_strength": "librosa.onset.onset_strength(y=percussive, sr=sr, hop_length=512, n_fft=2048)",
                   "onset_detect": "librosa.onset.onset_detect(onset_envelope=onset) defaults",
                   "metric": "count(events inside quadrature)/32"},
        "librosa_version": importlib.metadata.version("librosa"),
        "module_source_sha256": source_sha256(__file__),
    }
    return hashlib.sha256(json.dumps(components, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def discover_audio(input_root: str | Path) -> list[Path]:
    root = Path(input_root).resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    return sorted((path for path in root.rglob("*") if path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES),
                  key=lambda path: path.as_posix().lower())


def deduplicate_paths(paths: Iterable[Path]) -> tuple[list[dict], list[dict], list[dict]]:
    """Return canonical unique files, duplicate records, and SHA failures."""
    canonical: dict[str, Path] = {}
    duplicates, failures = [], []
    for path in paths:
        try:
            digest = sha256_file(path)
        except Exception as error:  # a bad input must not enter the population
            failures.append({"path": str(path), "sha256": "", "stage": "sha256", "error": f"{type(error).__name__}: {error}"})
            continue
        if digest in canonical:
            duplicates.append({"path": str(path), "sha256": digest, "canonical_path": str(canonical[digest]),
                               "status": "DUPLICATE_AUDIO_EXCLUDED"})
        else:
            canonical[digest] = path
    unique = [{"path": str(path), "sha256": digest} for digest, path in canonical.items()]
    return unique, duplicates, failures


def complete_quadratures(beat_times: Iterable[float], duration_seconds: float) -> list[dict]:
    beats = [float(value) for value in beat_times]
    if any(not math.isfinite(value) for value in beats) or any(b <= a for a, b in zip(beats, beats[1:])):
        raise ValueError("invalid non-monotonic beat lattice")
    if not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise ValueError("invalid duration")
    starts = list(range(0, len(beats) - 31, 32))
    rows = []
    for number, beat_index in enumerate(starts, 1):
        # Complete 32-beat support is required. The final boundary follows the
        # historical POC convention: next quadrature start, otherwise track end.
        if beat_index + 31 >= len(beats):
            continue
        start = beats[beat_index]
        end = beats[starts[number]] if number < len(starts) else min(float(duration_seconds), beats[-1])
        if end > start and end >= beats[beat_index + 31]:
            rows.append({"quadrature": number, "beat_index": beat_index,
                         "start_seconds": start, "end_seconds": end})
    return rows


def analyze_audio(path: str | Path, signature: str) -> dict:
    """Execute exactly the frozen timing and V2 rhythm-event path for one file."""
    import librosa
    import numpy as np

    from src.audio_loader import load_audio
    from src.beat_anchor import refine_anchor
    from src.beat_clock import build_frozen_lf_lattice

    audio_path = Path(path).resolve()
    audio, sample_rate = load_audio(audio_path)
    clock = refine_anchor(audio_path, build_frozen_lf_lattice(audio, sample_rate))
    if clock.get("anchor_method") != "beatthis_v2":
        raise RuntimeError(f"TIMING_ANCHOR_V2_UNAVAILABLE: {clock.get('anchor_v2_error', clock.get('anchor_method'))}")
    duration = float(len(audio) / sample_rate)
    quadratures = complete_quadratures(clock["beat_times"], duration)
    if not quadratures:
        raise RuntimeError("NO_COMPLETE_32_BEAT_QUADRATURES")
    stft = librosa.stft(audio, n_fft=N_FFT, hop_length=HOP_LENGTH)
    _harmonic, percussive_spec = librosa.decompose.hpss(stft)
    percussive = librosa.istft(percussive_spec, hop_length=HOP_LENGTH, length=len(audio)).astype(np.float32)
    onset = librosa.onset.onset_strength(y=percussive, sr=sample_rate, hop_length=HOP_LENGTH, n_fft=N_FFT).astype(float)
    onset_times = librosa.frames_to_time(np.arange(len(onset)), sr=sample_rate, hop_length=HOP_LENGTH)
    onset_frames = np.asarray(librosa.onset.onset_detect(onset_envelope=onset), dtype=int)
    onset_frames = onset_frames[(onset_frames >= 0) & (onset_frames < len(onset_times))]
    event_times = onset_times[onset_frames]
    for row in quadratures:
        count = int(np.sum((event_times >= row["start_seconds"]) & (event_times < row["end_seconds"])))
        row.update({"event_count": count, "n_beats": 32, "rhythm_activity": count / 32.0})
    raw = float(np.mean([row["rhythm_activity"] for row in quadratures]))
    if not math.isfinite(raw):
        raise RuntimeError("NONFINITE_RHYTHMIC_ENERGY_RAW")
    return {"schema_version": PIPELINE_SCHEMA, "analysis_status": "SUCCESS", "audio_sha256": sha256_file(audio_path),
            "source_path": str(audio_path), "pipeline_signature": signature, "duration_seconds": duration,
            "timing_status": "ANCHOR_V2", "beat_count": int(clock["beat_count"]),
            "complete_quadrature_count": len(quadratures), "onset_event_count": int(len(event_times)),
            "quadratures": quadratures, "rhythmic_energy_raw": raw}


def artifact_valid(artifact: object, audio_sha: str, signature: str) -> bool:
    if not isinstance(artifact, dict):
        return False
    raw = artifact.get("rhythmic_energy_raw")
    return (artifact.get("analysis_status") == "SUCCESS" and artifact.get("audio_sha256") == audio_sha and
            artifact.get("pipeline_signature") == signature and isinstance(artifact.get("quadratures"), list) and
            len(artifact["quadratures"]) >= 1 and isinstance(raw, (int, float)) and math.isfinite(raw))


class CacheStore:
    def __init__(self, root: str | Path, signature: str):
        self.root, self.signature = Path(root), signature

    def path_for(self, audio_sha: str) -> Path:
        return self.root / audio_sha / f"{self.signature}.json"

    def load(self, audio_sha: str) -> dict | None:
        path = self.path_for(audio_sha)
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return artifact if artifact_valid(artifact, audio_sha, self.signature) else None

    def save(self, artifact: dict) -> Path:
        path = self.path_for(artifact["audio_sha256"])
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
        return path


def tie_aware_percentiles(records: list[dict]) -> list[dict]:
    """Attach ascending average-rank percentile; no normalization or tuning."""
    if not records:
        return []
    ordered = sorted((dict(row) for row in records), key=lambda row: (float(row["rhythmic_energy_raw"]), row["audio_sha256"]))
    count, cursor = len(ordered), 0
    while cursor < count:
        end = cursor + 1
        value = float(ordered[cursor]["rhythmic_energy_raw"])
        while end < count and float(ordered[end]["rhythmic_energy_raw"]) == value:
            end += 1
        average_rank = ((cursor + 1) + end) / 2.0  # ranks are one-based
        percentile = None if count == 1 else 100.0 * (average_rank - 1.0) / (count - 1.0)
        for index in range(cursor, end):
            ordered[index]["rank"] = average_rank
            ordered[index]["percentile"] = percentile
        cursor = end
    return ordered


def rating_for_percentile(percentile: float | None, analyzable_count: int) -> tuple[int, int, str]:
    if analyzable_count < MINIMUM_LIBRARY_SIZE:
        return 3, RATING_VALUES[3], "NEUTRAL_INSUFFICIENT_LIBRARY"
    if percentile is None:
        raise ValueError("percentile required for an enabled library rating")
    stars = 1 if percentile < 20 else 2 if percentile < 40 else 3 if percentile < 60 else 4 if percentile < 80 else 5
    return stars, RATING_VALUES[stars], "LIBRARY_RELATIVE"


def apply_library_ratings(records: list[dict]) -> list[dict]:
    ranked = tie_aware_percentiles(records)
    count = len(ranked)
    for row in ranked:
        stars, rekordbox_value, status = rating_for_percentile(row["percentile"], count)
        row.update({"rating_stars": stars, "rekordbox_rating_value": rekordbox_value, "rating_status": status})
    return ranked
