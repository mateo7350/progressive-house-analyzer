"""Create the deterministic 20-position DJ Tagger listening test.

The selection is based solely on the already-materialized upstream
``effective_energy`` ranking. Human metadata is written to the companion CSV
for later reference, but is deliberately excluded from the HTML payload.
"""

from __future__ import annotations

import csv
import html
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "output" / "external_energy_benchmark_v1" / "dj_tagger_per_track_outputs.csv"
OUT = ROOT / "output" / "external_energy_benchmark_v1" / "listening_test_20_levels"
CSV_OUT = OUT / "selected_tracks.csv"
HTML_OUT = OUT / "index.html"

TARGETS = (5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 99)
SCORE_NAME = "effective_energy"


def file_uri(path_text: str) -> str:
    return "file:///" + quote(str(Path(path_text)).replace("\\", "/"), safe="/:()'-_.~")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with INPUT.open("r", encoding="utf-8", newline="") as fh:
        rows = [row for row in csv.DictReader(fh) if row.get("status") == "OK" and row.get(SCORE_NAME)]
    if len(rows) != 210:
        raise RuntimeError(f"expected 210 valid DJ Tagger rows, found {len(rows)}")

    # Ties use ContentID only. No human-provided value participates in sorting
    # or in the percentile selections.
    rows.sort(key=lambda row: (float(row[SCORE_NAME]), int(row["ContentID"])))
    selected: list[dict[str, str]] = []
    used_indices: set[int] = set()
    for position, target in enumerate(TARGETS, start=1):
        target_index = (target / 100.0) * (len(rows) - 1)
        chosen_index = min(
            range(len(rows)),
            key=lambda index: (abs(index - target_index), int(rows[index]["ContentID"])),
        )
        if chosen_index in used_indices:
            raise RuntimeError(f"non-unique selection at P{target}")
        used_indices.add(chosen_index)
        source = rows[chosen_index]
        original = source["original_path"]
        playback = original if Path(original).is_file() else source["benchmark_path"]
        if not Path(playback).is_file():
            raise FileNotFoundError(f"no playable file for ContentID {source['ContentID']}: {playback}")
        selected.append({
            "position": f"{position:02d}",
            "target_percentile": f"P{target}",
            "artist": source["artist"],
            "title": source["title"],
            "effective_energy": f"{float(source[SCORE_NAME]):.6f}",
            "original_path": original,
            "playback_path": playback,
            "human_function": source["function_tag"],
            "human_rating": source["rating_stars"],
        })

    with CSV_OUT.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(selected[0]))
        writer.writeheader()
        writer.writerows(selected)

    cards = []
    for row in selected:
        name = html.escape(f"{row['artist']} — {row['title']}")
        score = html.escape(row["effective_energy"])
        src = html.escape(file_uri(row["playback_path"]), quote=True)
        position = html.escape(row["position"])
        cards.append(f'''<section class="card">
  <div class="position">{position}</div>
  <h2>{name}</h2>
  <p>effective_energy: <strong>{score}</strong></p>
  <audio controls preload="metadata" src="{src}">Your browser cannot play this audio file.</audio>
</section>''')
    document = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DJ Tagger — 20-level listening test</title>
<style>
  :root {{ color-scheme:dark; --bg:#101114; --card:#1b1d22; --line:#30333c; --ink:#f2f4f8; --muted:#a9afbc; --accent:#f6c85f; }}
  * {{ box-sizing:border-box; }} body {{ margin:0; background:var(--bg); color:var(--ink); font:16px/1.45 system-ui,-apple-system,Segoe UI,sans-serif; }}
  main {{ width:min(900px,calc(100% - 32px)); margin:44px auto 72px; }} h1 {{ margin:0 0 28px; font-size:24px; font-weight:650; }}
  .card {{ padding:24px; margin:16px 0; border:1px solid var(--line); border-radius:14px; background:var(--card); }}
  .position {{ color:var(--accent); font-weight:750; letter-spacing:.08em; font-size:18px; }} h2 {{ margin:8px 0 4px; font-size:18px; }} p {{ margin:0 0 18px; color:var(--muted); }} audio {{ width:100%; display:block; }}
</style>
</head>
<body><main><h1>DJ Tagger — listening test</h1>{''.join(cards)}</main></body>
</html>'''
    HTML_OUT.write_text(document, encoding="utf-8")

    rendered = HTML_OUT.read_text(encoding="utf-8")
    assert rendered.count('class="card"') == 20
    assert "human_function" not in rendered and "human_rating" not in rendered
    assert all(html.escape(row["artist"]) in rendered and html.escape(row["title"]) in rendered for row in selected)
    print(f"selected={len(selected)}; csv={CSV_OUT}; html={HTML_OUT}")


if __name__ == "__main__":
    main()
