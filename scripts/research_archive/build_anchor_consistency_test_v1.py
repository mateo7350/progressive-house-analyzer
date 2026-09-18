"""Create the blinded, fixed-seed Anchor Consistency Test V1.

No model is fitted or scored here. Anchor stars determine only hidden expected
direction. Existing raw MERT vectors are used exclusively to select varied
within-star pairs (near/far), never as a Peak prediction.
"""
from __future__ import annotations

import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "output" / "peak_rating_mvp_v1" / "model_v1"
OUT = ROOT / "output" / "peak_rating_mvp_v1" / "anchor_consistency_v1"
SEED = 20260914


def write_csv(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def file_url(path: str) -> str:
    from urllib.parse import quote
    return "file:///" + quote(path.replace("\\", "/"), safe="/:@-._~!$&'()*+,;=")


def choose_adjacent(left: list[dict], right: list[dict], appearances: Counter[str], selected: set[tuple[str, str]], rng: random.Random) -> tuple[dict, dict]:
    candidates = []
    for a in left:
        for b in right:
            key = tuple(sorted((a["ContentID"], b["ContentID"])))
            if key in selected or appearances[a["ContentID"]] >= 2 or appearances[b["ContentID"]] >= 2:
                continue
            candidates.append((appearances[a["ContentID"]] + appearances[b["ContentID"]], a, b))
    if not candidates:
        raise RuntimeError("unable to satisfy <=2 appearances for an adjacent-star pair")
    best = min(item[0] for item in candidates)
    tied = [(a, b) for score, a, b in candidates if score == best]
    return rng.choice(tied)


def cosine_distance(a: np.ndarray, b: np.ndarray) -> float:
    return float(1.0 - np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def choose_same(bucket: list[dict], vectors: dict[str, np.ndarray], appearances: Counter[str], selected: set[tuple[str, str]], want_far: bool) -> tuple[dict, dict, float]:
    candidates = []
    for index, a in enumerate(bucket):
        for b in bucket[index + 1:]:
            key = tuple(sorted((a["ContentID"], b["ContentID"])))
            if key in selected or appearances[a["ContentID"]] >= 2 or appearances[b["ContentID"]] >= 2:
                continue
            candidates.append((appearances[a["ContentID"]] + appearances[b["ContentID"]], cosine_distance(vectors[a["ContentID"]], vectors[b["ContentID"]]), a, b))
    if not candidates:
        raise RuntimeError("unable to satisfy <=2 appearances for a same-star pair")
    min_use = min(row[0] for row in candidates)
    diverse = [row for row in candidates if row[0] == min_use]
    ordered = sorted(diverse, key=lambda row: row[1])
    row = ordered[-1] if want_far else ordered[0]
    return row[2], row[3], row[1]


def make_html(pairs: list[dict]) -> str:
    public = [{
        "presentation_index": pair["presentation_index"], "pair_id": pair["pair_id"],
        "track_A": {"ContentID": pair["display_A_ContentID"], "artist": pair["display_A_artist"], "title": pair["display_A_title"], "path": pair["display_A_path"], "audio_url": pair["display_A_audio_url"]},
        "track_B": {"ContentID": pair["display_B_ContentID"], "artist": pair["display_B_artist"], "title": pair["display_B_title"], "path": pair["display_B_path"], "audio_url": pair["display_B_audio_url"]},
    } for pair in pairs]
    payload = json.dumps(public, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Anchor Consistency Test</title>
<style>
:root{{color-scheme:dark;--bg:#121217;--card:#1d1d24;--line:#393944;--ink:#f4f3ef;--muted:#b2afa8;--accent:#edbc4d;--chosen:#31564c}}*{{box-sizing:border-box}}body{{margin:0;background:radial-gradient(circle at 15% 0,#292332,#121217 45%);color:var(--ink);font:16px/1.5 Inter,Segoe UI,Arial,sans-serif}}main{{width:min(1050px,calc(100% - 32px));margin:0 auto;padding:46px 0 70px}}h1{{margin:0;font-size:36px;letter-spacing:-.04em}}.prompt{{font-size:18px;margin:10px 0 26px;color:#e9e5dc}}.pair{{margin:28px 0;padding:28px;background:var(--card);border:1px solid var(--line);border-radius:18px}}.pair.done{{border-color:#76bea6}}.number{{font-weight:800;color:#f5d176}}.grid{{display:grid;grid-template-columns:1fr 1fr;gap:22px}}.track{{padding:20px;background:#25252e;border:1px solid #3c3c47;border-radius:14px}}.side{{display:block;color:#e7cc87;font-weight:800;letter-spacing:.08em;font-size:13px}}h2{{font-size:22px;line-height:1.25;margin:7px 0 16px}}audio{{display:block;width:100%}}.choices{{display:flex;gap:12px;justify-content:center;flex-wrap:wrap;margin-top:26px}}button{{cursor:pointer;font:700 16px inherit;color:var(--ink);background:#2b2b36;border:1px solid #555565;border-radius:11px;padding:14px 30px;min-width:130px}}button:hover{{border-color:var(--accent)}}button.active{{background:var(--chosen);border:2px solid #86d0b7}}.status{{min-height:24px;text-align:center;margin:14px 0 0;color:#9cdbbf;font-weight:700}}.export{{display:block;width:100%;margin-top:36px;background:var(--accent);border:0;color:#17130b;font-size:18px;padding:18px}}@media(max-width:700px){{main{{width:min(100% - 20px,1050px);padding-top:24px}}.pair{{padding:18px 14px}}.grid{{grid-template-columns:1fr}}button{{flex:1;padding:14px 16px;min-width:100px}}}}</style></head>
<body><main><h1>Peak Appropriateness</h1><p class="prompt">Entre estos dos tracks, ¿cuál reservarías para un momento más cercano al peak de tu set?</p><div id="pairs"></div><button class="export" type="button" id="export">EXPORT RESPONSES</button></main>
<script>const PAIRS={payload};const answers={{}};const root=document.getElementById('pairs');
function trackBox(label,track){{const box=document.createElement('div');box.className='track';const side=document.createElement('span');side.className='side';side.textContent='TRACK '+label;const name=document.createElement('h2');name.textContent=(track.artist?track.artist+' — ':'')+track.title;const audio=document.createElement('audio');audio.controls=true;audio.preload='metadata';audio.src=track.audio_url;box.append(side,name,audio);return box;}}
PAIRS.forEach(pair=>{{const card=document.createElement('section');card.className='pair';const top=document.createElement('div');top.className='number';top.textContent='Pair '+pair.presentation_index+' / '+PAIRS.length;const grid=document.createElement('div');grid.className='grid';grid.append(trackBox('A',pair.track_A),trackBox('B',pair.track_B));const choices=document.createElement('div');choices.className='choices';const status=document.createElement('p');status.className='status';['A','B','SIMILAR'].forEach(choice=>{{const button=document.createElement('button');button.type='button';button.textContent=choice;button.addEventListener('click',()=>{{answers[pair.pair_id]={{answer:choice,timestamp:new Date().toISOString()}};choices.querySelectorAll('button').forEach(x=>x.classList.remove('active'));button.classList.add('active');card.classList.add('done');status.textContent='Respuesta seleccionada — podés cambiarla.';}});choices.append(button);}});card.append(top,grid,choices,status);root.append(card);}});
document.getElementById('export').addEventListener('click',()=>{{const responses=PAIRS.map(pair=>({{pair_id:pair.pair_id,presentation_index:pair.presentation_index,track_A:pair.track_A,track_B:pair.track_B,answer:answers[pair.pair_id]?.answer??null,timestamp:answers[pair.pair_id]?.timestamp??null}}));const blob=new Blob([JSON.stringify({{schema:'anchor_consistency_responses_v1',exported_at:new Date().toISOString(),responses}},null,2)],{{type:'application/json'}});const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download='responses.json';document.body.append(link);link.click();link.remove();URL.revokeObjectURL(link.href);}});</script></main></body></html>"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    labels = list(csv.DictReader((MODEL / "anchor_labels.csv").open(encoding="utf-8")))
    vectors = np.load(MODEL / "anchor_embeddings.npy", allow_pickle=False)
    if len(labels) != 29 or vectors.shape != (29, 768):
        raise RuntimeError("expected the frozen 29-anchor label/vector artifacts")
    for row, vector in zip(labels, vectors):
        row["star"] = int(row["star"])
        row["presentation_order"] = int(row["presentation_order"])
        row["audio_url"] = file_url(row["path"])
    vectors_by_id = {row["ContentID"]: vector for row, vector in zip(labels, vectors)}
    by_star = defaultdict(list)
    for row in labels:
        by_star[row["star"]].append(row)
    rng = random.Random(SEED)
    appearances: Counter[str] = Counter()
    selected: set[tuple[str, str]] = set()
    canonical: list[dict] = []
    # The four adjacent boundaries are chosen first, with minimum prior use;
    # this gives broad coverage rather than concentrating on any one anchor.
    for low in range(1, 5):
        for number in range(4):
            left, right = choose_adjacent(by_star[low], by_star[low + 1], appearances, selected, rng)
            selected.add(tuple(sorted((left["ContentID"], right["ContentID"]))))
            appearances[left["ContentID"]] += 1; appearances[right["ContentID"]] += 1
            canonical.append({"pair_id": f"adjacent_{low}_{low+1}_{number+1}", "pair_type": f"{low}_vs_{low+1}",
                              "canonical_A": left, "canonical_B": right, "expected": "B", "mert_distance_same_star": ""})
    # Spread same-star pairs across four buckets, alternating near/far vectors.
    # Star 2 is necessarily saturated by the two adjacent boundaries (1↔2
    # and 2↔3), so use the other four available buckets to preserve the
    # declared maximum of two appearances per anchor.
    for star, want_far in zip((1, 3, 4, 5), (False, True, False, True)):
        left, right, distance = choose_same(by_star[star], vectors_by_id, appearances, selected, want_far)
        selected.add(tuple(sorted((left["ContentID"], right["ContentID"]))))
        appearances[left["ContentID"]] += 1; appearances[right["ContentID"]] += 1
        canonical.append({"pair_id": f"same_star_{star}", "pair_type": "same_star", "canonical_A": left, "canonical_B": right,
                          "expected": "SIMILAR_OR_NO_STRONG_ORDER", "mert_distance_same_star": distance})
    if len(canonical) != 20 or max(appearances.values()) > 2:
        raise RuntimeError("pair design invariants failed")
    rng.shuffle(canonical)
    output_rows = []
    for presentation_index, pair in enumerate(canonical, 1):
        swap = bool(rng.randrange(2))
        display_a, display_b = (pair["canonical_B"], pair["canonical_A"]) if swap else (pair["canonical_A"], pair["canonical_B"])
        expected_display = ("A" if pair["expected"] == "B" else "B") if swap and pair["expected"] in {"A", "B"} else pair["expected"]
        if not swap and pair["expected"] in {"A", "B"}:
            expected_display = pair["expected"]
        row = {"presentation_index": presentation_index, "pair_id": pair["pair_id"], "pair_type": pair["pair_type"],
               "random_seed": SEED, "display_swap": swap, "expected_display_direction_hidden": expected_display,
               "mert_distance_same_star_diagnostic": pair["mert_distance_same_star"]}
        for prefix, track in (("canonical_A", pair["canonical_A"]), ("canonical_B", pair["canonical_B"]),
                              ("display_A", display_a), ("display_B", display_b)):
            row.update({f"{prefix}_ContentID": track["ContentID"], f"{prefix}_artist": track["artist"],
                        f"{prefix}_title": track["title"], f"{prefix}_path": track["path"], f"{prefix}_star_hidden": track["star"]})
            if prefix.startswith("display"):
                row[f"{prefix}_audio_url"] = track["audio_url"]
        output_rows.append(row)
    write_csv(OUT / "pair_manifest.csv", output_rows)
    (OUT / "responses.json").write_text(json.dumps({"schema": "anchor_consistency_responses_v1", "responses": []}, indent=2), encoding="utf-8")
    (OUT / "anchor_consistency.html").write_text(make_html(output_rows), encoding="utf-8")
    print(json.dumps({"total_pairs": len(output_rows), "adjacent_pairs": sum(r["pair_type"] != "same_star" for r in output_rows),
                      "same_star_pairs": sum(r["pair_type"] == "same_star" for r in output_rows),
                      "unique_anchors_covered": len(appearances), "max_appearances_per_anchor": max(appearances.values()),
                      "pair_distribution": dict(Counter(r["pair_type"] for r in output_rows)), "seed": SEED}, indent=2))


if __name__ == "__main__":
    main()
