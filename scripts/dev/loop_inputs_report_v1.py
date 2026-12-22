"""Read-only report for step 0 of "playlists de loops por color": runs loop_inputs_v1 over every stored plan and writes
output/loop_inputs_v1/{inputs.json,report.md}. Reads data/harm_plans, data/harm_feature_cache and data/human_decisions;
writes ONLY under output/. A track whose chroma is not in the cache is listed, never computed (no audio is analysed)."""
from __future__ import annotations

import json
import pickle
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import harm_feature_cache_v1 as hfc  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402
import loop_inputs_v1 as li  # noqa: E402

PLANS = ROOT / "data" / "harm_plans"
OUT = ROOT / "output" / "loop_inputs_v1"


def load_cached_track(audio_sha256: str):
    path = hfc.cache_dir() / f"track_{hfc._key(hfc.track_key(audio_sha256))}.pkl"
    return pickle.loads(path.read_bytes()) if path.is_file() else None


def sections_state(content_id: str) -> dict:
    """complete = the 4 transitions are answered (marcado / no_existe) and none is waiting to be re-marked."""
    dec = hd.section_decisions(content_id)
    answered = {t: (d or {}).get("answer") for t, d in dec.items()}
    complete = all(a in hd.SECCION_ANSWERS for a in answered.values()) and hd.sections_to_remark(content_id) is None
    main = None
    b, m = dec.get("buildup_main"), dec.get("main_builddown")
    if b and m and b.get("answer") == "marcado" and m.get("answer") == "marcado":
        main = [float(b["seconds"]), float(m["seconds"])]
    return {"answers": answered, "complete": complete, "main": main}


def track_inputs(path: Path) -> dict | None:
    data = json.loads(path.read_text(encoding="utf-8"))
    plan, cid = data.get("plan"), data["content_id"]
    if not plan or plan.get("blocked") or not plan.get("rows"):
        return {"content_id": cid, "skipped": "sin plan usable" if not plan else "bloqueado/sin filas"}
    track = load_cached_track(data["fingerprints"]["audio_sha256"])
    if track is None:
        return {"content_id": cid, "skipped": "sin caché de armonía"}
    quads, mismatch = [], 0
    for r in plan["rows"]:
        bits = r["state_bits"]
        voice = bits[1] == "1"
        rec = li.quadrature_inputs(track, r["quadrature"], r["start_seconds"], r["end_seconds"], voice)
        stored = r.get("voice_arc", "0") if voice else bits[0]
        if stored != rec["digit"]:
            rec["differs_from_plan"] = {"plan": stored, "now": rec["digit"]}
            mismatch += 1
        quads.append(rec)
    return {"content_id": cid, "plan_computed_at": data.get("computed_at"), "sections": sections_state(cid), "quadratures": quads, "mismatch": mismatch}


def pct(n: int, d: int) -> str:
    return f"{100 * n / d:.1f} %" if d else "—"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    files = sorted(p for p in PLANS.glob("*.json") if ".bak" not in p.name)
    tracks = [t for t in (track_inputs(p) for p in files) if t is not None]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "inputs.json").write_text(json.dumps(tracks, ensure_ascii=False, default=str), encoding="utf-8")
    ok = [t for t in tracks if "quadratures" in t]
    skipped = Counter(t["skipped"] for t in tracks if "skipped" in t)
    kinds, causes, tie_far = Counter(), Counter(), 0
    voice_rel, voice_unrel = 0, 0
    no_doubt_green = 0
    for t in ok:
        for q in t["quadratures"]:
            kinds[q["kind"]] += 1
            if q["kind"] == "green" or (q["kind"] == "voice" and not q["reliable"]):
                causes[(q["kind"], q["cause"])] += 1
                tie_far += bool(q.get("tie_far"))
            if q["kind"] == "voice":
                voice_rel += q["reliable"]
                voice_unrel += not q["reliable"]
    total = sum(kinds.values())
    lines = ["# Entradas de las playlists de loops (paso 0, solo lectura)", "",
             f"Tracks con plan: {len(files)}. Calculados: {len(ok)}. Omitidos: {dict(skipped) or 'ninguno'}.",
             f"Cuadraturas: {total}. Con color {kinds['color']} ({pct(kinds['color'], total)}), verdes {kinds['green']} "
             f"({pct(kinds['green'], total)}), con voz {kinds['voice']} ({pct(kinds['voice'], total)}).", "",
             "## Causa de cada verde (y de cada voz sin arco confiable)", "",
             "| Tipo | Causa | Cuadraturas |", "|---|---|---|"]
    for (kind, cause), n in sorted(causes.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
        lines.append(f"| {kind} | {cause} | {n} |")
    lines += ["", f"Empates con dos arcos a distancia 2 o más: {tie_far}.",
              f"Voz con arco confiable debajo: {voice_rel}; sin arco confiable: {voice_unrel}.",
              f"Cuadraturas cuyo color recalculado difiere del guardado en el plan: {sum(t['mismatch'] for t in ok)} "
              f"(en {sum(1 for t in ok if t['mismatch'])} tracks).", ""]
    # Quality control: "sin armonía" inside the Main.
    complete = [t for t in ok if t["sections"]["complete"]]
    lines += ["## Control de calidad: «sin armonía» dentro del Main", "",
              f"Tracks con las 4 transiciones respondidas: {len(complete)}. Con el Main marcado (Build Up → Main y Main → "
              f"Build Down): {sum(1 for t in complete if t['sections']['main'])}.", ""]
    n_main = n_main_sin = 0
    sin_energy, color_energy = [], []
    for t in complete:
        main = t["sections"]["main"]
        if not main:
            continue
        for q in t["quadratures"]:
            if main[0] <= q["start_seconds"] < main[1]:
                n_main += 1
                e = q["energy"]["midhigh_per_s"]
                if q.get("cause") == li.SIN_ARMONIA:
                    n_main_sin += 1
                    sin_energy.append(e)
                elif q["kind"] == "color":
                    color_energy.append(e)
    if n_main:
        mean = lambda xs: sum(xs) / len(xs) if xs else float("nan")  # noqa: E731
        lines += [f"Cuadraturas dentro del Main: {n_main}. «Sin armonía real»: {n_main_sin} ({pct(n_main_sin, n_main)}).",
                  f"Energía media de la banda media/alta por segundo — sin armonía: {mean(sin_energy):.2f}; con color: "
                  f"{mean(color_energy):.2f}. Si la de «sin armonía» fuera parecida a la de color, habría pads suaves "
                  f"tapados por el bombo."]
    else:
        lines += ["No hay ningún track con el Main marcado: **el control de calidad con secciones no se puede medir todavía.**"]
    # Interim proxy so the number can be looked at before sections exist. Not a rule, not the real Main.
    mid_n = mid_sin = 0
    for t in ok:
        qs = t["quadratures"]
        lo, hi = len(qs) // 4, len(qs) - len(qs) // 4
        for q in qs[lo:hi]:
            mid_n += 1
            mid_sin += q.get("cause") == li.SIN_ARMONIA
    lines += ["", "Referencia provisoria (NO es el Main): la mitad central de cada track, por cantidad de cuadraturas. "
              f"{mid_n} cuadraturas, «sin armonía real»: {mid_sin} ({pct(mid_sin, mid_n)}).", ""]
    (OUT / "report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
