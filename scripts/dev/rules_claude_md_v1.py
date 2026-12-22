"""Generates the "Reglas activas" table of CLAUDE.md from scripts/product/active_rules_v1.py (never edit that block by
hand). `--apply` rewrites the block between the markers; without it the script only prints it. The test
tests/test_active_rules_v1.py fails when CLAUDE.md differs from this output."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import active_rules_v1 as ar  # noqa: E402

BEGIN = "<!-- REGLAS-ACTIVAS:BEGIN (generated from scripts/product/active_rules_v1.py by scripts/dev/rules_claude_md_v1.py; do not edit by hand) -->"
END = "<!-- REGLAS-ACTIVAS:END -->"


def render() -> str:
    lines = [BEGIN, "",
             "Status: **aplicada** = a real entry point reaches it; **sin conectar** = built and tested, nothing in the app "
             "calls it (wire it or delete it is mate's decision); **construida, sin pantalla** = used only by a read-only report.",
             "", "| Rule | Kind | Function | Called by | Test | Status |", "|---|---|---|---|---|---|"]
    for r in ar.RULES:
        lines.append(f"| {r.name} | {r.kind} | `{r.function}` | {'`' + r.called_by + '`' if r.called_by else '—'} | "
                     f"{'`' + r.test + '`' if r.test else '— (no direct test)'} | **{r.status}** |")
    lines += ["", END]
    return "\n".join(lines)


def current_block(text: str) -> str | None:
    if BEGIN not in text or END not in text:
        return None
    return text[text.index(BEGIN):text.index(END) + len(END)]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    path = ROOT / "CLAUDE.md"
    raw = path.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    text = raw.replace("\r\n", "\n")
    block = render()
    if "--apply" not in sys.argv:
        print(block)
        return
    old = current_block(text)
    if old is None:
        marker = "## Key facts"
        assert marker in text, "CLAUDE.md has no '## Key facts' section to put the table before"
        text = text.replace(marker, "## Reglas activas\n\n" + block + "\n\n" + marker, 1)
    else:
        text = text.replace(old, block, 1)
    path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    print("CLAUDE.md updated")


if __name__ == "__main__":
    main()
