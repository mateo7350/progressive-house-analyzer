"""Contract checks for the read-only perceptual artifact materialization."""
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "output" / "perceptual_layer_model_v1" / "track_analysis.json"


class PerceptualLayerModelV1SchemaTest(unittest.TestCase):
    def test_contract_and_legacy_projection(self):
        data = json.loads(ARTIFACT.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], "perceptual_layer_model_v1")
        self.assertEqual(set(data["signals"]), {"singing_voice_on", "predominant_melody_on", "tonal_texture_evidence", "rhythmic_activity", "low_end_activity"})
        self.assertEqual(data["signals"]["singing_voice_on"]["representation"], "binary")
        self.assertEqual(data["signals"]["predominant_melody_on"]["representation"], "binary")
        for name in ("tonal_texture_evidence", "rhythmic_activity", "low_end_activity"):
            self.assertEqual(data["signals"][name]["availability"], "unavailable_pending_definition")
            self.assertIsNone(data["signals"][name]["values"])
        legacy = data["derived"]["legacy_poc_vm_state"]
        self.assertEqual(legacy["status"], "legacy_poc_projection_not_final_schema")
        self.assertTrue(all(a["end_seconds"] == b["start_seconds"] for a, b in zip(legacy["cells"], legacy["cells"][1:])))


if __name__ == "__main__":
    unittest.main()
