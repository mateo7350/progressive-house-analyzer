"""Read-only validation report for "playlists de loops por color" (point 7 of the design): computes the 7 playlists from
output/loop_inputs_v1/inputs.json (run loop_inputs_report_v1.py first) and writes output/loop_playlists_v1/report.md.
Two views: the REAL one (sections required, today's) and a PREVIEW that ignores the sections requirement so the rule can
be looked at before any track is marked. Reads Rekordbox only for the added date and titles; writes only under output/."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
import loop_playlists_v1 as lp  # noqa: E402

SRC = ROOT / "output" / "loop_inputs_v1" / "inputs.json"
OUT = ROOT / "output" / "loop_playlists_v1"


def load_tracks() -> tuple[dict, dict]:
    import review_api
    view = review_api.cmd_playlist_view({})["tracks"]
    tracks = {}
    for t in json.loads(SRC.read_text(encoding="utf-8")):
        if "quadratures" not in t:
            continue
        info = view.get(t["content_id"], {})
        tracks[t["content_id"]] = {"quads": t["quadratures"], "sections_complete": t["sections"]["complete"],
                                   "added": info.get("addedDate")}
    return tracks, view


def table(out: dict) -> list[str]:
    rows = ["| Playlist | Seguros | Con duda | Total |", "|---|---|---|---|"]
    for loop in lp.LOOP_KEYS:
        by = [sum(1 for e in out[loop] if e["group"] == g) for g in (lp.SEGURO, lp.CON_DUDA)]
        rows.append(f"| {lp.loop_label(loop)} | {by[0]} | {by[1]} | {len(out[loop])} |")
    return rows


def listening_pools(tracks: dict, view: dict) -> tuple[list, list]:
    """Far ties judged by the halves rule: (compatible, real mix), one per track, in a fixed order, only tracks whose audio
    file exists (the listening screen has to be able to play them)."""
    import loop_halves_v1 as lh
    compat, mix = [], []
    for cid in sorted(tracks, key=lambda c: int(c) if c.isdigit() else 0):
        path = (view.get(cid) or {}).get("path") or ""
        if not Path(path).is_file():
            continue
        for q in tracks[cid]["quads"]:
            if q.get("cause") != "empate" or not q.get("half_scores") or not q.get("tie_far"):
                continue
            th = q["thresholds"]
            loop = min(q["doubt_arcs"])
            c = lh.classify(q["arc_scores"], q["half_scores"], loop, th["tie_fraction"], th["confidence"])
            pool = compat if c["verdict"] == lh.COMPATIBLE else (mix if c["why"] == "mitad" else None)
            if pool is not None and all(x[0] != cid for x in pool):
                pool.append((cid, q, loop, c))
    return compat, mix


def listening_cases(tracks: dict, view: dict) -> list[dict]:
    """The six cases (3 + 3) for the listening screen, interleaved so the order gives nothing away."""
    compat, mix = listening_pools(tracks, view)
    cases = []
    for kind, pool in (("compatible", compat[:3]), ("mezcla", mix[:3])):
        for cid, q, loop, _c in pool:
            info = view.get(cid, {})
            cases.append({"content_id": cid, "artist": info.get("artist"), "title": info.get("title"), "path": info["path"],
                          "quadrature": q["quadrature"], "start_seconds": q["start_seconds"], "end_seconds": q["end_seconds"],
                          "half_start_seconds": q["half_start_seconds"], "loop": loop, "tied_arcs": q["doubt_arcs"],
                          "predicted": kind})
    order = [0, 3, 1, 4, 2, 5]
    out = [cases[i] for i in order if i < len(cases)]
    for n, c in enumerate(out, 1):
        c["id"] = f"case_{n}"
    return out


def halves_section(tracks: dict, view: dict, preview_familia: dict) -> list[str]:
    """Opus's halves rule (loop_halves_v1): PREPARED, NOT APPLIED. Both rules stay calculable so they can be compared."""
    import loop_halves_v1 as lh
    mit = lp.build_playlists(tracks, require_sections=False, rule=lp.RULE_MITADES)
    out = ["", "## Regla de mitades (preparada, NO aplicada) frente a la regla de familia actual", "",
           "Vista previa sin el requisito de secciones. Seguros / con duda; entre paréntesis, la regla de familia actual.", "",
           "| Playlist | Seguros | Con duda | Total |", "|---|---|---|---|"]
    for loop in lp.LOOP_KEYS:
        n = [sum(1 for e in mit[loop] if e["group"] == g) for g in (lp.SEGURO, lp.CON_DUDA)]
        f = [sum(1 for e in preview_familia[loop] if e["group"] == g) for g in (lp.SEGURO, lp.CON_DUDA)]
        out.append(f"| {lp.loop_label(loop)} | {n[0]} ({f[0]}) | {n[1]} ({f[1]}) | {len(mit[loop])} ({len(preview_familia[loop])}) |")
    out += ["", "## Seis empates lejanos para escuchar", "",
            "Cada uno es una cuadratura de 8 compases (la segunda mitad empieza a los 4). Los compases se cuentan desde el "
            "inicio de la primera cuadratura del plan. Escuchá con un loop del color indicado encima.", ""]
    compat, mix = listening_pools(tracks, view)
    for title, pool in (("Compatibles con la prueba de mitades (ambas mitades encajan con la familia)", compat[:3]),
                        ("Mezcla real (una mitad se va a un color de afuera)", mix[:3])):
        out += [f"### {title}", ""]
        for cid, q, loop, c in pool:
            info = view.get(cid, {})
            first = (q["quadrature"] - 1) * 8 + 1
            halves = ["encaja" if h else "NO encaja" for h in c["halves_fit"]]
            out.append(f"- **{info.get('artist', '?')} — {info.get('title', '?')}** (`{cid}`), cuadratura {q['quadrature']}: "
                       f"{lp.mmss(q['start_seconds'])}–{lp.mmss(q['end_seconds'])} (compases {first} a {first + 7}; segunda mitad "
                       f"desde {lp.mmss(q['half_start_seconds'])}, compás {first + 4}). Empate entre "
                       f"{' / '.join(lp.arc_label(a) for a in q['doubt_arcs'])}. Loop: **{lp.arc_label(loop)}**. "
                       f"Primera mitad {halves[0]}, segunda mitad {halves[1]}.")
        if not pool:
            out.append("(ninguno)")
        out.append("")
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    tracks, view = load_tracks()
    real = lp.build_playlists(tracks)
    preview = lp.build_playlists(tracks, require_sections=False)
    lines = ["# Playlists de loops: validación en solo lectura", "",
             f"Tracks con datos: {len(tracks)}. Con las 4 transiciones respondidas: {sum(t['sections_complete'] for t in tracks.values())}.",
             "", "## Real (con el requisito de secciones)", ""] + table(real)
    lines += ["", "## Vista previa SIN el requisito de secciones (solo para mirar la regla; nada de esto se escribe)", ""] + table(preview)
    lines += ["", "## Ejemplos «con duda» por playlist", ""]
    for loop in lp.LOOP_KEYS:
        l3 = [e for e in preview[loop] if e["group"] == lp.CON_DUDA][:3]
        lines.append(f"### {lp.loop_label(loop)}")
        if not l3:
            lines += ["(sin tracks con duda)", ""]
            continue
        for e in l3:
            info = view.get(e["content_id"], {})
            c = e["composition"]
            comp = ", ".join(f"{lp.arc_label(a).split(' · ')[0]} {n}" for a, n in c["arcs"].items() if n)
            lines.append(f"- **{info.get('artist', '?')} — {info.get('title', '?')}** (`{e['content_id']}`): {comp}; "
                         f"voz {c['voice']}, verde sin armonía {c['green_sin_armonia']}, verde con armonía {c['green_con_armonia']}.")
            lines += [f"  - {lp.describe_context(ctx)}" for ctx in e["context"][:3]]
        lines.append("")
    lines += halves_section(tracks, view, preview)
    outside = [cid for cid in tracks if not any(e["content_id"] == cid for loop in lp.LOOP_KEYS for e in preview[loop])]
    inside_many = sum(1 for cid in tracks if sum(any(e["content_id"] == cid for e in preview[l]) for l in lp.LOOP_KEYS) > 1)
    lines += [f"Tracks que no entran en ninguna playlist (vista previa): {len(outside)} de {len(tracks)}.",
              f"Tracks que entran en más de una playlist: {inside_many}."]
    OUT.mkdir(parents=True, exist_ok=True)
    cases = listening_cases(tracks, view)
    (ROOT / "output" / "loop_listening_v1").mkdir(parents=True, exist_ok=True)
    (ROOT / "output" / "loop_listening_v1" / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
