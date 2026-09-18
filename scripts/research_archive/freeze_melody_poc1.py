"""Create and verify the Melody POC 1 artifact manifest."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/melody_poc1"


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


files = sorted(p for p in OUT.rglob("*") if p.is_file() and p.name != "freeze_manifest.json")
manifest = {
    "status": "MELODY_POC1_DEVELOPMENT_OUTPUTS_FROZEN",
    "timestamp": datetime.now(timezone.utc).isoformat(),
    "script_sha256": sha(Path(__file__)),
    "files": [
        {"path": str(p.relative_to(ROOT)).replace("\\", "/"), "size": p.stat().st_size, "sha256": sha(p)}
        for p in files
    ],
}
(OUT / "freeze_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
bad = [entry["path"] for entry in manifest["files"] if sha(ROOT / entry["path"]) != entry["sha256"]]
print(json.dumps({"files": len(files), "mismatches": len(bad), "manifest_sha256": sha(OUT / "freeze_manifest.json")}))
