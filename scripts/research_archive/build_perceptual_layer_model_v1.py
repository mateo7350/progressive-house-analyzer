"""Build the versioned perceptual-evidence artifact from the frozen V/M POC.

This script intentionally performs no audio/model inference.  Continuous lanes that
are not materialized for the fresh track, or lack a frozen aggregate, are represented
as unavailable rather than being synthesized from unrelated development-track data.
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "output" / "v1_integrated_vm_poc" / "track_analysis.json"
OUT = ROOT / "output" / "perceptual_layer_model_v1"
ARTIFACT = OUT / "track_analysis.json"


def canonical_json(obj: object) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def on_intervals(cells: list[dict], state_key: str) -> list[dict]:
    """Compact binary representation: only ON spans; grid coverage implies OFF."""
    intervals: list[dict] = []
    start = None
    end = None
    for cell in cells:
        if cell[state_key] == "ON":
            if start is None:
                start = cell["start_seconds"]
            end = cell["end_seconds"]
        elif start is not None:
            intervals.append({"start_seconds": start, "end_seconds": end, "value": True})
            start = end = None
    if start is not None:
        intervals.append({"start_seconds": start, "end_seconds": end, "value": True})
    return intervals


def unavailable_signal(name: str, source: dict, limitation: str, pending: str) -> dict:
    return {
        "semantic_name": name,
        "representation": "continuous",
        "availability": "unavailable_pending_definition",
        "temporal_resolution": None,
        "values": None,
        "value_range": "unavailable_no_values_materialized",
        "source_component": source,
        "status": "provisional",
        "semantic_limitation": limitation,
        "pending_definition": pending,
    }


def build(source: dict) -> dict:
    cells = source["cells"]
    vocal_intervals = on_intervals(cells, "vocal_state")
    melody_intervals = on_intervals(cells, "melody_state")
    legacy = {
        "status": "legacy_poc_projection_not_final_schema",
        "semantic_limitation": "NONE/V/M/V+M is V/M co-occurrence only; it is not layer count, perceptual density, compatibility, or energy.",
        "cells": cells,
        "intervals": source["combination_intervals"],
        "candidate_cues": source["candidate_cues"],
    }
    return {
        "schema_version": "perceptual_layer_model_v1",
        "metadata": {
            "track": source["track"],
            "artifact_role": "single_source_of_truth_for_perceptual_evidence_and_legacy_vm_projection",
            "source_poc_schema_version": source["schema_version"],
            "scope": "technical schema implementation; no semantic human PASS",
        },
        "timing": {
            "axis": source["timing"]["pipeline"],
            "beat_count": source["timing"]["beat_count"],
            "beat_times_seconds": source["timing"]["beat_times"],
            "coverage_start_seconds": cells[0]["start_seconds"],
            "coverage_end_seconds": cells[-1]["end_seconds"],
            "coverage_note": "Analysis lattice coverage; it does not include the partial audio before the first or after the final beat-cell boundary.",
        },
        "signals": {
            "singing_voice_on": {
                "semantic_name": "singing_voice_on",
                "representation": "binary",
                "availability": "available",
                "temporal_resolution": "Frozen LF Clock V1 + Anchor V2 beat cells; ON intervals are exact unions of those cells.",
                "values": {"on_intervals": vocal_intervals, "off_implied_by_grid": True},
                "value_range": "binary {false,true}; serialized ON intervals carry true and grid-implied spans are false",
                "source_component": {
                    "model": "keums/SingingVoiceDetection",
                    "threshold": source["vocal"]["threshold"],
                    "postprocess": source["vocal"]["postprocess"],
                    "frozen": True,
                },
                "status": "validated_development_candidate",
                "semantic_limitation": "Singing voice presence does not measure perceptual foreground/protagonism and does not distinguish lead from background vocal.",
            },
            "predominant_melody_on": {
                "semantic_name": "predominant_melody_on",
                "representation": "binary",
                "availability": "available",
                "temporal_resolution": "Frozen LF Clock V1 + Anchor V2 beat cells; official frame decision is overlap-aggregated then existing one-bar persistence is applied.",
                "values": {"on_intervals": melody_intervals, "off_implied_by_grid": True},
                "value_range": "binary {false,true}; serialized ON intervals carry true and grid-implied spans are false",
                "source_component": {
                    "model": "Melodic SegNet MSnet_melody",
                    "decision": "official argmax(class_probability) != class_0",
                    "persistence": source["melody"]["persistence"],
                    "frozen": True,
                },
                "status": "provisional",
                "semantic_limitation": "Predominant melody estimate is not generic melody presence, a Lead detector, source identity, or a full prominence model.",
            },
            "tonal_texture_evidence": unavailable_signal(
                "tonal_texture_evidence",
                {"existing_evidence": ["HPSS harmonic energy/mixture ratio", "harmonic sustain", "chroma persistence"], "implementation": "scripts/run_pad_poc1.py; output/unified_layer_map/raw/*/harmonic.npz"},
                "These features measure tonal/non-percussive energy and stability, not background function, PAD, chords, or a discrete layer.",
                "No HPSS/chroma/sustain output exists for this fresh track, and the repo has no frozen scalar aggregate for the existing four-component vector.",
            ),
            "rhythmic_activity": unavailable_signal(
                "rhythmic_activity",
                {"existing_evidence": ["MDX23C DrumSep subtype RMS", "onset_strength", "lowband_energy"], "implementation": "scripts/build_rhythmic_layers_bakeoff1.py; output/rhythmic_layers_bakeoff1/"},
                "DrumSep source-energy/attack evidence does not prove discrete drum events or individual subtype presence.",
                "No DrumSep evidence exists for this fresh track and no frozen cross-subtype continuous aggregate has been defined in the repo.",
            ),
            "low_end_activity": unavailable_signal(
                "low_end_activity",
                {"existing_evidence": ["htdemucs_ft bass RMS/low-band evidence", "DrumSep kick evidence"], "implementation": "scripts/run_kick_bass_presence_diagnostic_v1.py; output/kick_bass_presence_diagnostic_v1/"},
                "Separated low-frequency energy does not establish binary kick/bass presence because of shared low-end and bleed.",
                "No kick/bass evidence exists for this fresh track and the fixed presence composite was closed as no improvement; no substitute aggregate is frozen.",
            ),
        },
        "provenance": {
            "source_artifact": {
                "path": str(SOURCE.relative_to(ROOT)),
                "sha256": sha256_bytes(canonical_json(source).encode("utf-8")),
            },
            "input_audio": source["provenance"]["input_audio"],
            "input_xml": source["provenance"]["input_xml"],
            "raw_outputs": {
                "timing": source["provenance"]["raw_timing"],
                "vocal": source["provenance"]["raw_vocal"],
                "melody": source["provenance"]["raw_melody"],
            },
            "energy": {"availability": "excluded_experimental_unresolved", "reason": "No frozen V1 energy lane contract."},
            "structure": {"availability": "excluded_pending_validation", "reason": "All-In-One is not integrated; native labels are not validated EDM structure semantics."},
        },
        "derived": {"legacy_poc_vm_state": legacy},
    }


def validate(artifact: dict, source: dict) -> dict:
    cells = artifact["derived"]["legacy_poc_vm_state"]["cells"]
    starts = [c["start_seconds"] for c in cells]
    ends = [c["end_seconds"] for c in cells]
    continuous = [artifact["signals"][k] for k in ("tonal_texture_evidence", "rhythmic_activity", "low_end_activity")]
    return {
        "json_valid": True,
        "schema_version_correct": artifact["schema_version"] == "perceptual_layer_model_v1",
        "timestamps_monotonic": all(a < b for a, b in zip(starts, starts[1:])) and all(a < b for a, b in zip(ends, ends[1:])),
        "temporal_coverage_contiguous": all(abs(cells[i]["end_seconds"] - cells[i + 1]["start_seconds"]) < 1e-9 for i in range(len(cells) - 1)),
        "binary_values_valid": all(x["value"] is True and math.isfinite(x["start_seconds"]) and math.isfinite(x["end_seconds"]) for signal in (artifact["signals"]["singing_voice_on"], artifact["signals"]["predominant_melody_on"]) for x in signal["values"]["on_intervals"]),
        "continuous_values_finite": "not_applicable_no_continuous_values_materialized",
        "continuous_unavailable_honestly": all(x["availability"] == "unavailable_pending_definition" and x["values"] is None for x in continuous),
        "provenance_present": all("source_component" in signal and "semantic_limitation" in signal for signal in artifact["signals"].values()),
        "legacy_cells_identical": artifact["derived"]["legacy_poc_vm_state"]["cells"] == source["cells"],
        "legacy_intervals_identical": artifact["derived"]["legacy_poc_vm_state"]["intervals"] == source["combination_intervals"],
        "rekordbox_cues_identical": artifact["derived"]["legacy_poc_vm_state"]["candidate_cues"] == source["candidate_cues"],
    }


def main() -> None:
    source = json.loads(SOURCE.read_text(encoding="utf-8"))
    artifact = build(source)
    OUT.mkdir(parents=True, exist_ok=True)
    serialized = canonical_json(artifact)
    # Bytes avoid platform newline translation, making the serialized artifact
    # hash deterministic across reruns on Windows.
    ARTIFACT.write_bytes(serialized.encode("utf-8"))
    qa = validate(artifact, source)
    first_hash = sha256_bytes(serialized.encode("utf-8"))
    second_hash = sha256_bytes(canonical_json(build(source)).encode("utf-8"))
    qa["deterministic_serialization"] = first_hash == second_hash
    qa["artifact_sha256"] = sha256_bytes(ARTIFACT.read_bytes())
    qa["artifact_canonical_sha256"] = first_hash
    (OUT / "qa_report.md").write_text("# Perceptual Layer Model V1 — QA\n\n```json\n" + json.dumps(qa, indent=2) + "\n```\n", encoding="utf-8")
    print(json.dumps({"artifact": str(ARTIFACT), "qa": qa}, indent=2))


if __name__ == "__main__":
    main()
