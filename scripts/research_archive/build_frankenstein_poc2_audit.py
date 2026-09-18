"""Build POC2 static listening audit strictly from frozen POC1 outputs."""
from __future__ import annotations

import csv
import hashlib
import html
import json
import math
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
P1 = ROOT / "output" / "frankenstein_poc1"
OUT = ROOT / "output" / "frankenstein_poc2"
LAYERS = ["vocal", "groove", "bass", "percussion", "pad", "lead", "fx"]
CORR_KEYS = ["vocal", "instrumental", "groove", "bass", "percussion", "pad", "lead", "fx", "intensity"]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def fmt_time(seconds: float) -> str:
    minutes, secs = divmod(max(0, seconds), 60)
    return f"{int(minutes):02d}:{secs:04.1f}"


def percentile(values, q):
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    lower, upper = math.floor(position), math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] * (upper - position) + ordered[upper] * (position - lower)


def correlation(a, b):
    am, bm = sum(a) / len(a), sum(b) / len(b)
    numerator = sum((x - am) * (y - bm) for x, y in zip(a, b))
    denominator = math.sqrt(sum((x - am) ** 2 for x in a) * sum((y - bm) ** 2 for y in b))
    return numerator / denominator if denominator else 0.0


def intensity_contrast(similarities):
    """Raw high-minus-low contrast; not a probability or calibrated intensity."""
    high = (similarities["intensity_4"]["mean_cosine"] + similarities["intensity_5"]["mean_cosine"]) / 2
    low = (similarities["intensity_1"]["mean_cosine"] + similarities["intensity_2"]["mean_cosine"]) / 2
    return high - low


def build_rows(clap, comparison):
    bs = {(r["track"], int(r["quadrature_index"])): r for r in comparison}
    rows = []
    for track in clap["tracks"]:
        for window in track["windows"]:
            scores = {name: values["mean_cosine"] for name, values in window["similarities"].items()}
            scores["intensity"] = intensity_contrast(window["similarities"])
            key = (track["track"], window["index"])
            rows.append({
                "track": track["track"], "q": window["index"] + 1,
                "q_zero": window["index"], "start": window["start_seconds"],
                "end": window["end_seconds"], "scores": scores,
                "bs_vocal": float(bs[key]["bs_vocal_to_mixture_db_p95"]),
            })
    return rows


def write_csvs(rows):
    OUT.mkdir(parents=True, exist_ok=True)
    distributions = []
    for concept in CORR_KEYS:
        values = [r["scores"][concept] for r in rows]
        mean = sum(values) / len(values)
        distributions.append({
            "concept": concept, "min": min(values), "p10": percentile(values, .10),
            "p25": percentile(values, .25), "median": percentile(values, .50),
            "p75": percentile(values, .75), "p90": percentile(values, .90),
            "max": max(values), "std": math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)),
        })
    with (OUT / "clap_score_distributions.csv").open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=list(distributions[0]))
        writer.writeheader(); writer.writerows(distributions)
    correlations = {a: {b: correlation([r["scores"][a] for r in rows], [r["scores"][b] for r in rows]) for b in CORR_KEYS} for a in CORR_KEYS}
    with (OUT / "clap_correlations.csv").open("w", newline="", encoding="utf-8") as target:
        writer = csv.writer(target); writer.writerow(["concept", *CORR_KEYS])
        for concept in CORR_KEYS: writer.writerow([concept, *[correlations[concept][other] for other in CORR_KEYS]])
    return distributions, correlations


def extremes(rows):
    result = {}
    for concept in LAYERS:
        ordered = sorted(rows, key=lambda r: r["scores"][concept])
        compact = lambda r: {"track": r["track"], "quadrature": r["q"], "start_seconds": r["start"], "end_seconds": r["end"], "score": r["scores"][concept]}
        result[concept] = {"bottom_10": [compact(r) for r in ordered[:10]], "top_10": [compact(r) for r in reversed(ordered[-10:])]}
    (OUT / "clap_extremes.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def mert_extremes(mert):
    result = []
    for track in mert["tracks"]:
        candidates = [w for w in track["windows"] if w["consecutive_cosine_distance"] is not None]
        for window in sorted(candidates, key=lambda w: w["consecutive_cosine_distance"], reverse=True)[:5]:
            result.append({"track": track["track"], "previous_quadrature": window["index"],
                           "next_quadrature": window["index"] + 1, "time_seconds": window["start_seconds"],
                           "distance": window["consecutive_cosine_distance"]})
    (OUT / "mert_change_extremes.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def bar(value, limits):
    lo, hi = limits
    width = 50 if hi == lo else 100 * (value - lo) / (hi - lo)
    return f'<div class="score"><span>{value:.3f}</span><i style="width:{width:.1f}%"></i></div>'


def seek_link(track, q, start, label):
    return f'<button class="seek" data-track="{html.escape(track, quote=True)}" data-time="{start:.6f}">{html.escape(label)}</button>'


def build_html(rows, manifest, distributions, correlations, ext, mert_changes):
    audio_paths = {t["track"]: t["path"] for t in manifest["tracks"]}
    limits = {key: (min(r["scores"][key] for r in rows), max(r["scores"][key] for r in rows)) for key in LAYERS}
    bs_limits = (min(r["bs_vocal"] for r in rows), max(r["bs_vocal"] for r in rows))
    sections = []
    for track_name, audio_path in audio_paths.items():
        track_rows = [r for r in rows if r["track"] == track_name]
        body = []
        for r in track_rows:
            cells = "".join(f"<td>{bar(r['scores'][key], limits[key])}</td>" for key in LAYERS)
            body.append(f'<tr class="qrow" data-track="{html.escape(track_name, quote=True)}" data-time="{r["start"]:.6f}"><td>Q{r["q"]}</td><td>{fmt_time(r["start"])}–{fmt_time(r["end"])}</td>{cells}<td>{bar(r["bs_vocal"], bs_limits)}</td></tr>')
        src = "/" + quote(audio_path.replace("\\", "/"), safe="/")
        sections.append(f'<section><h2>{html.escape(track_name)}</h2><audio id="audio-{hashlib.md5(track_name.encode()).hexdigest()}" data-track="{html.escape(track_name, quote=True)}" controls preload="metadata" src="{src}"></audio><div class="table-wrap"><table><thead><tr><th>Q</th><th>Time</th>{"".join(f"<th>{k.upper()}</th>" for k in LAYERS)}<th>BS Vocal Evidence</th></tr></thead><tbody>{"".join(body)}</tbody></table></div></section>')
    extreme_sections = []
    for concept in LAYERS:
        columns = []
        for side, title in (("top_10", "Top 10"), ("bottom_10", "Bottom 10")):
            items = "".join(f'<li>{seek_link(x["track"], x["quadrature"], x["start_seconds"], "▶")} <b>{html.escape(x["track"])}</b> · Q{x["quadrature"]} · {fmt_time(x["start_seconds"])} · <code>{x["score"]:.3f}</code></li>' for x in ext[concept][side])
            columns.append(f"<div><h4>{title}</h4><ol>{items}</ol></div>")
        extreme_sections.append(f'<section class="extreme"><h3>{concept.upper()}</h3><div class="columns">{"".join(columns)}</div></section>')
    corr_rows = "".join("<tr><th>" + a + "</th>" + "".join(f'<td style="--strength:{abs(correlations[a][b]):.3f}">{correlations[a][b]:.2f}</td>' for b in CORR_KEYS) + "</tr>" for a in CORR_KEYS)
    dist_rows = "".join("<tr>" + "".join(f"<td>{d[k] if k == 'concept' else f'{d[k]:.3f}'}</td>" for k in d) + "</tr>" for d in distributions)
    mert_items = "".join(f'<tr><td>{seek_link(x["track"], x["next_quadrature"], x["time_seconds"], "▶")}</td><td>{html.escape(x["track"])}</td><td>Q{x["previous_quadrature"]} → Q{x["next_quadrature"]}</td><td>{fmt_time(x["time_seconds"])}</td><td>{x["distance"]:.4f}</td></tr>' for x in mert_changes)
    document = f'''<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Frankenstein POC2 · CLAP Layer Audit</title><style>
body{{font:14px system-ui;background:#111318;color:#e7e9ee;margin:0}}main{{max-width:1500px;margin:auto;padding:24px}}h1{{margin-bottom:4px}}.note{{color:#aeb5c2;max-width:1000px}}section{{background:#191c23;border:1px solid #303540;border-radius:10px;padding:16px;margin:18px 0}}audio{{width:100%}}.table-wrap{{overflow:auto;max-height:620px}}table{{border-collapse:collapse;width:100%;min-width:1100px}}th,td{{padding:7px;border-bottom:1px solid #303540;text-align:left;white-space:nowrap}}thead th{{position:sticky;top:0;background:#20242d;z-index:1}}.qrow{{cursor:pointer}}.qrow:hover{{background:#252a34}}.score{{position:relative;width:94px;background:#2b303a;border-radius:3px;overflow:hidden;padding:3px 5px}}.score i{{position:absolute;left:0;bottom:0;height:3px;background:#9ca6b8}}.score span{{position:relative;z-index:1;font-variant-numeric:tabular-nums}}.columns{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}li{{margin:5px 0}}button.seek{{border:1px solid #596273;background:#272c36;color:#fff;border-radius:4px;cursor:pointer}}.corr td{{background:rgba(120,140,175,var(--strength))}}code{{color:#cfd7e6}}@media(max-width:800px){{.columns{{grid-template-columns:1fr}}}}
</style></head><body><main><h1>CLAP Layer Audit · POC 2</h1><p class="note">Escucha e inspección de 136 cuadraturas congeladas del POC1. Las barras usan min–max global sólo para visualización; los números son similitudes cosine crudas, no probabilidades. BS Vocal es evidencia p95 vocal/mixture en dB, sin fusión. “Intensity” abajo es únicamente el contraste descriptivo mean(I4,I5) − mean(I1,I2).</p>
<h2>Tracks y cuadraturas</h2>{''.join(sections)}<h2>Extremos CLAP</h2><p class="note">Los botones reproducen la cuadratura en el player correspondiente. Top/bottom no implican verdad ni accuracy.</p>{''.join(extreme_sections)}
<section><h2>Correlaciones CLAP</h2><div class="table-wrap"><table class="corr"><thead><tr><th></th>{''.join(f'<th>{k}</th>' for k in CORR_KEYS)}</tr></thead><tbody>{corr_rows}</tbody></table></div></section>
<section><h2>Distribuciones</h2><div class="table-wrap"><table><thead><tr>{''.join(f'<th>{k}</th>' for k in distributions[0])}</tr></thead><tbody>{dist_rows}</tbody></table></div></section>
<section><h2>MERT — mayores cambios detectados</h2><p class="note">Cinco mayores distancias cosine consecutivas por track; no se interpreta automáticamente qué cambió.</p><table><thead><tr><th>Play</th><th>Track</th><th>Transición</th><th>Time</th><th>Distance</th></tr></thead><tbody>{mert_items}</tbody></table></section>
</main><script>
const players=Object.fromEntries([...document.querySelectorAll('audio')].map(a=>[a.dataset.track,a]));
function playAt(track,time){{const a=players[track];if(!a)return;Object.values(players).forEach(p=>{{if(p!==a)p.pause()}});a.currentTime=Number(time);a.play();a.scrollIntoView({{behavior:'smooth',block:'center'}})}}
document.addEventListener('click',e=>{{const target=e.target.closest('[data-track][data-time]');if(!target)return;e.stopPropagation();playAt(target.dataset.track,target.dataset.time)}});
</script></body></html>'''
    (OUT / "clap_layer_audit.html").write_text(document, encoding="utf-8")


def main():
    source_files = [P1 / "manifest.json", P1 / "clap_results.json", P1 / "mert_results.json", P1 / "comparison.csv", P1 / "checkpoints" / "music_audioset_epoch_15_esc_90.14.pt"]
    before = {str(path.relative_to(ROOT)).replace("\\", "/"): sha256(path) for path in source_files}
    manifest, clap, mert = load_json(source_files[0]), load_json(source_files[1]), load_json(source_files[2])
    with source_files[3].open(encoding="utf-8", newline="") as source: comparison = list(csv.DictReader(source))
    rows = build_rows(clap, comparison)
    distributions, correlations = write_csvs(rows)
    ext, changes = extremes(rows), mert_extremes(mert)
    build_html(rows, manifest, distributions, correlations, ext, changes)
    after = {str(path.relative_to(ROOT)).replace("\\", "/"): sha256(path) for path in source_files}
    integrity = {"poc1_unchanged": before == after, "source_sha256": after, "tracks": len(manifest["tracks"]), "quadratures": len(rows), "heavy_inference_run": False}
    (OUT / "integrity.json").write_text(json.dumps(integrity, indent=2) + "\n", encoding="utf-8")
    readme = """# Frankenstein POC 2 — CLAP layer listening audit

Static, read-only listening report built from the frozen POC1 results. No model
was loaded and no inference, prompt change, thresholding, classifier, fusion, or
ground-truth annotation was performed.

Serve from the repository root with the existing Range-capable server:

    .\\.venv\\Scripts\\python.exe scripts\\serve_vocal_exp1_annotation.py --port 8765

Then open:

    http://127.0.0.1:8765/output/frankenstein_poc2/clap_layer_audit.html

Bars are global min–max visual aids while displayed values remain raw cosine
similarities. `intensity` in the correlation/distribution tables is the explicit
diagnostic contrast `mean(intensity_4, intensity_5) - mean(intensity_1,
intensity_2)`; it is not a calibrated energy score.

BS-RoFormer evidence is the existing per-quadrature p95 vocal-to-mixture dB
column from POC1. MERT lists only the five largest consecutive-window distances
per track. Neither source is fused with CLAP.
"""
    (OUT / "README.md").write_text(readme, encoding="utf-8")
    print(json.dumps(integrity))


if __name__ == "__main__":
    main()
