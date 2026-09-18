"""Freeze the Vocal Exp1 dataset identity, lattices and blind annotation tool."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output/layer_vocal_exp1"


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""): h.update(block)
    return h.hexdigest()


def main():
    protected = json.loads((OUT / "ui_redesign_input_hashes.json").read_text(encoding="utf-8-sig"))
    mismatches = [item["Path"] for item in protected if sha(ROOT / item["Path"]) != item["SHA256"]]
    if mismatches:
        raise RuntimeError(f"Detector/proposal inputs changed during UI-only redesign: {mismatches}")
    paths = [
        OUT / "design.md", OUT / "manifest.json", OUT / "annotation_tool.html", OUT / "review_tool.js",
        OUT / "provisional_rule.json", OUT / "separation_runtime.json", OUT / "evidence_summary.json",
        OUT / "ui_redesign_input_hashes.json",
        ROOT / "scripts/vocal_exp1_beatthis_activations.py",
        ROOT / "scripts/prepare_vocal_exp1_dataset.py",
        ROOT / "scripts/serve_vocal_exp1_annotation.py",
        ROOT / "scripts/run_vocal_exp1_separation.py",
        ROOT / "scripts/build_vocal_exp1_evidence.py",
        ROOT / "scripts/generate_vocal_review_waveforms.py",
        OUT / "waveform_manifest.json",
        *sorted((OUT / "waveforms").glob("*.json")),
        *sorted((OUT / "evidence").glob("*.csv")),
        *sorted((OUT / "proposals").glob("*.json")),
        *sorted((OUT / "stems").glob("*.wav")),
        *sorted((OUT / "lattices").glob("*.json")),
    ]
    payload = {
        "status": "VOCAL EXP1 AUTOMATIC PROPOSAL AND HUMAN REVIEW PACKAGE FROZEN",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "track_count": 9,
        "eligible_track_count": 9,
        "annotations_mutable_and_not_in_freeze": True,
        "annotation_version": "v4_automatic_proposal_human_review",
        "quadrature_length_beats": 32,
        "per_track_phase_confirmation_required": True,
        "detector_inference_run": True,
        "inference_scope": "development annotation assistant only",
        "review_ui_version": "v5_dj_timeline",
        "protected_detector_and_proposal_hashes_verified": True,
        "files": [{"path": str(p.relative_to(ROOT)).replace("\\", "/"), "sha256": sha(p), "size": p.stat().st_size} for p in paths],
    }
    destination = OUT / "preannotation_freeze_manifest.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"files": len(paths), "manifest_sha256": sha(destination)}, indent=2))


if __name__ == "__main__": main()
