"""Inference-only PAD transfer audit over pre-existing OpenL3 master embeddings."""

from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np


ROOT = Path(__file__).resolve().parents[2]
CLASSIFIER = ROOT / "output" / "pad_binary_poc" / "pad_binary_openl3_classifier.joblib"
PROVENANCE = ROOT / "output" / "pad_binary_poc" / "classifier_provenance.json"
OPENL3 = ROOT / "output" / "openl3_poc"
LAYER_MAP = ROOT / "output" / "unified_layer_map"
OUT = ROOT / "output" / "pad_master_transfer_poc"

# Selection evidence is developmental and is never treated as independent ground truth.
INTERVALS = (
    {"id": "deadly_harmonic_candidate", "track_id": "deadly_valentine", "track": "Layton Giordani & Bart Skils - Deadly Valentine.mp3", "start": 74.462, "end": 84.462, "selection": "harmonic-background candidate: quadrature 74.462–89.346 has high harmonic energy/ratio and low melody evidence."},
    {"id": "deadly_fx_absence_candidate", "track_id": "deadly_valentine", "track": "Layton Giordani & Bart Skils - Deadly Valentine.mp3", "start": 90.000, "end": 100.000, "selection": "clear non-background candidate: inside the prior human-audited impact FX interval 88.000–111.951."},
    {"id": "neuro_harmonic_candidate", "track_id": "neurotransmitter", "track": "Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3", "start": 125.376, "end": 135.376, "selection": "harmonic-background candidate: quadrature has stable harmonic evidence, low melody and near-zero vocal evidence."},
    {"id": "neuro_fx_absence_candidate", "track_id": "neurotransmitter", "track": "Ruben Karapetyan - Neurotransmitter (Extended Mix).mp3", "start": 145.000, "end": 155.000, "selection": "clear non-background candidate: inside the prior human-audited RISER/UPLIFTER interval 145.000–176.951."},
    {"id": "lane8_harmonic_candidate", "track_id": "lane8", "track": "lane_8__jyll___stay_still__a_little_while.mp3", "start": 153.669, "end": 163.669, "selection": "harmonic-background candidate: high harmonic ratio/sustain, low melody/vocal and sharply reduced rhythmic evidence in quadrature 153.668–169.028."},
)


def map_evidence(track_id: str, start: float) -> dict[str, float]:
    data = json.loads((LAYER_MAP / f"{track_id}.json").read_text(encoding="utf-8"))
    q = data["quadratures"]
    index = next(i for i, (left, right) in enumerate(zip(q["starts"], q["ends"])) if left <= start < right)
    signals = q["signals"]
    return {key: float(signals[key][index]) for key in ("harmonic_energy_dbfs", "harmonic_to_mixture_ratio", "chroma_persistence_500ms", "harmonic_sustain_100ms", "melody_probability", "vocal_probability")}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    model = joblib.load(CLASSIFIER)
    provenance = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    rows = []
    for item in INTERVALS:
        saved = np.load(OPENL3 / f"{item['track_id']}.npz")
        times, embeddings = saved["timestamps_seconds"], saved["embeddings"]
        mask = (times >= item["start"]) & (times < item["end"])
        if not np.any(mask):
            raise RuntimeError(f"No stored OpenL3 embeddings fall in {item['id']}")
        vector = embeddings[mask].mean(axis=0, keepdims=True)
        probability = float(model.predict_proba(vector)[0, 0])
        evidence = map_evidence(item["track_id"], item["start"])
        rows.append({
            **item,
            "openl3_frames_averaged": int(np.sum(mask)),
            "pad_probability": probability,
            "prediction": "PAD" if model.predict(vector)[0] == 0 else "NO_PAD",
            "existing_hpss_chroma_sustain_evidence": evidence,
            "selection_is_not_ground_truth": True,
        })
    report = {
        "task": "Inference-only PAD transfer audit. No accuracy/AUC: selection evidence is not independent human ground truth.",
        "classifier": {"artifact": str(CLASSIFIER.relative_to(ROOT)).replace("\\", "/"), "provenance": str(PROVENANCE.relative_to(ROOT)).replace("\\", "/"), "unchanged_after_materialization": True},
        "openl3_master_embeddings": "Existing output/openl3_poc/*.npz; no OpenL3 inference was rerun.",
        "intervals": rows,
        "descriptive_comparison": "PAD probabilities are descriptive only. Existing HPSS/chroma/sustain evidence selected candidates; it does not constitute ground truth and is not fused into the classifier.",
        "human_listening_audit": [{key: row[key] for key in ("track", "start", "end", "prediction", "pad_probability", "selection")} for row in rows],
        "limitation": "Five development-selected intervals, PAD source/domain mismatch, no independent master labels, and interval means rather than calibrated detection. This cannot validate PAD in masters.",
    }
    (OUT / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
