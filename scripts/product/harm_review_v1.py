"""harm_review_v1 (2026-11-02, Paso a): the NEW listing/preview/write logic for review_api.py's screen -
HARM is the only scheme the app computes (2026-11-02 user decision, replacing H/V/R AND M/V/R). Reads
harm_plan_store_v1 (populated by Bloque D) + rekordbox_adapter_v1 (B6) + harm_write_v1 (B7) + compute_flags
(review_flags.py - unchanged, already HARM-compatible: every H/V/R/M/V/R-specific flag block there is
already gated "and not is_harm", so a build_harm_plan-sourced plan - always is_harm=True - never trips
them).

A track with no valid HARM plan is PENDIENTE_DE_REANALISIS (or FALLO with its own stored reason) - it is
never served from an old scheme, and the screen never breaks for it: it shows a status, not an error.

This module imports NOTHING from the old path (decide_track, inspect_track, evaluate_phrase_rule,
snap_cues_to_downbeat, _canonical_shift, track_plan_v1._fallback/resolve_cue_positions, vq.apply_to_plan) -
see tests/test_no_old_phrase_paths_v1.py, extended this round to cover review_api.py and this module too.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))

import harm_plan_store_v1 as hps  # noqa: E402
import harm_write_v1 as hw  # noqa: E402
import rekordbox_adapter_v1 as ra  # noqa: E402
import track_fingerprint_v1 as tf  # noqa: E402
from review_flags import compute_flags, summarize  # noqa: E402


def known_tracks(sync_module, forgotten_keys: set[str], dedupe_by_path) -> list[dict]:
    """Every track this app knows about, regardless of scheme or HARM status - content_id/track/path/
    source only, no cues, no scheme-specific reconstruction (that machinery - vq.apply_to_plan(),
    _with_rhythm_rule() - is the OLD path, not used here). ``sync_module``/``dedupe_by_path`` are passed in
    so this stays testable without importing rekordbox_sync/review_api at module load time."""
    plans = sync_module.plans_from_old_library_all() + sync_module.plans_from_dev_projection()
    if sync_module.NEW_LIBRARY.is_dir():
        plans += sync_module.plans_from_new_library()
    plans = dedupe_by_path(plans)
    return [{"content_id": p.get("content_id"), "track": p.get("track"), "path": p.get("path"),
            "source": p.get("source")} for p in plans if _key_for(p) not in forgotten_keys]


def _key_for(plan: dict) -> str:
    return str(plan.get("content_id") or f"pha_{plan.get('track_id')}")


def _fingerprints_for(content_id: str, audio_path: str, grid: list[dict] | None,
                      decisions_dir: Path | None = None, code_root: Path | None = None) -> dict | None:
    if not grid or not audio_path or not Path(audio_path).is_file():
        return None
    return tf.compute_fingerprints(content_id, audio_path, grid, decisions_dir, code_root)


def track_entry(content_id: str, track_name: str, audio_path: str, grid: list[dict] | None,
                adapter, store_dir: Path | None = None, decisions_dir: Path | None = None,
                snapshot_dir: Path | None = None) -> dict:
    """The new, HARM-only per-track listing entry - replaces entry(plan, inspect_track(...)) for the new
    route. in_rekordbox is read from the adapter (B6) directly - a track the adapter can't find any cues
    for could still be "in Rekordbox" with zero PHA cues yet, so this checks grid presence, not cues."""
    fp = _fingerprints_for(content_id, audio_path, grid, decisions_dir)
    st = hps.status(content_id, fp, store_dir)
    entry = {"contentId": content_id, "name": track_name, "path": audio_path, "hasGrid": bool(grid),
             "status": st["status"], "statusDetail": st.get("detail"), "flags": [], "eligible": False,
             "eligibilityReason": None, "manualEdit": False}
    if st["status"] != hps.VIGENTE:
        entry["eligibilityReason"] = {
            hps.PENDIENTE: "Pendiente de reanálisis - todavía no tiene un plan HARM calculado.",
            hps.DESACTUALIZADO: f"Plan desactualizado ({st.get('detail')}) - hace falta recalcular.",
            hps.FALLO: f"El análisis falló: {st.get('detail')}",
            # 2026-11-04 (Bloque D point 1b): compás sin resolver is a real, valid disagreement between
            # evidence sources - never a system error - and it needs a real Review question, not a flag.
            hps.BLOQUEADO: f"Compás sin resolver: {st.get('detail')} (necesita tu respuesta en Review).",
        }[st["status"]]
        if st["status"] == hps.BLOQUEADO:
            entry["blockedInfo"] = st.get("blocked_info")
        return entry
    plan = st["plan"]
    cue_plan = {"cues": plan["projected_cues"], "unified_phase": plan.get("unified_phase"),
               "harm_review_flags": plan.get("harm_review_flags"), "harm_compressed": plan.get("harm_compressed")}
    flags = compute_flags(cue_plan, grid, in_rekordbox=True)
    summary = summarize(flags)
    # 2026-11-10 (point 4): never the plain detect_manual_edit() here - "no_snapshot_yet" is not a
    # verified "no manual edit" (see rekordbox_adapter_v1.detect_manual_edit_with_bootstrap()'s own
    # docstring, found via a real case this round: Four Candles).
    manual_edit = ra.detect_manual_edit_with_bootstrap(content_id, adapter, directory=snapshot_dir)
    entry.update({"flags": flags, "summary": summary, "manualEdit": manual_edit["manual_edit"],
                 "eligible": summary["auto_eligible"] and not manual_edit["manual_edit"],
                 "eligibilityReason": ("Edición manual detectada en Rekordbox desde la última escritura - "
                                       "revisá antes de escribir." if manual_edit["manual_edit"]
                                       else (None if summary["auto_eligible"] else "Tiene dudas: revisalas."))})
    return entry


def preview(content_id: str, track_name: str, audio_path: str, grid: list[dict] | None, adapter,
           store_dir: Path | None = None, decisions_dir: Path | None = None,
           snapshot_dir: Path | None = None) -> dict:
    """The SAME dry_run() report cmd_write would use - never a parallel simulation. Returns the entry plus
    the harm_write_v1.dry_run() report under "write_preview"."""
    entry = track_entry(content_id, track_name, audio_path, grid, adapter, store_dir, decisions_dir, snapshot_dir)
    if entry["status"] != hps.VIGENTE:
        entry["writePreview"] = {"status": "PENDIENTE_DE_ANALISIS", "reasons": [entry["eligibilityReason"]]}
        return entry
    plan = hps.load(content_id, store_dir)["plan"]
    live_cues = adapter.get_memory_cues(content_id)
    manual_edit = ra.detect_manual_edit_with_bootstrap(content_id, adapter, directory=snapshot_dir)
    grid_seconds = sorted(b["time_ms"] / 1000.0 for b in (grid or []))
    entry["writePreview"] = hw.dry_run(content_id, plan, live_cues, grid_seconds, manual_edit=manual_edit)
    return entry


def write(content_ids: list[str], store_dir: Path | None = None, decisions_dir: Path | None = None,
         snapshot_dir: Path | None = None, adapter=None) -> dict:
    """Writes EXCLUSIVELY through harm_write_v1 (B7) - only VIGENTE HARM plans. Still dry-run only this
    round (real_run() is not called here yet - see harm_write_v1's own module docstring): reports what
    would happen for each content_id, same as preview()'s own "writePreview", so there is nothing a real
    write path computes that the screen hasn't already shown."""
    adapter = adapter or ra.RealRekordboxAdapter()
    results = {}
    for content_id in content_ids:
        st = hps.load(content_id, store_dir)
        if st is None or st.get("plan") is None:
            results[content_id] = {"status": "PENDIENTE_DE_ANALISIS", "reasons": ["sin plan HARM vigente"]}
            continue
        plan = st["plan"]
        live_cues = adapter.get_memory_cues(content_id)
        manual_edit = ra.detect_manual_edit_with_bootstrap(content_id, adapter, directory=snapshot_dir)
        results[content_id] = hw.dry_run(content_id, plan, live_cues, [], manual_edit=manual_edit)
    return results
