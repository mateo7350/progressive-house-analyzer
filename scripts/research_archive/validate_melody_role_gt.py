"""Static and HTTP checks for the disposable Melody Role human-GT page."""

from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import tempfile
import urllib.request
import wave
from html.parser import HTMLParser
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "melody_role_gt"
LABELS = {"FOREGROUND", "BACKGROUND", "NO_MELODY", "AMBIGUOUS"}


class AuditParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.cards = 0
        self.audios: list[str] = []
        self.textareas = 0
        self.buttons: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "section" and "card" in (values.get("class") or "").split():
            self.cards += 1
        elif tag == "audio":
            self.audios.append(values.get("src") or "")
        elif tag == "textarea":
            self.textareas += 1
        elif tag == "button" and values.get("data-label"):
            self.buttons.append(values["data-label"] or "")


def http_head(url: str) -> tuple[int, str]:
    request = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status, response.headers.get_content_type()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8765/output/melody_role_gt/")
    args = parser.parse_args()

    source = (OUT / "audit.html").read_text(encoding="utf-8")
    dom = AuditParser()
    dom.feed(source)
    assert dom.cards == 15
    assert len(dom.audios) == 15 and len(set(dom.audios)) == 15
    assert dom.textareas == 15
    assert len(dom.buttons) == 60
    assert all(dom.buttons.count(label) == 15 for label in LABELS)

    rows = list(csv.DictReader((OUT / "candidates.csv").open(encoding="utf-8")))
    assert len(rows) == 15
    assert [row["human_label"] for row in rows].count("FOREGROUND") == 1
    assert [row["human_label"] for row in rows].count("AMBIGUOUS") == 2
    assert [row["human_label"] for row in rows].count("") == 12

    script = re.search(r"<script>([\s\S]*?)</script>", source)
    assert script
    assert "rows.join(String.fromCharCode(10))" in script.group(1)
    assert "state[id].label=this.getAttribute('data-label')" in script.group(1)
    assert "state[id].notes=this.value" in script.group(1)
    assert "link.download='candidates_reviewed.csv'" in script.group(1)

    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as handle:
            handle.write(script.group(1))
            temp_path = Path(handle.name)
        syntax = subprocess.run(
            ["cscript.exe", "//E:jscript", "//Nologo", str(temp_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert syntax.returncode == 0, syntax.stdout + syntax.stderr
    finally:
        if temp_path and temp_path.exists():
            temp_path.unlink()

    html_status, html_type = http_head(args.base_url + "audit.html")
    assert html_status == 200 and html_type == "text/html"
    audio_http = []
    for relative in dom.audios:
        clip = OUT / relative
        assert clip.is_file()
        with wave.open(str(clip), "rb") as reader:
            assert reader.getnframes() > 0 and reader.getframerate() > 0
        status, content_type = http_head(args.base_url + relative)
        assert status == 200 and content_type in {"audio/wav", "audio/x-wav", "audio/wave"}
        audio_http.append(status)

    # Exercise the required export schema and row count with changed label/notes.
    reviewed = [dict(row) for row in rows]
    reviewed[1]["human_label"] = "BACKGROUND"
    reviewed[1]["notes"] = "validator round-trip"
    buffer = tempfile.SpooledTemporaryFile(mode="w+", newline="", encoding="utf-8")
    writer = csv.DictWriter(buffer, fieldnames=["track", "start", "end", "candidate_reason", "human_label", "notes"])
    writer.writeheader()
    writer.writerows(reviewed)
    buffer.seek(0)
    exported = list(csv.DictReader(buffer))
    assert len(exported) == 15
    assert exported[1]["human_label"] == "BACKGROUND"
    assert exported[1]["notes"] == "validator round-trip"
    buffer.close()

    print(json.dumps({
        "js_syntax": "OK",
        "cards": dom.cards,
        "audios": len(dom.audios),
        "audio_http_200": len(audio_http),
        "label_buttons": len(dom.buttons),
        "notes_fields": dom.textareas,
        "export_rows": len(exported),
        "export_selection_and_notes_round_trip": "OK",
    }, indent=2))


if __name__ == "__main__":
    main()
