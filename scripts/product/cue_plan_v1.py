"""
Planificación de cues bajo el límite de Rekordbox, con manejo explícito del
caso irresoluble. Reemplaza a cue_budget.compress como punto de entrada
(reutiliza sus constantes y su distancia en el anillo).

Asimetría de la voz (la idea central):
  - Mostrar color donde HAY voz  -> prohibido (costo infinito). Es la dirección
    peligrosa: el DJ podría encimar otra voz.
  - Mostrar voz donde NO hay voz -> permitido SÓLO como "puente": un hueco
    instrumental corto (<= MAX_BRIDGE cuadraturas) ENTRE dos secciones de voz.
    Es la dirección conservadora: el DJ evita meter otra voz en un hueco que
    de todos modos es demasiado corto para hacerlo bien. Costo finito y
    reportado.

Garantías (test_cue_plan.py):
  C1. Nunca se muestra un color sobre una cuadratura con voz.
  C2. La voz sólo se extiende sobre huecos instrumentales encerrados entre dos
      voces y de largo <= MAX_BRIDGE; nunca hacia el inicio/final del tema.
  C3. Nunca se oculta un cambio de >= 2 pasos en el anillo (tope de error).
  C4. Nunca lanza excepción: si no hay solución en K cues devuelve
      status='irresoluble', el mínimo de cues necesario y sugerencias
      ordenadas para la revisión manual.
  C5. Si las secciones naturales entran en K, la salida es exacta (sin pérdida).
  C6. Todo lo ocultado o extendido sale en `hidden` (nada silencioso).
"""
from math import inf
from cue_budget_v1 import (NEUTRAL, VOICE, DIST_COST, NEUTRAL_OVER_COLOR,
                        COLOR_OVER_NEUTRAL, ring_dist, natural_sections)

VOICE_BRIDGE = 5.0     # por cuadratura: más caro que ocultar 2 pasos, menos que un opuesto
MAX_BRIDGE = 2         # cuadraturas (≈ 32 s): hueco demasiado corto para meter otra voz
K_DEFAULT = 10


def _cost(shown, true, cap=True):
    if shown == true:
        return 0.0
    if true == VOICE:
        return inf                                        # C1
    if shown == VOICE:
        return VOICE_BRIDGE                               # C2 (se valida aparte)
    if true == NEUTRAL:
        return COLOR_OVER_NEUTRAL
    if shown == NEUTRAL:
        return NEUTRAL_OVER_COLOR
    d = ring_dist(shown, true)
    return inf if (cap and d >= 2) else DIST_COST[d]      # C3


def _bridge_ok(seq, i, j, max_bridge, approved=()):
    """Mostrar seq[i:j] como VOZ: debe empezar y terminar en voz, y cada racha
    instrumental interna debe medir <= max_bridge o ser un hueco que el DJ
    aprobó explícitamente (approved: [(inicio, fin_excl)])."""
    if seq[i] != VOICE or seq[j - 1] != VOICE:
        return False
    t = i
    while t < j:
        if seq[t] == VOICE:
            t += 1
            continue
        u = t
        while u < j and seq[u] != VOICE:
            u += 1
        if u - t > max_bridge and (t, u) not in set(approved):
            return False
        t = u
    return True


def _segment_costs(seq, w, cap, max_bridge, approved=(), forced_cuts=()):
    """``forced_cuts``: indices where a NEW section must start (2026-11-11, Secciones de energía) - a
    segment [i, j) that would merge straight through one of them (i < b < j) is forbidden outright (cost
    stays inf), never just discouraged by price. A cut exactly at i or j (the segment starts or ends there)
    is fine - that is precisely what "must start a new section here" means."""
    n = len(seq)
    forced = {b for b in forced_cuts if 0 < b < n}
    seg = [[(inf, None)] * (n + 1) for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n + 1):
            if any(i < b < j for b in forced):
                continue
            best = (inf, None)
            for lab in set(seq[i:j]):                     # nunca se inventa una etiqueta
                if lab == VOICE and not _bridge_ok(seq, i, j, max_bridge, approved):
                    continue
                c = sum(w[t] * _cost(lab, seq[t], cap) for t in range(i, j))
                if c < best[0]:
                    best = (c, lab)
            seg[i][j] = best
    return seg


def _apply_forced_splits(sections, forced_cuts):
    """Re-splits any natural section that straddles a forced cut into two (same label on both halves - a
    forced cut never implies or requires a color change, that's the whole point: an unambiguous "section
    start" cue even where the armonic color doesn't change). Idempotent and order-preserving."""
    forced = sorted({b for b in forced_cuts if b is not None})
    out = []
    for i, j, lab in sections:
        start = i
        for b in forced:
            if start < b < j:
                out.append((start, b, lab))
                start = b
        out.append((start, j, lab))
    return out


def _dp(seq, seg, kmax):
    n = len(seq)
    dp = [[inf] * (n + 1) for _ in range(kmax + 1)]
    back = [[None] * (n + 1) for _ in range(kmax + 1)]
    dp[0][0] = 0.0
    for k in range(1, kmax + 1):
        for j in range(1, n + 1):
            for i in range(k - 1, j):
                c = dp[k - 1][i] + seg[i][j][0]
                if c < dp[k][j]:
                    dp[k][j], back[k][j] = c, i
    return dp, back


def _trace(seq, seg, back, k):
    out, j = [], len(seq)
    for kk in range(k, 0, -1):
        i = back[kk][j]
        out.append((i, j, seg[i][j][1]))
        j = i
    out.reverse()
    merged = []
    for s in out:
        if merged and merged[-1][2] == s[2]:
            merged[-1] = (merged[-1][0], s[1], s[2])
        else:
            merged.append(s)
    return merged


def _hidden(seq, sections):
    rep = []
    for i, j, lab in sections:
        for t in range(i, j):
            if seq[t] != lab:
                kind = ("voz_extendida" if lab == VOICE else
                        "neutro" if NEUTRAL in (lab, seq[t]) else
                        f"{ring_dist(lab, seq[t])}_paso")
                rep.append({"cuadratura": t, "real": seq[t], "mostrado": lab, "tipo": kind})
    return rep


def _gaps_between_voice(seq):
    """Huecos instrumentales encerrados entre dos voces: (inicio, fin_excl)."""
    gaps, t, n = [], 0, len(seq)
    while t < n:
        if seq[t] != VOICE and t > 0 and seq[t - 1] == VOICE:
            u = t
            while u < n and seq[u] != VOICE:
                u += 1
            if u < n:
                gaps.append((t, u))
            t = u
        else:
            t += 1
    return gaps


def plan_cues(seq, K=K_DEFAULT, weights=None, cap=True, max_bridge=MAX_BRIDGE,
              approved_gaps=(), forced_cuts=()):
    """approved_gaps: huecos [(inicio, fin_excl)] que el DJ aprobó unir en la
    revisión manual. Se pasan en la siguiente corrida; nada más cambia.

    forced_cuts (2026-11-11, Secciones de energía): índices donde SIEMPRE debe empezar una sección nueva
    (los límites de sección que mate marcó), sin importar si el color armónico cambia ahí o no - nunca se
    los descarta en silencio: si ni siquiera entran en el cálculo exacto (C5) ni en la compresión dentro de
    K, el resultado sigue siendo 'irresoluble' (nunca una excepción, nunca una sección perdida sin avisar)."""
    n = len(seq)
    w = weights or [1.0] * n
    nat = _apply_forced_splits(natural_sections(seq), forced_cuts)
    if len(nat) <= K:                                                     # C5
        return {"status": "exacto", "sections": nat, "cost": 0.0, "hidden": []}

    seg = _segment_costs(seq, w, cap, max_bridge, approved_gaps, forced_cuts)
    dp, back = _dp(seq, seg, min(n, max(K, len(nat))))
    feasible = [k for k in range(1, len(dp)) if dp[k][n] < inf]
    if feasible and min(feasible) <= K:
        k = min((k for k in feasible if k <= K), key=lambda k: (dp[k][n], k))
        secs = _trace(seq, seg, back, k)
        h = _hidden(seq, secs)
        return {"status": "comprimido", "sections": secs, "cost": dp[k][n], "hidden": h,
                "voz_extendida": sorted({x["cuadratura"] for x in h if x["tipo"] == "voz_extendida"})}

    # ---------------- C4: irresoluble ----------------
    min_k = min(feasible) if feasible else None
    gaps = _gaps_between_voice(seq)
    long_gaps = [g for g in gaps if g[1] - g[0] > max_bridge and g not in set(approved_gaps)]
    need = (min_k - K) if min_k else None
    sugerencias = []
    for g in sorted(long_gaps, key=lambda g: (g[1] - g[0], g[0])):    # más cortos primero
        inner = len(natural_sections(seq[g[0]:g[1]]))
        sugerencias.append({"accion": "unir_voz", "gap": g, "desde": g[0], "hasta": g[1] - 1,
                            "cuadraturas": g[1] - g[0], "ahorra_cues": inner + 1})
    # cuántas hacen falta como mínimo (tomando las que más ahorran)
    ahorros = sorted((s["ahorra_cues"] for s in sugerencias), reverse=True)
    minimo, acum = None, 0
    if need:
        for k, a in enumerate(ahorros, 1):
            acum += a
            if acum >= need:
                minimo = k
                break
    return {"status": "irresoluble", "min_cues": min_k, "limite": K,
            "faltan": need, "sugerencias": sugerencias, "minimo_a_unir": minimo,
            "secciones_voz": sum(1 for s in nat if s[2] == VOICE)}


def message(plan, seconds_per_cuadratura=16):
    """Texto para Review en el caso irresoluble."""
    if plan["status"] != "irresoluble":
        return ""
    t = lambda q: f"{int(q * seconds_per_cuadratura) // 60}:{int(q * seconds_per_cuadratura) % 60:02d}"
    m = plan["minimo_a_unir"]
    lines = [f"Este tema necesita al menos {plan['min_cues']} cues para mostrar sus "
             f"{plan['secciones_voz']} entradas de voz; Rekordbox admite {plan['limite']} "
             f"(faltan {plan['faltan']}).",
             f"Elegí al menos {m} hueco{'s' if m != 1 else ''} instrumental{'es' if m != 1 else ''} "
             "para mostrar la voz de corrido (de más corto a más largo):"]
    for s in plan["sugerencias"]:
        lines.append(f"  • {t(s['desde'])}–{t(s['hasta'] + 1)}: hueco de "
                     f"{s['cuadraturas']} cuadraturas, ahorra {s['ahorra_cues']} cues")
    lines.append("Ninguna voz queda oculta: sólo se marca como voz un tramo instrumental "
                 "entre dos voces.")
    return "\n".join(lines)
