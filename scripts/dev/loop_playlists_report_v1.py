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
    rows = ["| Playlist | Nivel 1 | Nivel 2 | Nivel 3 | Total |", "|---|---|---|---|---|"]
    for loop in lp.LOOP_KEYS:
        by = [sum(1 for e in out[loop] if e["level"] == n) for n in (1, 2, 3)]
        rows.append(f"| {lp.loop_label(loop)} | {by[0]} | {by[1]} | {by[2]} | {len(out[loop])} |")
    return rows


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    tracks, view = load_tracks()
    real = lp.build_playlists(tracks)
    preview = lp.build_playlists(tracks, require_sections=False)
    lines = ["# Playlists de loops: validación en solo lectura", "",
             f"Tracks con datos: {len(tracks)}. Con las 4 transiciones respondidas: {sum(t['sections_complete'] for t in tracks.values())}.",
             "", "## Real (con el requisito de secciones)", ""] + table(real)
    lines += ["", "## Vista previa SIN el requisito de secciones (solo para mirar la regla; nada de esto se escribe)", ""] + table(preview)
    lines += ["", "## Ejemplos de nivel 3 por playlist", ""]
    for loop in lp.LOOP_KEYS:
        l3 = [e for e in preview[loop] if e["level"] == 3][:3]
        lines.append(f"### {lp.loop_label(loop)}")
        if not l3:
            lines += ["(sin tracks de nivel 3)", ""]
            continue
        for e in l3:
            info = view.get(e["content_id"], {})
            c = e["composition"]
            comp = ", ".join(f"{lp.arc_label(a).split(' · ')[0]} {n}" for a, n in c["arcs"].items() if n)
            lines.append(f"- **{info.get('artist', '?')} — {info.get('title', '?')}** (`{e['content_id']}`): {comp}; "
                         f"voz {c['voice']}, verde sin armonía {c['green_sin_armonia']}, verde con armonía {c['green_con_armonia']}.")
            lines += [f"  - {lp.describe_context(ctx)}" for ctx in e["context"][:3]]
        lines.append("")
    outside = [cid for cid in tracks if not any(e["content_id"] == cid for loop in lp.LOOP_KEYS for e in preview[loop])]
    inside_many = sum(1 for cid in tracks if sum(any(e["content_id"] == cid for e in preview[l]) for l in lp.LOOP_KEYS) > 1)
    lines += [f"Tracks que no entran en ninguna playlist (vista previa): {len(outside)} de {len(tracks)}.",
              f"Tracks que entran en más de una playlist: {inside_many}."]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
