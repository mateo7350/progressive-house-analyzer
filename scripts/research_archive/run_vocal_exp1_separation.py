"""Run the frozen BS-RoFormer checkpoint once for each Vocal Exp1 track."""
import hashlib
import json
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/layer_vocal_exp1"
STEMS = OUT / "stems"
MODEL_DIR = ROOT / "output/layer_vocal_probe/models"
MODEL = "model_bs_roformer_ep_317_sdr_12.9755.ckpt"
EXPECTED_SHA = "5b84f37e8d444c8cb30c79d77f613a41c05868ff9c9ac6c7049c00aefae115aa"
CLI = ROOT / ".venv-vocal-separation/Scripts/audio-separator.exe"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    checkpoint = MODEL_DIR / MODEL
    if sha256(checkpoint) != EXPECTED_SHA:
        raise RuntimeError("Frozen checkpoint SHA256 mismatch")
    STEMS.mkdir(parents=True, exist_ok=True)
    results = []
    total_start = time.perf_counter()
    for track in manifest["tracks"]:
        if not track["vocal_eligible"]:
            continue
        source = ROOT / track["path"]
        before = set(STEMS.glob("*.wav"))
        started = time.perf_counter()
        command = [
            str(CLI), str(source), "-m", MODEL,
            "--model_file_dir", str(MODEL_DIR),
            "--output_dir", str(STEMS), "--output_format", "WAV",
        ]
        completed = subprocess.run(command, cwd=ROOT, check=False)
        elapsed = time.perf_counter() - started
        if completed.returncode:
            raise RuntimeError(f"Separation failed for {track['track']}: {completed.returncode}")
        created = sorted(set(STEMS.glob("*.wav")) - before)
        results.append({
            "track": track["track"], "audio_sha256": track["audio_sha256"],
            "runtime_seconds": elapsed,
            "stems": [{"path": str(p.relative_to(ROOT)).replace("\\", "/"), "sha256": sha256(p), "bytes": p.stat().st_size} for p in created],
        })
        (OUT / "separation_runtime.json").write_text(json.dumps({
            "status": "IN_PROGRESS", "model": "BS-RoFormer-Viperx-1297",
            "checkpoint": MODEL, "checkpoint_sha256": EXPECTED_SHA,
            "device_expected": "NVIDIA GeForce RTX 4070 Laptop GPU / CUDA",
            "tracks": results,
        }, indent=2) + "\n", encoding="utf-8")
    payload = {
        "status": "COMPLETE", "completed_utc": datetime.now(timezone.utc).isoformat(),
        "model": "BS-RoFormer-Viperx-1297", "checkpoint": MODEL,
        "checkpoint_sha256": EXPECTED_SHA,
        "total_runtime_seconds": time.perf_counter() - total_start,
        "tracks": results,
    }
    (OUT / "separation_runtime.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
