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
    written = hw._cues_from_projected(projected)
    out = []
    for i, (p, w) in enumerate(zip(projected, written)):
        idx, bar, pulse, offset = _bar_pulse(loc, w["in_ms"])
        out.append({
            "index": i, "cue": w["comment"], "state_bits": p["state_bits"], "color_label": p.get("color") or _LABEL_BY_BITS.get(p["state_bits"]),
            "color": w["color"], "analyzer_ms": w["in_ms"], "ms": w["in_ms"], "simple_ms": w["in_ms"], "beat_in_bar": pulse,
            "shift_beats": 0, "offset_ms": offset, "bar": bar, "pulse": pulse,
            "absolutePulse": None if idx is None else idx + 1, "quadrature": p.get("quadrature"), "state_scheme": p.get("state_scheme") or "HARM",
            "analyzer_bar": bar, "analyzer_pulse": pulse,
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


def build_panel(*, content_id: str, plan: dict | None, grid: list[dict] | None, live_cues: list[dict], write_report: dict | None,
                include_quadratures: bool = False) -> dict:
    """The panel fields for ONE track. ``plan`` None (no vigente plan) gives the same keys with empty values, so the
    frontend never meets a missing field. ``live_cues`` = rekordbox_adapter_v1 ``get_memory_cues()``'s own shape."""
    from rekordbox_adapter_v1 import is_pha_cue  # imported lazily: it pulls pyrekordbox-adjacent modules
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
        "manualCues": sum(1 for c in live_cues if not is_pha_cue(c.get("comment"))),
        "quadratures": None,
        "quadratureInfo": None,
    }
    if include_quadratures:
        rows = _quadratures(plan, loc) if plan and not plan.get("blocked") else []
        panel["quadratures"] = rows
        panel["quadratureInfo"] = ({"contentId": str(content_id), "scheme": "HVR",
                                    "palette": [{"bits": b, "colorLabel": _LABEL_BY_BITS[b]} for b in sorted(_LABEL_BY_BITS)],
                                    "kinds": [None, None, None]} if rows else None)
    return panel
