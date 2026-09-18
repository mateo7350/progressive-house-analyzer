"""Create a blind-free, deterministic five-level DJ Tagger listening audit.

Selection uses only the already-materialized upstream ``effective_energy``.
Human function and rating metadata are retained exclusively in the CSV, never
embedded in the local HTML.
"""

from __future__ import annotations

import csv
import html
from pathlib import Path
from urllib.parse import quote


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "output" / "external_energy_benchmark_v1" / "dj_tagger_per_track_outputs.csv"
OUT = ROOT / "output" / "external_energy_benchmark_v1" / "listening_test_5_levels"
CSV_OUT = OUT / "selected_tracks.csv"
HTML_OUT = OUT / "index.html"

TARGETS = [(1, 10), (2, 30), (3, 50), (4, 70), (5, 90)]
SCORE_NAME = "effective_energy"


def file_uri(path_text: str) -> str:
    path = Path(path_text)
    # A direct absolute file URI keeps the page functional when opened via file://.
    return "file:///" + quote(str(path).replace("\\", "/"), safe="/:()'-_.~")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with INPUT.open("r", encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh) if r.get("status") == "OK" and r.get(SCORE_NAME)]
    if len(rows) != 210:
        raise RuntimeError(f"expected 210 valid DJ Tagger rows, found {len(rows)}")

    # Tie-break exclusively by ContentID. No human-derived field participates.
    rows.sort(key=lambda r: (float(r[SCORE_NAME]), int(r["ContentID"])))
    selected: list[dict[str, str]] = []
    for test_star, target in TARGETS:
        target_index = (target / 100.0) * (len(rows) - 1)
        chosen_index = min(range(len(rows)), key=lambda i: (abs(i - target_index), int(rows[i]["ContentID"])))
        source = rows[chosen_index]
        original = source["original_path"]
        playback = original if Path(original).is_file() else source["benchmark_path"]
        selected.append({
            "test_star": str(test_star),
            "target_percentile": f"P{target}",
            "artist": source["artist"],
            "title": source["title"],
            "dj_tagger_score": f"{float(source[SCORE_NAME]):.6f}",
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
        score = html.escape(row["dj_tagger_score"])
        src = html.escape(file_uri(row["playback_path"]), quote=True)
        star = html.escape(row["test_star"])
        cards.append(f'''<section class="card">
  <div class="star">★{star}</div>
  <h2>{name}</h2>
  <p>DJ Tagger score: <strong>{score}</strong></p>
  <audio controls preload="metadata" src="{src}">Your browser cannot play this audio file.</audio>
</section>''')
    document = f'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DJ Tagger — 5-level listening test</title>
<style>
  :root {{ color-scheme: dark; --bg:#101114; --card:#1b1d22; --line:#30333c; --ink:#f2f4f8; --muted:#a9afbc; --accent:#f6c85f; }}
  * {{ box-sizing:border-box; }} body {{ margin:0; background:var(--bg); color:var(--ink); font:16px/1.45 system-ui,-apple-system,Segoe UI,sans-serif; }}
  main {{ width:min(900px,calc(100% - 32px)); margin:44px auto 72px; }}
  h1 {{ margin:0 0 28px; font-size:24px; font-weight:650; }}
  .card {{ padding:24px; margin:16px 0; border:1px solid var(--line); border-radius:14px; background:var(--card); }}
  .star {{ color:var(--accent); font-weight:750; letter-spacing:.06em; font-size:18px; }} h2 {{ margin:8px 0 4px; font-size:18px; }} p {{ margin:0 0 18px; color:var(--muted); }}
  audio {{ width:100%; display:block; }}
</style>
</head>
<body><main><h1>DJ Tagger — listening test</h1>{''.join(cards)}</main></body>
</html>'''
    HTML_OUT.write_text(document, encoding="utf-8")

    # Lightweight generation QA: visual cards are exactly five and human fields
    # are intentionally absent from the HTML payload.
    rendered = HTML_OUT.read_text(encoding="utf-8")
    assert rendered.count('class="card"') == 5
    assert "human_function" not in rendered and "human_rating" not in rendered
    assert all(
        html.escape(row["artist"]) in rendered and html.escape(row["title"]) in rendered
        for row in selected
    )
    print("\n".join(f"star_{r['test_star']}={r['artist']} — {r['title']} | {r['dj_tagger_score']}" for r in selected))


if __name__ == "__main__":
    main()
