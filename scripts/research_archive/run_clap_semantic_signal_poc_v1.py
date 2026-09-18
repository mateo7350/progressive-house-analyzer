"""Frozen-prompt LAION-CLAP semantic-signal POC V1.

Research only: no training, tuning, master audio, detector integration, or
post-hoc prompt changes. Uses the official Hugging Face CLAP implementation.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import platform
import sys
import time
from collections import Counter
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

import librosa
import numpy as np
import torch
import torch.nn.functional as F
from transformers import ClapModel, ClapProcessor, __version__ as transformers_version

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "clap_semantic_signal_poc_v1"
MODEL_ID = "laion/larger_clap_music"
WINDOW_SECONDS = 10.0
PHASE_A_PROMPTS = {
    "RISER": "a transition riser sound",
    "DOWNLIFTER": "a transition downlifter sound",
    "IMPACT": "a transition impact sound",
}
PHASE_B_PROMPTS = {
    "PAD": "a sustained synthesizer pad",
    "LEAD": "a lead synthesizer melody",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def phase_a_items() -> list[dict]:
    manifest = json.loads((ROOT / "output" / "openl3_functional_external_poc" / "manifest.json").read_text())
    source = ROOT / "output" / "openl3_functional_external_poc" / "source" / "Free-Riser-Producer-Kit"
    items = []
    for item in manifest:
        if item["role_class"] not in {"RISER", "DOWNLIFTER"}:
            continue
        idx = int(item["id"].rsplit("_", 1)[1])
        if idx >= 10:
            continue
        items.append({
            "id": item["id"], "truth": item["role_class"], "path": source / item["file"],
            "source": item["source_repository"], "license": item["license"],
        })
    impact = json.loads((ROOT / "output" / "transition_impact_poc" / "summary.json").read_text())
    impact_source = ROOT / "output" / "transition_impact_poc" / "source" / "kenney_impact-sounds"
    for item in impact["manifest"]:
        if item["role_class"] == "IMPACT":
            items.append({
                "id": item["id"], "truth": "IMPACT", "path": impact_source / item["file"],
                "source": "Kenney Impact Sounds", "license": "CC0 1.0",
            })
    assert Counter(x["truth"] for x in items) == {"RISER": 10, "DOWNLIFTER": 10, "IMPACT": 10}
    assert all(x["path"].is_file() for x in items)
    return sorted(items, key=lambda x: (x["truth"], x["id"]))


def phase_b_items() -> list[dict]:
    # Deterministic PAD selection: ascending existing CC0 filename, first 3.
    pads = sorted((ROOT / "output" / "pad_binary_poc" / "source" / "freesound_pads").glob("*.mp3"))[:3]
    assert len(pads) == 3
    items = [{
        "id": f"pad_{p.stem}", "truth": "PAD", "path": p,
        "source": "Freesound CC0 PAD source", "license": "CC0 (frozen PAD POC provenance)",
        "proxy": "explicit isolated PAD label",
    } for p in pads]
    mix_dir = ROOT / "output" / "pad_external_holdout_babyslakh" / "mixtures"
    for track in ("00002", "00018", "00019"):
        p = mix_dir / f"lead_track{track}.wav"
        assert p.is_file(), p
        items.append({
            "id": f"lead_track{track}", "truth": "LEAD", "path": p,
            "source": "BabySlakh local archive / frozen selection manifest", "license": "CC BY 4.0",
            "proxy": "Synth Lead MIDI-program proxy; mixture, not functional-role ground truth",
        })
    return items


def metrics(rows: list[dict], labels: list[str]) -> tuple[dict, list[list[int]]]:
    cm = [[sum(r["truth"] == true and r["prediction"] == pred for r in rows) for pred in labels] for true in labels]
    total = len(rows)
    accuracy = sum(cm[i][i] for i in range(len(labels))) / total
    recalls, f1s = [], []
    for i in range(len(labels)):
        tp = cm[i][i]
        fn = sum(cm[i]) - tp
        fp = sum(cm[j][i] for j in range(len(labels))) - tp
        recall = tp / (tp + fn) if tp + fn else 0.0
        precision = tp / (tp + fp) if tp + fp else 0.0
        recalls.append(recall)
        f1s.append(2 * precision * recall / (precision + recall) if precision + recall else 0.0)
    mrr = float(np.mean([1.0 / r["rank_of_truth"] for r in rows]))
    return {"accuracy": accuracy, "balanced_accuracy": float(np.mean(recalls)), "macro_f1": float(np.mean(f1s)),
            "recall": dict(zip(labels, recalls)), "mrr": mrr}, cm


def infer(items: list[dict], prompts: dict[str, str], model: ClapModel, processor: ClapProcessor, device: torch.device) -> tuple[list[dict], dict]:
    labels = list(prompts)
    text_inputs = processor(text=list(prompts.values()), return_tensors="pt", padding=True).to(device)
    with torch.inference_mode():
        text_raw = model.get_text_features(**text_inputs).pooler_output
        text = F.normalize(text_raw, dim=-1)
    results, audio_norms = [], []
    for item in items:
        audio, _ = librosa.load(item["path"], sr=48000, mono=True)
        inputs = processor(audio=audio, sampling_rate=48000, return_tensors="pt").to(device)
        with torch.inference_mode():
            audio_raw = model.get_audio_features(**inputs).pooler_output
            audio_embed = F.normalize(audio_raw, dim=-1)
            sims = (audio_embed @ text.T).squeeze(0).detach().float().cpu().numpy()
        order = np.argsort(-sims)
        truth_idx = labels.index(item["truth"])
        rank = int(np.where(order == truth_idx)[0][0]) + 1
        row = dict(item)
        row.update({
            "duration_source_s": float(len(audio) / 48000),
            "prediction": labels[int(order[0])], "rank_of_truth": rank,
            "margin_top1_top2": float(sims[order[0]] - sims[order[1]]),
            "audio_embedding_norm_raw": float(torch.linalg.vector_norm(audio_raw, dim=-1).item()),
            "audio_embedding_norm_l2": float(torch.linalg.vector_norm(audio_embed, dim=-1).item()),
        })
        row.update({f"similarity_{label.lower()}": float(sims[i]) for i, label in enumerate(labels)})
        results.append(row)
        audio_norms.append(row["audio_embedding_norm_raw"])
    diagnostics = {
        "text_embedding_norm_raw": {label: float(torch.linalg.vector_norm(text_raw[i]).item()) for i, label in enumerate(labels)},
        "text_embedding_norm_l2": {label: float(torch.linalg.vector_norm(text[i]).item()) for i, label in enumerate(labels)},
        "audio_raw_norm_min": float(min(audio_norms)), "audio_raw_norm_max": float(max(audio_norms)),
        "all_finite": bool(all(np.isfinite(v) for row in results for k, v in row.items() if k.startswith("similarity_"))),
        "prediction_counts": dict(Counter(r["prediction"] for r in results)),
        "similarity_min": float(min(v for row in results for k, v in row.items() if k.startswith("similarity_"))),
        "similarity_max": float(max(v for row in results for k, v in row.items() if k.startswith("similarity_"))),
    }
    return results, diagnostics


def write_csv(path: Path, rows: list[dict]) -> None:
    fields = ["id", "truth", "prediction", "rank_of_truth", "margin_top1_top2", "duration_source_s", "path", "source", "license", "proxy", "audio_embedding_norm_raw", "audio_embedding_norm_l2"]
    similarity = sorted({k for row in rows for k in row if k.startswith("similarity_")})
    fields = [f for f in fields if any(f in row for row in rows)] + similarity
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    if device.type == "cuda":
        torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    model = ClapModel.from_pretrained(MODEL_ID, use_safetensors=True).to(device).eval()
    processor = ClapProcessor.from_pretrained(MODEL_ID)
    a_rows, a_diag = infer(phase_a_items(), PHASE_A_PROMPTS, model, processor, device)
    b_rows, b_diag = infer(phase_b_items(), PHASE_B_PROMPTS, model, processor, device)
    a_metrics, a_cm = metrics(a_rows, list(PHASE_A_PROMPTS))
    b_metrics, _ = metrics(b_rows, list(PHASE_B_PROMPTS))
    peak = int(torch.cuda.max_memory_allocated(device)) if device.type == "cuda" else 0
    elapsed = time.perf_counter() - started
    write_csv(OUT / "phase_a_predictions.csv", a_rows)
    write_csv(OUT / "phase_b_predictions.csv", b_rows)
    with (OUT / "phase_a_confusion.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        labels = list(PHASE_A_PROMPTS)
        writer.writerow(["truth\\prediction", *labels])
        writer.writerows([[label, *row] for label, row in zip(labels, a_cm)])
    checkpoint_files = []
    cache_root = Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface"))
    for p in cache_root.rglob("model.safetensors"):
        if "models--laion--larger_clap_music" in str(p):
            checkpoint_files.append({"path": str(p), "bytes": p.stat().st_size, "sha256": sha256(p)})
    a_result = "PASS" if a_metrics["balanced_accuracy"] >= .65 and a_metrics["macro_f1"] >= .60 else ("MIXED" if a_metrics["balanced_accuracy"] >= .45 else "FAIL")
    b_correct = sum(r["truth"] == r["prediction"] for r in b_rows)
    b_result = "STRONG_PROXY_SIGNAL" if b_correct >= 5 else ("WEAK_MIXED_SIGNAL" if b_correct == 4 else "NO_USEFUL_PROXY_SIGNAL")
    bias_a = max(a_diag["prediction_counts"].values()) >= 25
    decision = "A) STRONG_SEMANTIC_SIGNAL" if a_result == "PASS" and b_correct >= 4 else ("B) PARTIAL_SEMANTIC_SIGNAL" if a_result in {"PASS", "MIXED"} or b_correct >= 4 else "C) POOR_SEMANTIC_SIGNAL")
    provenance = {
        "checkpoint": MODEL_ID, "checkpoint_files": checkpoint_files, "device": str(device), "python": sys.version,
        "torch": torch.__version__, "torch_cuda": torch.version.cuda, "transformers": transformers_version,
        "window_seconds": WINDOW_SECONDS, "official_processor": "ClapProcessor from checkpoint", "phase_a_prompts": PHASE_A_PROMPTS,
        "phase_b_prompts": PHASE_B_PROMPTS, "peak_vram_bytes": peak, "elapsed_seconds": elapsed,
        "phase_a_diagnostics": a_diag, "phase_b_diagnostics": b_diag,
    }
    (OUT / "provenance.json").write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    report = ["# LAION-CLAP zero-shot semantic signal POC V1", "", "Frozen prompts, labels and 10-second official processor support were used exactly once.", "",
              "## Runtime", f"- device: `{device}`", f"- Python: `{sys.version.split()[0]}`; Torch: `{torch.__version__}`; CUDA: `{torch.version.cuda}`; Transformers: `{transformers_version}`", f"- peak allocated VRAM: {peak / 1024**2:.1f} MiB", f"- total inference time: {elapsed:.2f} s", f"- checkpoint: `{MODEL_ID}`; SHA256 in `provenance.json`", "",
              "## Phase A - transition FX", f"- clips: {len(a_rows)}; accuracy {a_metrics['accuracy']:.3f}; balanced accuracy {a_metrics['balanced_accuracy']:.3f}; macro-F1 {a_metrics['macro_f1']:.3f}; MRR {a_metrics['mrr']:.3f}", f"- recalls: {a_metrics['recall']}", f"- prediction counts: {a_diag['prediction_counts']}; saturation/bias (>=25 of 30 one class): {bias_a}", f"- result: **{a_result}** (frozen: PASS BA>=.65 and macro-F1>=.60; MIXED BA .45-.65)", "",
              "## Phase B - PAD/LEAD proxy", f"- PAD {sum(r['truth']=='PAD' for r in b_rows)}, LEAD {sum(r['truth']=='LEAD' for r in b_rows)}; accuracy {b_metrics['accuracy']:.3f}; correct {b_correct}/6", f"- PAD correct {sum(r['truth']=='PAD' and r['prediction']=='PAD' for r in b_rows)}/3; LEAD correct {sum(r['truth']=='LEAD' and r['prediction']=='LEAD' for r in b_rows)}/3", f"- result: **{b_result}**", "", "## Controls", f"- finite similarities: {a_diag['all_finite'] and b_diag['all_finite']}", f"- Phase A similarity range: [{a_diag['similarity_min']:.4f}, {a_diag['similarity_max']:.4f}]", f"- Phase B similarity range: [{b_diag['similarity_min']:.4f}, {b_diag['similarity_max']:.4f}]", f"- decision: **{decision}**", "", "## Limit", "This measures frozen-prompt alignment on isolated externally labelled transition clips and explicit PAD/Lead timbre-program proxies. It does not establish functional-role detection, temporal frame resolution, or validity on masters."]
    (OUT / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps({"phase_a": a_metrics, "phase_a_result": a_result, "phase_b": b_metrics, "phase_b_result": b_result, "decision": decision, "vram_mib": peak / 1024**2, "seconds": elapsed}, indent=2))


if __name__ == "__main__":
    main()
