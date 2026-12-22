"""harm_plan_store_v1 (2026-11-02, Bloque D's landing spot / review_api <-> B7 wiring): one store of cached
build_harm_plan() outputs, keyed by content_id, each saved together with the track_fingerprint_v1
fingerprints it was computed against. Bloque D's real job is to POPULATE this for the real library by
running build_harm_plan() from real audio - this module only defines the store and how a caller checks a
stored plan's status against TODAY's fingerprints. It is empty until Bloque D runs, which is itself the
point: review_api.py's new routes read this store, never decide anything about staleness on their own.

HARM is now the only scheme the app computes (2026-11-02 user decision): H/V/R and M/V/R are not
recomputed, not migrated - a track with no HARM plan here is "pendiente_de_reanalisis" (or "fallo" with a
reason), never silently served from an old scheme.
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "product"))
import track_fingerprint_v1 as tf  # noqa: E402
from pha_data_paths_v1 import HARM_PLAN_STORE_DIR as DEFAULT_STORE_DIR  # noqa: E402
from plan_texts_v1 import PTXT  # noqa: E402

VIGENTE = "vigente"
DESACTUALIZADO = "desactualizado"
PENDIENTE = "pendiente_de_reanalisis"
FALLO = "fallo"
BLOQUEADO = "bloqueado"  # 2026-11-04 (Bloque D point 1b): a real, valid resolver outcome (compás
# "insuficiente"/"conflicto" - anchors disagreeing, or one anchor against Rekordbox's own grid) is NOT a
# system error; it is a genuine question for the user to answer in Review (listen and pick a candidate, or
# fix the grid in Rekordbox directly). FALLO is reserved exclusively for something actually broken in the
# code/pipeline (an unexpected exception, data that cannot be read at all) - never for a legitimate
# disagreement between evidence sources.
NO_IMPORTADO = "no_importado_a_rekordbox"  # a track with no real content_id at all - it is not "waiting
# its turn to be reanalyzed" (PENDIENTE), it simply has not been imported into Rekordbox yet; the action
# the user needs is "importalo y analizalo en Rekordbox", never a Review question and never a reanálisis.


def store_dir(override: Path | None = None) -> Path:
    d = override or DEFAULT_STORE_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def _path(content_id: str, directory: Path | None = None) -> Path:
    return store_dir(directory) / f"{content_id}.json"


def _write(content_id: str, doc: dict, directory: Path | None) -> None:
    path = _path(content_id, directory)
    if path.is_file():
        backup = path.with_name(f"{path.stem}.{datetime.now():%Y%m%d_%H%M%S}.bak{path.suffix}")
        shutil.copy2(path, backup)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def save_plan(content_id: str, plan: dict, fingerprints: dict, directory: Path | None = None) -> None:
    """Bloque D calls this after a successful build_harm_plan() run. Atomic write + backup."""
    _write(content_id, {"content_id": content_id, "plan": plan, "fingerprints": fingerprints,
                        "failed_reason": None, "computed_at": datetime.now().isoformat(timespec="seconds")},
           directory)


def save_failure(content_id: str, reason: str, fingerprints: dict | None = None, directory: Path | None = None) -> None:
    """Bloque D calls this ONLY for a REAL system error (an unexpected exception, data that cannot be
    read at all) - never for a legitimate compás disagreement, see save_blocked() for that. The track
    stays "fallo" with a real, specific reason, never silently skipped. ``fingerprints`` (optional, same
    role as save_plan()'s) lets status() tell a stale failure (something has since changed, D9's next run
    needs to re-attempt) from a repeat of the exact same real bug - a caller without a computed
    fingerprint (e.g. the audio file itself could not be read) passes None, same as before this field
    existed."""
    _write(content_id, {"content_id": content_id, "plan": None, "fingerprints": fingerprints, "failed_reason": reason,
                        "blocked_info": None, "computed_at": datetime.now().isoformat(timespec="seconds")}, directory)


def save_blocked(content_id: str, unified_phase: dict, fingerprints: dict, directory: Path | None = None) -> None:
    """2026-11-04 (Bloque D point 1b): build_harm_plan() returned blocked=True - a genuine, valid resolver
    outcome (bar_status "insuficiente"/"conflicto"), never a code error. Stores the FULL unified_phase
    dict (origin, bar_status, message, and - since this round's unified_phase_v1.py change -
    bar_candidate_rb/bar_candidate_anchor/bar_votes under ``support``, when the status is "insuficiente"
    or "conflicto") so Review can ask a real question with real candidates, never just "bloqueado, no sé
    por qué". Saved WITH fingerprints (unlike save_failure(), which never had a real plan to fingerprint
    against) so a later fingerprint change (e.g. the user fixes the grid in Rekordbox, or answers a real
    "compas" question) correctly moves this track out of BLOQUEADO on the next run, same mechanism as any
    other re-analysis trigger."""
    _write(content_id, {"content_id": content_id, "plan": None, "fingerprints": fingerprints,
                        "failed_reason": None, "blocked_info": unified_phase,
                        "computed_at": datetime.now().isoformat(timespec="seconds")}, directory)


def load(content_id: str, directory: Path | None = None) -> dict | None:
    path = _path(content_id, directory)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def status(content_id: str, current_fingerprints: dict | None, directory: Path | None = None) -> dict:
    """{"status": VIGENTE|DESACTUALIZADO|PENDIENTE|FALLO|BLOQUEADO, "detail": str|None,
    "plan": dict (only if VIGENTE), "blocked_info": dict (only if BLOQUEADO)}. current_fingerprints:
    track_fingerprint_v1.compute_fingerprints() for this track RIGHT NOW - the caller computes it
    (dependency injection, same pattern as every other module this session); None means the caller
    couldn't even compute fingerprints (no grid/no audio) - also PENDIENTE, with that reason (a caller
    distinguishing "not imported into Rekordbox at all" from this generic reason should check that itself,
    before calling status() - see harm_review_v1.track_entry()).

    2026-11-04 (Bloque D point 1b): staleness is checked BEFORE failed_reason/blocked_info, not after - a
    stored FALLO or BLOQUEADO whose fingerprints have since changed (the user fixed the grid, answered a
    real "compas" question, the code changed) is DESACTUALIZADO, needing a fresh attempt, never stuck
    showing the old outcome forever. A doc saved with fingerprints=None (an old-style save_failure() call,
    or one where fingerprints genuinely could not be computed) skips the staleness check and falls straight
    through to its own failed_reason/blocked_info, same as before this round."""
    if current_fingerprints is None:
        return {"status": PENDIENTE, "detail": PTXT.harm_plan_store_v1.sin_grilla_o_audio_legible}
    doc = load(content_id, directory)
    if doc is None:
        return {"status": PENDIENTE, "detail": "sin plan HARM calculado todavía"}
    if doc.get("fingerprints") is not None:
        diff = tf.is_stale(doc["fingerprints"], current_fingerprints)
        if diff["stale"]:
            return {"status": DESACTUALIZADO, "detail": "cambió: " + ", ".join(diff["changed"])}
    if doc.get("blocked_info"):
        return {"status": BLOQUEADO, "detail": doc["blocked_info"].get("message"), "blocked_info": doc["blocked_info"]}
    if doc.get("failed_reason"):
        return {"status": FALLO, "detail": doc["failed_reason"]}
    return {"status": VIGENTE, "detail": None, "plan": doc["plan"]}
