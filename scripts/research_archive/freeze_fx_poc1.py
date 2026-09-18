"""Freeze FX POC1 development artifacts and verify hashes immediately."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/fx_poc1"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


files = sorted(path for path in OUT.rglob("*") if path.is_file() and path.name != "freeze_manifest.json")
manifest = {
    "status": "FX_POC1_DEVELOPMENT_PHYSICAL_EVIDENCE_FROZEN_PENDING_HUMAN_AUDIT",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "dataset": "DEVELOPMENT_CONTAMINATED_NOT_FRESH_HOLDOUT",
    "inference_models": [],
    "run_script_sha256": sha256(ROOT / "scripts/run_fx_poc1.py"),
    "serve_script_sha256": sha256(ROOT / "scripts/serve_fx_poc1.py"),
    "freeze_script_sha256": sha256(Path(__file__)),
    "files": [
        {
            "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "size": path.stat().st_size,
            "sha256": sha256(path),
        }
        for path in files
    ],
}
(OUT / "freeze_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
mismatches = [row["path"] for row in manifest["files"] if sha256(ROOT / row["path"]) != row["sha256"]]
print(
    json.dumps(
        {
            "files": len(files),
            "mismatches": len(mismatches),
            "manifest_sha256": sha256(OUT / "freeze_manifest.json"),
        }
    )
)
