"""Objective validation of the halves rule (loop_halves_v1) against the neighbouring CONFIDENT quadratures - no ear.
Fixed beforehand (Opus 2026-12-22, not changed by the result): for each far tie (a doubtful stretch with two tied arcs at
ring distance >= 2) take the nearest confident colour quadrature on each side (up to 2 positions, skipping greens and voice).
  mezcla     confirmed when the first half agrees with the previous neighbour's arc AND the second half with the next one's
  compatible confirmed when the confident neighbours on both sides are inside the loop's family
A half "agrees" with an arc when that arc's score in the half is within the system's tie fraction of the half's best (the
primary reading); the strict reading (the half's single winning arc equals it) is reported next to it.
Criterion: adopt when neighbours contradict in less than 10 % of the cases the rule classifies and the disagreements do not
pile up in one kind of place. Reads output/loop_inputs_v1/inputs.json; writes only output/loop_halves_validation_v1/."""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import loop_halves_v1 as lh  # noqa: E402

SRC = ROOT / "output" / "loop_inputs_v1" / "inputs.json"
OUT = ROOT / "output" / "loop_halves_validation_v1"
REACH = 2


def neighbour(by_q: dict, q: int, step: int) -> dict | None:
    """Nearest confident colour quadrature in the direction `step` (-1 / +1), at most REACH positions away."""
    for d in range(1, REACH + 1):
        cand = by_q.get(q + step * d)
        if cand is not None and cand["kind"] == "color":
            return cand
    return None


def agrees(half_scores: list[float], arc: int, tie_fraction: float, strict: bool) -> bool:
    best = max(half_scores)
    if strict:
        return arc == max(range(6), key=lambda a: (half_scores[a], -a))
    return best > 0 and half_scores[arc] >= best * tie_fraction


def judge(stretch: dict, prev: dict | None, nxt: dict | None, loop: int, strict: bool = False) -> tuple[str, str]:
    """-> (rule class 'compatible'|'mezcla'|other, verdict 'confirma'|'contradice'|'sin_vecinas')."""
    th = stretch["thresholds"]
    c = lh.classify(stretch["arc_scores"], stretch["half_scores"], loop, th["tie_fraction"], th["confidence"])
    cls = c["verdict"] if c["verdict"] == lh.COMPATIBLE else ("mezcla" if c["why"] == "mitad" else c["verdict"] + "_" + c["why"])
    if cls not in (lh.COMPATIBLE, "mezcla"):
        return cls, "no_evaluada"
    if prev is None and nxt is None:
        return cls, "sin_vecinas"
    if cls == lh.COMPATIBLE:
        checks = [lh.ring_dist(loop, n["arc"]) <= 1 for n in (prev, nxt) if n is not None]
    else:
        checks = []
        if prev is not None:
            checks.append(agrees(stretch["half_scores"][0], prev["arc"], th["tie_fraction"], strict))
        if nxt is not None:
            checks.append(agrees(stretch["half_scores"][1], nxt["arc"], th["tie_fraction"], strict))
    return cls, "confirma" if all(checks) else "contradice"


def place(stretch: dict, prev: dict | None, nxt: dict | None, n_quads: int) -> str:
    q = stretch["quadrature"]
    if q <= REACH or q > n_quads - REACH:
        return "borde del track"
    if prev is not None and nxt is not None and prev["arc"] != nxt["arc"]:
        return "cambio de color entre vecinas"
    return "otro lugar"


def run() -> dict:
    tracks = [t for t in json.loads(SRC.read_text(encoding="utf-8")) if "quadratures" in t]
    rows = []
    for t in tracks:
        by_q = {q["quadrature"]: q for q in t["quadratures"]}
        n = max(by_q)
        for s in t["quadratures"]:
            if s.get("cause") != "empate" or not s.get("tie_far") or not s.get("half_scores"):
                continue
            loop = min(s["doubt_arcs"])
            prev, nxt = neighbour(by_q, s["quadrature"], -1), neighbour(by_q, s["quadrature"], +1)
            cls, verdict = judge(s, prev, nxt, loop)
            _c2, strict_verdict = judge(s, prev, nxt, loop, strict=True)
            rows.append({"content_id": t["content_id"], "quadrature": s["quadrature"], "start_seconds": s["start_seconds"],
                         "loop": loop, "class": cls, "verdict": verdict, "strict_verdict": strict_verdict,
                         "prev": prev and prev["arc"], "next": nxt and nxt["arc"], "place": place(s, prev, nxt, n)})
    return {"rows": rows}


def table(rows: list[dict], key: str = "verdict") -> dict:
    out = {}
    for cls in (lh.COMPATIBLE, "mezcla"):
        sel = [r for r in rows if r["class"] == cls]
        c = Counter(r[key] for r in sel)
        with_n = c["confirma"] + c["contradice"]
        out[cls] = {"total": len(sel), "confirma": c["confirma"], "contradice": c["contradice"], "sin_vecinas": c["sin_vecinas"],
                    "pct_con_vecinas": (100 * c["contradice"] / with_n) if with_n else None,
                    "pct_de_clasificadas": (100 * c["contradice"] / len(sel)) if sel else None}
    allsel = [r for r in rows if r["class"] in (lh.COMPATIBLE, "mezcla")]
    c = Counter(r[key] for r in allsel)
    with_n = c["confirma"] + c["contradice"]
    out["todas"] = {"total": len(allsel), "confirma": c["confirma"], "contradice": c["contradice"], "sin_vecinas": c["sin_vecinas"],
                    "pct_con_vecinas": (100 * c["contradice"] / with_n) if with_n else None,
                    "pct_de_clasificadas": (100 * c["contradice"] / len(allsel)) if allsel else None}
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    res = run()
    rows = res["rows"]
    OUT.mkdir(parents=True, exist_ok=True)
    lines = ["# Validación objetiva de la regla de mitades (contra las vecinas confiables)", "",
             f"Empates lejanos analizados: {len(rows)}. Clasificación: " + ", ".join(f"{k} {v}" for k, v in sorted(Counter(r['class'] for r in rows).items())) + ".", ""]
    for title, key in (("Lectura principal (la mitad coincide si el arco vecino está dentro de la tolerancia de empate del sistema)", "verdict"),
                       ("Lectura estricta (el arco ganador único de la mitad debe ser el de la vecina)", "strict_verdict")):
        t = table(rows, key)
        lines += [f"## {title}", "", "| Clasificación | Casos | Confirman | Contradicen | Sin vecinas | % contradicen (con vecinas) | % contradicen (de todas las clasificadas) |",
                  "|---|---|---|---|---|---|---|"]
        f = lambda v: "—" if v is None else f"{v:.1f} %"  # noqa: E731
        for k in (lh.COMPATIBLE, "mezcla", "todas"):
            r = t[k]
            lines.append(f"| {k} | {r['total']} | {r['confirma']} | {r['contradice']} | {r['sin_vecinas']} | {f(r['pct_con_vecinas'])} | {f(r['pct_de_clasificadas'])} |")
        lines.append("")
    dis = [r for r in rows if r["verdict"] == "contradice"]
    lines += ["## Desacuerdos (lectura principal)", "", "Lugares: " + (", ".join(f"{k}: {v}" for k, v in sorted(Counter(r['place'] for r in dis).items())) or "ninguno"),
              "", "(No hay secciones marcadas todavía, así que «cambio de sección» se aproxima con: el track empieza/termina, o las vecinas confiables de los dos lados tienen distinto color.)", "",
              "| Track | Cuadratura | Tiempo | Clase | Loop | Vecina anterior | Vecina siguiente | Lugar |", "|---|---|---|---|---|---|---|---|"]
    import loop_playlists_v1 as lp
    nm = lambda a: "—" if a is None else lp.arc_label(a).split(" · ")[0]  # noqa: E731
    for r in dis:
        s = int(r["start_seconds"])
        lines.append(f"| `{r['content_id']}` | {r['quadrature']} | {s // 60}:{s % 60:02d} | {r['class']} | {nm(r['loop'])} | {nm(r['prev'])} | {nm(r['next'])} | {r['place']} |")
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT / "rows.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    print("\n".join(lines[:40]))


if __name__ == "__main__":
    main()
