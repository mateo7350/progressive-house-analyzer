"""Build static diagnostic artifacts from the frozen madmom chord probe."""

from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "melody_chord_probe"
BASELINE = ROOT / "output" / "melody_pair_gt" / "local_harmony_diagnostic" / "summary.json"
CLASSES = {
    "P01": "CHORD_EVIDENCE_ADDS_VALUE",
    "P02": "CHORD_EVIDENCE_REDUNDANT",
    "P03": "CHORD_EVIDENCE_UNRELIABLE",
    "P04": "CHORD_EVIDENCE_ADDS_VALUE",
    "P05": "CHORD_EVIDENCE_REDUNDANT",
    "P06": "CHORD_EVIDENCE_UNRELIABLE",
    "P07": "CHORD_EVIDENCE_UNRELIABLE",
    "P08": "CHORD_EVIDENCE_UNRELIABLE",
    "P09": "CHORD_EVIDENCE_REDUNDANT",
    "P10": "CHORD_EVIDENCE_ADDS_VALUE",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    report = json.loads((OUT / "report.json").read_text(encoding="utf-8"))
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    base_by_id = {item["pair_id"]: item for item in baseline["pairs"]}
    rows = []
    cards = []
    for pair in report["pairs"]:
        pair_id = pair["pair_id"]
        zero = next(item for item in pair["transpose_observations"] if item["additional_label_shift"] == 0)
        base = base_by_id[pair_id]
        row = {
            "pair_id": pair_id,
            "classification": CLASSES[pair_id],
            "baseline_mean_chroma_cosine": base["mean_same_beat_chroma_cosine"],
            "baseline_tonnetz_distance": base["mean_same_beat_tonnetz_distance"],
            "mean_common_tones": zero["mean_common_tones"],
            "exact_triad_fraction": zero["exact_triad_fraction"],
            "same_quality_fraction": zero["same_quality_fraction"],
            "pipeline_agreement_a": pair["pipeline_agreement_a"],
            "pipeline_agreement_b": pair["pipeline_agreement_b"],
        }
        rows.append(row)
        beats = "".join(f"<th>{i}</th>" for i in range(1, 33))
        def cells(values: list[str]) -> str:
            return "".join(f"<td>{html.escape(value)}</td>" for value in values)
        common = []
        for a, b in zip(pair["cnn_crf_a"], pair["cnn_crf_b"]):
            # Display-only triad overlap, already calculated in report.json.
            from run_madmom_chord_probe import chord_tones
            common.append(str(len(chord_tones(a) & chord_tones(b))) if a != "N" and b != "N" else "-")
        fmt = lambda value: "n/a" if value is None else f"{value:.3f}"
        cards.append(f"""
<section><h2>{pair_id} — {CLASSES[pair_id]}</h2>
<p>Baseline chroma mean {row['baseline_mean_chroma_cosine']:.3f}; Tonnetz {row['baseline_tonnetz_distance']:.3f};
common tones {fmt(row['mean_common_tones'])}; exact triad {fmt(row['exact_triad_fraction'])}.</p>
<div class=scroll><table><tr><th>beat</th>{beats}</tr>
<tr><th>A CNN/CRF</th>{cells(pair['cnn_crf_a'])}</tr>
<tr><th>B CNN/CRF</th>{cells(pair['cnn_crf_b'])}</tr>
<tr><th>common</th>{cells(common)}</tr>
<tr><th>A Deep/CRF</th>{cells(pair['deep_chroma_crf_a'])}</tr>
<tr><th>B Deep/CRF</th>{cells(pair['deep_chroma_crf_b'])}</tr></table></div></section>""")
    summary = {
        "status": "DIAGNOSTIC_ONLY_NOT_PRODUCT",
        "poc_result": "C — LITTLE/NO VALUE",
        "reason": "P10 is explained, but P02/P05 remain false accepts and P08 contradicts the strong chroma negative; chord labels are not reliable enough to promote.",
        "counts": {name: list(CLASSES.values()).count(name) for name in sorted(set(CLASSES.values()))},
        "pairs": rows,
        "positive_controls": "Three self-pairs are deterministic identity controls only; they do not validate chord-label correctness.",
        "recommended_next_candidate": "Reuse-first transparent Essentia HPCP/ChordsDetectionBeats audit, license-gated; do not install yet.",
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    page = """<!doctype html><meta charset=utf-8><title>Madmom chord probe</title>
<style>body{font:14px system-ui;background:#111;color:#eee;margin:24px}section{margin:24px 0;padding:16px;background:#1b1b1b}.scroll{overflow:auto}table{border-collapse:collapse;font-size:11px}th,td{border:1px solid #444;padding:4px;white-space:nowrap}th{background:#292929}</style>
<h1>Chord-level probe — diagnostic only</h1><p>32 frozen beats. Raw model arrays and exact segments remain in <code>raw/</code>. No compatibility score or threshold.</p>""" + "".join(cards)
    (OUT / "diagnostic.html").write_text(page, encoding="utf-8")
    files = sorted(path for path in OUT.rglob("*") if path.is_file() and path.name != "manifest.json")
    manifest = {"files": [{"path": path.relative_to(ROOT).as_posix(), "sha256": sha256(path), "size": path.stat().st_size} for path in files]}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({"pairs": len(rows), "diagnostic": str(OUT / 'diagnostic.html'), "manifest_files": len(files)}, indent=2))


if __name__ == "__main__":
    main()
