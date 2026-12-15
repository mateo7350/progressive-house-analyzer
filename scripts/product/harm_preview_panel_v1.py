"""The ONE place a HARM plan is serialized into the shape Review's "Corregir cues" panel draws (quality gate,
2026-11-13). Everything the panel reads that is NOT part of the track's own entry (``harm_review_v1.track_entry``) comes
from here: ``after``/``proposal`` (the cues the plan would write), ``currentInRekordbox`` (what Rekordbox holds now),
``grid`` (the real PQTZ beats), ``afterStatus``/``afterReasons`` (the write dry-run, verbatim), the "first audible"
anchor, and - only when the editor asks - the quadrature blocks.

Rules this module keeps:

* ``afterStatus`` is NEVER a second opinion: it is a pure relabeling of ``harm_write_v1.dry_run()``'s own status -
  the same report ``cmd_write``'s real path plans from. 'OK' ONLY for WOULD_WRITE. NOOP_ALREADY_CURRENT -> 'NOOP'
  ("ya está al día"). Every REVIEW_* / PENDIENTE_* status passes through unchanged and is therefore NOT 'OK', with
  its reasons.
* ``after`` is exactly ``harm_write_v1._cues_from_projected(plan["projected_cues"])`` - the cues the writer would
  insert - enriched with bar/pulse from the real grid, never recomputed.
* Fields with no meaning in the HARM model are an explicit ``None`` / empty value, never invented:
  ``analyzerBeat1`` (a concept of the old analyzer - always None), ``phases`` ({} - the bar/phrase phase is decided by
  UNIFIED_PHASE, not by picking a pulse), ``vocalBefore`` (None).
* ``bar1Ms`` and the bar/pulse labels come from the real grid (``bar_positions.Locator``), never a fixed bar length.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for _p in (ROOT / "scripts" / "rekordbox_writers", ROOT / "src", ROOT / "scripts" / "product"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import harm_write_v1 as hw  # noqa: E402
import rekordbox_memorycue_colors as mc  # noqa: E402
from bar_positions import Locator  # noqa: E402

_LABEL_BY_BITS: dict[str, str] = {}
for _bits, _val in mc.HARMONIC_COMPAT_STATE_COLOR_BY_BITS.items():
    for _label, _v in mc.MEMORY_CUE_COLOR_BY_LABEL.items():
        if _v == _val:
            _LABEL_BY_BITS[_bits] = _label
            break

STATUS_NOOP = "NOOP"


def after_status(write_report: dict | None) -> tuple[str, list[str]]:
    """(afterStatus, afterReasons) from the write dry-run report - a relabeling, never a re-decision."""
    if not write_report:
        return "PENDIENTE_DE_ANALISIS", ["No hay vista previa de escritura para este track."]
    status = write_report.get("status")
    reasons = [str(r) for r in write_report.get("reasons") or []]
    if status == "WOULD_WRITE":
        return "OK", reasons
    if status == "NOOP_ALREADY_CURRENT":
        return STATUS_NOOP, ["Ya está al día: Rekordbox ya tiene exactamente estos cues."]
    return str(status or "PENDIENTE_DE_ANALISIS"), reasons or ["Este track no se puede escribir todavía."]


def _bar_pulse(loc: Locator, ms: float) -> tuple[int | None, int | None, int | None, float | None]:
    """(nearest grid index, bar, pulse, offset_ms) of a time on the real grid; all None for an empty grid."""
    idx = loc.nearest_index(ms)
    if idx is None:
        return None, None, None, None
    return idx, loc.bar[idx], loc.bib[idx], float(ms - loc.times[idx])


def _after_cues(plan: dict, loc: Locator) -> list[dict]:
    projected = plan.get("projected_cues") or []
    written = hw._cues_from_projected(projected, plan.get("rows"))
    out = []
    for i, (p, w) in enumerate(zip(projected, written)):
        idx, bar, pulse, offset = _bar_pulse(loc, w["in_ms"])
        out.append({
            "index": i, "cue": w["comment"], "state_bits": p["state_bits"], "color_label": p.get("color") or _LABEL_BY_BITS.get(p["state_bits"]),
            "color": w["color"], "analyzer_ms": w["in_ms"], "ms": w["in_ms"], "simple_ms": w["in_ms"], "beat_in_bar": pulse,
            "shift_beats": 0, "offset_ms": offset, "bar": bar, "pulse": pulse,
            "absolutePulse": None if idx is None else idx + 1, "quadrature": p.get("quadrature"), "state_scheme": p.get("state_scheme") or "HARM",
            "analyzer_bar": bar, "analyzer_pulse": pulse, "first": bool(p.get("is_first_section")),
        })
    return out


def _current_cues(live_cues: list[dict], loc: Locator) -> list[dict]:
    out = []
    for c in sorted(live_cues, key=lambda c: c["in_ms"]):
        _idx, bar, pulse, _off = _bar_pulse(loc, c["in_ms"])
        out.append({"ms": c["in_ms"], "color": c["color"], "comment": c.get("comment") or "", "bar": bar, "pulse": pulse})
    return out


def _quadratures(plan: dict, loc: Locator) -> list[dict]:
    out = []
    for row in plan.get("rows") or []:
        s_ms, e_ms = round(float(row["start_seconds"]) * 1000), round(float(row["end_seconds"]) * 1000)
        s_idx, e_idx = loc.nearest_index(s_ms), loc.nearest_index(e_ms)
        out.append({"quadrature": row["quadrature"], "startMs": s_ms, "endMs": e_ms,
                    "absolutePulse": (s_idx or 0) + 1, "endPulse": (e_idx or 0) + 1, "stateBits": row["state_bits"],
                    "colorLabel": _LABEL_BY_BITS.get(row["state_bits"]), "analyzerStartMs": s_ms, "analyzerEndMs": e_ms})
    return out


SECTION_NAMES = ("Intro", "Build Up", "Main", "Build Down", "Outro")
SECTION_TRANSITION_LABEL = {"intro_buildup": "Intro → Build Up", "buildup_main": "Build Up → Main",
                            "main_builddown": "Main → Build Down", "builddown_outro": "Build Down → Outro"}


def _bar_of(loc, ms: float):
    i = loc.nearest_index(round(ms))
    return None if i is None else int(loc.bar[i])


def _sections_panel(content_id: str, plan: dict | None, loc, decisions_dir=None) -> dict:
    """The 4 transitions between the 5 energy sections as a person last answered them, with the bar-1 the plan
    puts each one on, and the order check the plan already did."""
    import human_decisions_v1 as hd
    decided = hd.section_decisions(str(content_id), decisions_dir)
    sp = (plan or {}).get("section_plan") or {}
    snapped = {b["tipo"]: b for b in sp.get("boundaries") or []}
    slots = []
    for tipo in hd.SECCION_TIPOS:
        d, s = decided.get(tipo), snapped.get(tipo)
        slot = {"tipo": tipo, "label": SECTION_TRANSITION_LABEL[tipo], "status": "sin_marcar",
                "ms": None, "bar": None, "snappedMs": None, "snappedBar": None}
        if d is not None and d["answer"] == "no_existe":
            slot["status"] = "no_existe"
        elif d is not None:
            slot.update(status="marcado", ms=round(float(d["seconds"]) * 1000), bar=_bar_of(loc, float(d["seconds"]) * 1000))
            if s is not None and s.get("bar_seconds") is not None:  # a plan from before bar-1 snapping has none
                sm = float(s["bar_seconds"]) * 1000
                slot.update(snappedMs=round(sm), snappedBar=_bar_of(loc, sm))
        slots.append(slot)
    return {"slots": slots, "names": list(SECTION_NAMES), "orderConflict": bool(sp.get("order_conflict")),
            "complete": all(s["status"] != "sin_marcar" for s in slots)}


def _pha_decided(plan: dict | None, loc) -> list[dict]:
    """"Qué decidió PHA por su cuenta": informational notes, never questions and never a counter. One entry per thing the
    plan did that overrode, replaced or hid something - each with the reason in plain Spanish."""
    import human_decisions_v1 as hd
    p = plan or {}
    out: list[dict] = []
    for r in p.get("human_vocal_replaced") or []:
        spans = ", ".join(f"{_mmss(a['start'])}–{_mmss(a['end'])}" for e in [r] for a in e.get("answers") or [])
        reason = str(r.get("reason") or "criterio anterior a la definición oficial").rstrip(". ")
        out.append({"kind": "voz_reemplazada", "text": f"Una respuesta de voz tuya{f' ({spans})' if spans else ''} se reemplazó por el detector: "
                    f"desde el 7/12 «voz» tiene una definición oficial (algo cantado que chocaría con otra vocal; los recortes cortos no cuentan) "
                    f"y esa respuesta no la cumplía ({reason})."})
    replaced = list(p.get("human_cue_replaced") or [])
    if not replaced:  # a plan stored before 2026-12-09 only lists them among its conflicts
        replaced = [c for c in p.get("human_cue_decision_conflicts") or [] if c.get("kind") != "delete_overridden"]
    for r in replaced:
        # by KIND, never the reason stored in an older plan: those carried the previous (wrong) wording
        out.append({"kind": "cue_reemplazado", "text": hd.CUE_REPLACED_REASON.get(r.get("kind"), "Un cue fijado a mano se reemplazó: HARM no admite cues fijados a mano.")})
    for r in p.get("human_phase_replaced") or []:
        out.append({"kind": "fase_reemplazada", "text": str(r.get("reason") or "Una respuesta tuya sobre el compás o la frase ya no aplicaba y se reemplazó.")})
    for r in p.get("human_cue_deletes_kept") or []:
        out.append({"kind": "borrado_mantenido", "text": f"Mantuvimos tu borrado: no hay cue cerca de {_mmss(r['human_time'])}."})
    for dis in (p.get("section_phrase_vote") or {}).get("dissenters") or []:
        # the odd mark is never moved: it is shown so mate can see which one disagrees with the other marks
        n = int(dis.get("bars_from_phrase_start") or 0)
        out.append({"kind": "marca_seccion_discrepa", "text": f"La marca «{SECTION_TRANSITION_LABEL.get(dis.get('tipo'), 'sección')}» ({_mmss(dis['seconds'])}) "
                    f"está a {n} {'compás' if n == 1 else 'compases'} de un inicio de frase, según las otras marcas. No la movimos."})
    ties = (p.get("harm_review_flags") or {}).get("nonadjacent_tie") or []
    if ties:
        when = ", ".join(_mmss(w["start_seconds"]) for w in ties[:6]) + (" …" if len(ties) > 6 else "")
        out.append({"kind": "empate_lejano", "text": f"En {len(ties)} {'bloque' if len(ties) == 1 else 'bloques'} ({when}) el análisis "
                    "no pudo decidir entre dos colores lejanos: quedaron en Neutro. No hace falta que respondas nada."})
    if p.get("harm_compressed"):
        bits = [str(r.get("state_bits")) for r in p.get("rows") or [] if isinstance(r, dict) and r.get("state_bits") is not None]
        changes = sum(1 for a, b in zip(bits, bits[1:]) if a != b) + 1 if bits else None
        kept = len(p.get("projected_cues") or [])
        how = (f"El tema tenía {changes} cambios de color y Rekordbox admite 10 cues: se ocultaron los más chicos (quedaron {kept}). "
               if changes else "El tema pasaba de 10 cues: se ocultaron cambios de color chicos. ")
        out.append({"kind": "compresion", "text": how + "La voz y los límites de sección no se tocaron. Esto lo resolvió PHA solo: no hay nada que responder."})
    return out


def _deleted_cues(content_id: str, decisions_dir=None) -> list[dict]:
    """The deletes that apply now - read from the decisions, not from the plan, so "Devolver" is there even before a recalculation."""
    import human_decisions_v1 as hd
    out = []
    for d in hd.cue_deletes(str(content_id), decisions_dir):
        bits = d.get("state_bits")
        out.append({"decisionId": d["decision_id"], "ms": round(float(d["seconds"]) * 1000),
                    "colorLabel": _LABEL_BY_BITS.get(bits) if bits else None})
    return sorted(out, key=lambda c: c["ms"])


def _migrated_cue_notes(content_id: str, decisions_dir=None) -> list[dict]:
    """The cue positions the 2/11 migration stored are wrong (it looked the cue number up in another list): never applied,
    and said on the track, never dropped in silence."""
    import human_decisions_v1 as hd
    n = sum(1 for d in hd.load(str(content_id), decisions_dir, include_revoked=True)
            if d["kind"] == "cue" and d.get("source") == "review_decisions_migration_v1")
    out = []
    if n:
        what = "una posición" if n == 1 else f"{n} posiciones"
        out.append({"kind": "migracion_anulada", "text": f"Anulada: migración con posición errónea ({what} de tus ediciones de cues en «Para revisar»). No se usa."})
    marker = hd.pending_listen(str(content_id), decisions_dir)
    if marker:
        k = int(marker.get("n_deletes") or 1)
        out.append({"kind": "revisar_escuchando", "text": f"Tenés {'un borrado' if k == 1 else f'{k} borrados'} de cue en «Para revisar» que no se "
                    f"{'puede' if k == 1 else 'pueden'} ubicar: revisá este tema escuchando."})
    return out


def _mmss(seconds: float) -> str:
    s = int(round(float(seconds)))
    return f"{s // 60}:{s % 60:02d}"


def build_panel(*, content_id: str, plan: dict | None, grid: list[dict] | None, live_cues: list[dict], write_report: dict | None,
                include_quadratures: bool = False, decisions_dir=None, written_cues: list[dict] | None = None) -> dict:
    """The panel fields for ONE track. ``plan`` None (no vigente plan) gives the same keys with empty values, so the
    frontend never meets a missing field. ``live_cues`` = rekordbox_adapter_v1 ``get_memory_cues()``'s own shape;
    ``written_cues`` = the track's write snapshot "cues", which decides which of them are PHA's."""
    from pha_cue_identity_v1 import cues_de_pha
    loc = Locator(grid or [])
    status, reasons = after_status(write_report)
    after = _after_cues(plan, loc) if plan and not plan.get("blocked") else []
    beats = sorted(((int(b["time_ms"]), int(b["beat_in_bar"])) for b in grid or []))
    bar1 = next((ms for ms, bib in beats if bib == 1), None)
    first_audible = None
    up = (plan or {}).get("unified_phase") or {}
    origin = up.get("origin")
    if isinstance(origin, int) and 0 <= origin < len(loc.times):
        first_audible = {"ms": loc.times[origin], "bar": loc.bar[origin], "pulse": loc.bib[origin], "offset_ms": 0}
    panel = {
        "after": after,
        "proposal": [dict(c) for c in after],
        "afterStatus": status,
        "afterReasons": reasons,
        "afterWarnings": [],
        "currentInRekordbox": _current_cues(live_cues, loc),
        "vocalBefore": None,
        "phases": {},
        "firstAudible": first_audible,
        "analyzerBeat1": None,
        "bar1Ms": bar1,
        "grid": [[ms, bib] for ms, bib in beats],
        "firstAudibleMs": None if first_audible is None else first_audible["ms"],
        "manualCues": len(live_cues) - len(cues_de_pha(live_cues, written_cues)),
        "quadratures": None,
        "quadratureInfo": None,
    }
    panel["sections"] = _sections_panel(content_id, plan, loc, decisions_dir)
    panel["phaDecided"] = _pha_decided(plan, loc) + _migrated_cue_notes(content_id, decisions_dir)
    panel["deletedCues"] = _deleted_cues(content_id, decisions_dir)
    if include_quadratures:
        rows = _quadratures(plan, loc) if plan and not plan.get("blocked") else []
        panel["quadratures"] = rows
        panel["quadratureInfo"] = ({"contentId": str(content_id), "scheme": "HVR",
                                    "palette": [{"bits": b, "colorLabel": _LABEL_BY_BITS[b]} for b in sorted(_LABEL_BY_BITS)],
                                    "kinds": [None, None, None]} if rows else None)
    return panel
