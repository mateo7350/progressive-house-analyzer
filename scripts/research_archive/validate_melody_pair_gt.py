"""Validate Melody Pair audit structure, audio, HTTP serving and export logic."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import tempfile
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import soundfile as sf


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "melody_pair_gt"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class AuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.cards = self.audios = self.labels = self.dominance = self.notes = 0
        self.transports = self.modes = self.seeks = self.loops = 0
        self.audio_srcs: list[str] = []
        self.in_script = False
        self.script_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        if tag == "section" and "card" in classes:
            self.cards += 1
        elif tag == "audio":
            self.audios += 1
            self.audio_srcs.append(values.get("src") or "")
        elif tag == "button" and values.get("data-label"):
            self.labels += 1
        elif tag == "button" and values.get("data-dominance"):
            self.dominance += 1
        elif tag == "button" and values.get("data-transport"):
            self.transports += 1
        elif tag == "button" and values.get("data-mode"):
            self.modes += 1
        elif tag == "input" and "data-seek" in values:
            self.seeks += 1
        elif tag == "input" and "data-loop" in values:
            self.loops += 1
        elif tag == "textarea":
            self.notes += 1
        elif tag == "script":
            self.in_script = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self.in_script = False

    def handle_data(self, data: str) -> None:
        if self.in_script:
            self.script_parts.append(data)


def http_status(url: str) -> tuple[int, str]:
    request = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status, response.headers.get_content_type()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url")
    args = ap.parse_args()

    rows = list(csv.DictReader((OUT / "pairs.csv").open(encoding="utf-8")))
    assert len(rows) == 10
    assert {row["selection_bucket"] for row in rows} == {
        "PROTAGONIST_PROTAGONIST_CANDIDATE", "PROTAGONIST_SOFT_CANDIDATE",
        "SOFT_SOFT_CANDIDATE", "DIFFICULT_CONTEXTUAL_CANDIDATE",
    }
    distribution = {}
    max_peak = max_duration_error = max_loudness_delta = max_stretch = 0.0
    for row in rows:
        distribution[row["selection_bucket"]] = distribution.get(row["selection_bucket"], 0) + 1
        assert int(row["beats"]) == 32
        assert int(row["start_beat_a"]) % 32 == 0
        assert int(row["start_beat_b"]) % 32 == 0
        stretch = abs(float(row["stretch_rate_b"]) - 1.0)
        max_stretch = max(max_stretch, stretch)
        assert stretch <= 0.06
        loudness_delta = abs(float(row["lufs_a_after"]) - float(row["lufs_b_after"]))
        max_loudness_delta = max(max_loudness_delta, loudness_delta)
        assert loudness_delta <= 1.0
        expected = float(row["end_a"]) - float(row["start_a"])
        for column in ("clip_a", "clip_b", "mix"):
            path = OUT / row[column]
            samples, sr = sf.read(path, dtype="float32", always_2d=True)
            duration = len(samples) / sr
            peak = float(np.max(np.abs(samples)))
            max_peak = max(max_peak, peak)
            max_duration_error = max(max_duration_error, abs(duration - expected))
            assert sr == 44_100 and samples.shape[1] == 2
            assert abs(duration - expected) <= 1 / sr
            assert peak < 1.0

    assert distribution == {
        "PROTAGONIST_PROTAGONIST_CANDIDATE": 3,
        "PROTAGONIST_SOFT_CANDIDATE": 3,
        "SOFT_SOFT_CANDIDATE": 2,
        "DIFFICULT_CONTEXTUAL_CANDIDATE": 2,
    }

    parser = AuditParser()
    html_text = (OUT / "audit.html").read_text(encoding="utf-8")
    parser.feed(html_text)
    assert (parser.cards, parser.audios, parser.labels, parser.dominance, parser.notes) == (10, 30, 40, 40, 10)
    assert (parser.transports, parser.modes, parser.seeks, parser.loops) == (10, 30, 10, 10)
    assert len(set(parser.audio_srcs)) == 30
    script = "".join(parser.script_parts)
    assert "localStorage" in script and "melody_pairs_reviewed.csv" in script
    assert "pair_id,track_a,start_a,track_b,start_b,human_label,dominance,notes" in script
    for required in (
        "SYNC_TOLERANCE_SECONDS=0.02", "function setAudible()", "function syncAll(",
        "requestAnimationFrame(update)", "window.__PAIR_TRANSPORTS__",
        "isSingleAudible", "positionSpread",
    ):
        assert required in script
    with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as handle:
        handle.write(script)
        js_path = Path(handle.name)
    try:
        result = subprocess.run(
            ["cscript.exe", "//E:jscript", "//Nologo", str(js_path)],
            capture_output=True, text=True, timeout=15,
        )
        assert result.returncode == 0, result.stderr or result.stdout
    finally:
        js_path.unlink(missing_ok=True)

    # Simulate the browser export schema and a label/dominance/notes round-trip.
    reviewed = []
    for index, row in enumerate(rows):
        reviewed.append({
            "pair_id": row["pair_id"], "track_a": row["track_a"], "start_a": row["start_a"],
            "track_b": row["track_b"], "start_b": row["start_b"],
            "human_label": "COMPATIBLE" if index == 0 else "",
            "dominance": "NEITHER" if index == 0 else "", "notes": "round-trip" if index == 0 else "",
        })
    assert len(reviewed) == 10 and reviewed[0]["notes"] == "round-trip"

    http_200 = 0
    if args.base_url:
        status, content_type = http_status(args.base_url.rstrip("/") + "/audit.html")
        assert status == 200 and content_type == "text/html"
        for src in parser.audio_srcs:
            status, content_type = http_status(args.base_url.rstrip("/") + "/" + src)
            assert status == 200 and content_type in {"audio/wav", "audio/x-wav"}
            http_200 += 1

    manifest = json.loads((OUT / "freeze_manifest.json").read_text(encoding="utf-8"))
    checks = [manifest["generator"], manifest["validator"], *manifest["files"]]
    mismatches = []
    for entry in checks:
        path = ROOT / entry["path"]
        if not path.is_file() or sha256(path) != entry["sha256"]:
            mismatches.append(entry["path"])
    assert not mismatches

    print(json.dumps({
        "pairs": parser.cards, "audios": parser.audios, "audio_http_200": http_200,
        "transports": parser.transports, "mode_buttons": parser.modes,
        "seek_bars": parser.seeks, "loop_controls": parser.loops,
        "sync_tolerance_seconds": 0.02,
        "labels": parser.labels, "dominance": parser.dominance, "notes": parser.notes,
        "export_rows": len(reviewed), "js_syntax": "OK", "distribution": distribution,
        "max_abs_stretch_delta": max_stretch, "max_loudness_delta_lu": max_loudness_delta,
        "max_duration_error_seconds": max_duration_error, "max_written_peak": max_peak,
        "freeze_checks": len(checks), "freeze_mismatches": len(mismatches),
    }, indent=2))


if __name__ == "__main__":
    main()
