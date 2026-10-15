"""JSON CLI used by the Prepare dev server (frontend/devserver/rekordboxReviewPlugin.ts).

    python review_api.py <status|review-list|preview|decision|write> < request.json > response.json

Everything is read-only against master.db EXCEPT ``write`` (which delegates to
``rekordbox_sync.run_write``: backup, one all-or-nothing transaction, readback,
integrity check, rest-of-DB untouched proof). Responses are always one JSON
object: {"ok": true, ...} or {"ok": false, "error": CODE, "message": <Spanish>}.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rekordbox_sync as sync  # noqa: E402
import review_decisions as rd  # noqa: E402
import playlists_readonly as pl  # noqa: E402
import unanalyzed_tracks as ut  # noqa: E402
import vocal_questions as vq  # noqa: E402
import delete_track_v1 as dt  # noqa: E402
import forgotten_tracks as ft  # noqa: E402
import track_libraries as tl  # noqa: E402
import quadrature_view as qv  # noqa: E402
from bar_positions import Locator, phase_bar_pulse, phase_sentence  # noqa: E402
from review_flags import compute_flags  # noqa: E402

# Real 3-band waveform (PWV6/PWV7 from ANLZ .2EX) - reuses the SAME extraction Mix Trainer's own data export
# already uses (never reimplemented here), see cmd_waveform_3band below.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rekordbox_readers"))
import export_rekordbox_waveform_for_trainer_v1 as waveform_export  # noqa: E402

ROOT = sync.ROOT
DB = sync.DB
SOURCES = ("old", "new", "dev")


class ApiError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


_PLANS_CACHE: tuple[tuple, list[dict]] | None = None  # (inputs signature, plans)


def _stat_entry(path: Path) -> tuple:
    try:
        st = path.stat()
        return str(path), st.st_mtime_ns, st.st_size
    except FileNotFoundError:
        return str(path), None


def _plans_inputs_signature() -> tuple:
    """mtime + size of every file all_plans() builds its result from: the old-library and dev plan sources, every New
    Library analysis folder, the vocal answers + policy, the vocal native files and the forgotten list. A cached
    all_plans() result is reused only while this signature is unchanged, so a long-lived worker process never serves
    plans that another process (a vocal answer, a forget, a new analysis) has since changed. A few ms per call."""
    entries = [_stat_entry(p) for p in (sync.OLD_LIBRARY, sync.DEV_PROJECTION, sync.DEV_WRITE_PLAN,
                                        vq.LIBRARY / "summary.json", ft.forgotten_path())]
    for folder in (vq.answers_dir(), vq.LIBRARY / "vocal", sync.NEW_LIBRARY, vq.NEW_LIBRARY, vq.KICK_BARS_DIR, vq.MELODY_BARS_DIR):
        if not folder.is_dir():
            entries.append((str(folder), None))
            continue
        for item in sorted(folder.iterdir()):
            entries.append(_stat_entry(item))
            if item.is_dir():  # a New Library analysis folder: its files (summary, projection, timeline, vocal...)
                entries.extend(_stat_entry(f) for f in sorted(item.iterdir()))
    return tuple(entries)


def _dedupe_by_path(plans: list[dict]) -> list[dict]:
    """When the same audio path shows up in more than one plan source - e.g. an old-library track that came back
    with 0 cues (NO_CUES), re-analyzed via the modern per-track pipeline (analyze_new_library_track_v1.py --force)
    - the newest analysis wins: 'new' beats 'dev' beats 'old'. Concatenating the three sources never deduped by
    path before; without this, a re-analyzed track would show up TWICE in "Para revisar" (the stale old plan with
    0 cues, and the fresh new one). Plans with no path (nothing to compare) are always kept as-is, never
    collapsed into each other. Preserves the original relative order of _base_plans()'s concatenation."""
    priority = {"new": 0, "dev": 1, "old": 2}
    best_by_path: dict[str, dict] = {}
    order: list[dict] = []
    for p in plans:
        key = pl.normalize_path(p.get("path"))
        if not key:
            order.append(p)
            continue
        current = best_by_path.get(key)
        if current is None:
            best_by_path[key] = p
            order.append(p)
        elif priority.get(p.get("source"), 9) < priority.get(current.get("source"), 9):
            order[order.index(current)] = p
            best_by_path[key] = p
    return order


def _base_plans() -> list[dict]:
    plans = sync.plans_from_old_library_all() + sync.plans_from_dev_projection()
    plans += sync.plans_from_new_library() if sync.NEW_LIBRARY.is_dir() else []
    return _with_rhythm_rule(_dedupe_by_path(plans))


def _with_rhythm_rule(plans: list[dict]) -> list[dict]:
    """The stored plans carry cues projected with the frozen fixed rhythm threshold; a track whose rhythm bits differ
    under the current rule (vq.with_rhythm_rule) gets its base cues rebuilt from them. Tracks whose bits don't change
    keep their plan object untouched (same cues, same decision fingerprints). Vocal answers are applied later, on
    top of these base cues, exactly as before."""
    old, new = _vocal_contexts()
    out = []
    for p in plans:
        ctx = _vocal_ctx_for_plan(p, old, new)
        mctx = _melody_ctx_for_plan(p, old, new)
        if mctx is not None and p.get("cues"):  # Melody V1: M/V/R cues rebuilt from the stored melody evidence
            p = {**p, "cues": vq.base_cues(mctx), "rhythm_rule": vq.RHYTHM_RULE, "melody_rule": vq.MELODY_RULE}
        elif ctx is not None and p.get("cues") and vq.rhythm_rule_changed(ctx):
            p = {**p, "cues": vq.base_cues(ctx), "rhythm_rule": vq.RHYTHM_RULE}
        out.append(p)
    return out


def _vocal_contexts() -> tuple[dict, dict]:
    return {c["content_id"]: c for c in vq.old_contexts()}, {c["track_id"]: c for c in vq.new_contexts()}


def _has_pending_vocal_questions(ctx: dict, policy: dict | None) -> bool:
    """True if ``ctx`` has any doubtful quadrature with no current (non-stale) answer - same "pending" definition
    vocal_questions.build_questions() uses for the UI, computed via the cheaper effective_state() (no score_profile()).

    Expensive (quadrature_facts() decodes/scores every quadrature of the track, ~30-50ms each) - see
    with_vocal_pending()/plan_vocal_pending() below for why this is never called for every plan up front any more."""
    # Same inputs as effective_state() uses for this answer (facts, fingerprint, answers doc), but the heavy facts +
    # fingerprint come from vq.cached_facts_and_fingerprint(); the answers are re-read every time, so a new answer
    # counts immediately. ``policy`` only changes the automatic bits, never "pending".
    facts, fp = vq.cached_facts_and_fingerprint(ctx)
    doc = vq.load_answers(vq.context_key(ctx))
    answered_qs = {int(a["quadrature"]) for a in doc["answers"]}
    stale = set(vq.valid_answers(doc, fp)[1])
    return any(f["doubtful"] and (f["quadrature"] not in answered_qs or f["quadrature"] in stale) for f in facts)


def _vocal_ctx_for_plan(plan: dict, old: dict, new: dict) -> dict | None:
    return old.get(plan.get("content_id")) if plan.get("source") == "old" else new.get(plan.get("track_id")) if plan.get("source") == "new" else None


def _melody_ctx_for_plan(plan: dict, old: dict, new: dict) -> dict | None:
    """The context whose stored Melody V1 evidence drives this plan's cues, or None (the plan keeps H/V/R). A dev plan
    (e.g. Rezident) has no vocal context of its own; when the old library holds the same ContentID with melody
    evidence, that context is used for melody only (vocal questions still ignore dev plans)."""
    ctx = _vocal_ctx_for_plan(plan, old, new)
    if ctx is None and plan.get("source") == "dev" and plan.get("content_id"):
        ctx = old.get(str(plan["content_id"]))
    return ctx if vq.has_melody(ctx) else None


def plan_vocal_pending(plan: dict, old: dict, new: dict, policy: dict) -> dict:
    """Attaches vocal_pending (the VOCAL_QUESTIONS_PENDING flag's input) to ONE plan - the loop-friendly form: hoist
    ``old``/``new``/``policy`` out of the caller's own loop instead of recomputing them per plan."""
    ctx = _vocal_ctx_for_plan(plan, old, new)
    if ctx is not None and _has_pending_vocal_questions(ctx, policy):
        return {**plan, "vocal_pending": True}
    return plan


def with_vocal_pending(plan: dict) -> dict:
    """Single-plan convenience for plan_vocal_pending() - computes its own old/new/policy. Call this ONLY for the
    one plan actually about to be inspected/shown (never in a loop - use plan_vocal_pending there instead), and
    only where the caller's response actually surfaces flags/summary to the user."""
    old, new = _vocal_contexts()
    return plan_vocal_pending(plan, old, new, vq.load_policy())


def all_plans() -> list[dict]:
    """Every plan, with the user's vocal answers (and the accepted vocal policy) already applied to its cues.

    Tracks with no answers (and old-library tracks while the policy is still v1) keep their original cues untouched, so
    their decision fingerprints do not move. Preview, list and write all read plans from here.

    Deliberately does NOT compute vocal_pending here (unlike the cue-recomputation step below): that used to run
    _has_pending_vocal_questions for every plan on every call, which made EVERY command that resolves even a single
    track (delete-preview, forget-track, decision save/restore, vocal-mark-beat, a single preview) pay for the
    whole library's worth of quadrature scoring, since a fresh Python process (no cross-request cache) rebuilds
    this list from scratch on every CLI invocation - measured at ~3.5s of a ~4s all_plans() call, for a ~120-track
    library. vocal_pending is instead attached on demand, per plan, only where it is actually used - see
    plan_vocal_pending()/with_vocal_pending() and their call sites (review-list, decision's approve_clean, and a
    single preview).
    """
    global _PLANS_CACHE
    signature = _plans_inputs_signature()
    if _PLANS_CACHE is not None and _PLANS_CACHE[0] == signature:
        return _PLANS_CACHE[1]
    forgotten = ft.forgotten_keys()
    plans = [p for p in _base_plans() if rd.decision_key(p) not in forgotten]
    old, new = _vocal_contexts()
    unreadable = {u["content_id"]: u for u in vq.old_contexts_unreadable()}  # docs/PENDIENTES.md: never silent
    policy = vq.load_policy()
    out = []
    for p in plans:
        ctx = _vocal_ctx_for_plan(p, old, new)
        mctx = _melody_ctx_for_plan(p, old, new)
        if ctx is None and p.get("source") == "old" and str(p.get("content_id")) in unreadable:
            p = {**p, "context_unreadable": unreadable[str(p["content_id"])]["reason"]}
        # The chained Melody/other-bands stages of analyze_new_library_track_v1.py failed for THIS track's own
        # analysis run - never set for a track analysed before this feature existed (see new_contexts()), so an
        # already-analysed track's flags never change just because these fields are now read.
        if ctx is not None and ctx.get("source") == "new":
            if ctx.get("melody_evidence_status") == "FAILED":
                p = {**p, "melody_pending": True}
            if ctx.get("other_bands_status") == "FAILED":
                p = {**p, "rhythm_bands_pending": True}
        # any answers file (vocal, melody or rhythm) makes the plan follow its answers, exactly as vocal answers always did
        has_answers = ctx is not None and vq.has_answer_files(vq.context_key(ctx))
        recomputed = ctx is not None and (has_answers or ctx["source"] == "new" or policy.get("old_library_auto_rule") == "v2")
        st = None
        if recomputed:
            p = vq.apply_to_plan(p, ctx, policy=policy)
        elif ctx is None and mctx is not None and p.get("cues") and vq.has_answer_files(vq.context_key(mctx)):
            p = _plan_with_answers(mctx, p)  # a dev plan (Rezident) with melody/rhythm answers on its melody context
            recomputed = True
            policy_used = {"old_library_auto_rule": "v1"}
            st = vq.effective_state(mctx, policy=policy_used)
        if mctx is not None and p.get("cues"):  # review windows for the SAME final V/R bits the cues were built with
            if recomputed:
                st = st or vq.effective_state(mctx, policy=policy)
                p = {**p, "melody_flags": vq.melody_flags(mctx, st["bits"], st["rhythm"])}
            else:
                p = {**p, "melody_flags": vq.melody_flags(mctx, [int(q["vocal"]) for q in mctx["quadratures"]])}
        rctx = ctx if ctx is not None else mctx  # "Posible filtro de kick" / "Cambio de ritmo al borde" - independent of melody
        if rctx is not None and p.get("cues"):
            p = {**p, "rhythm_review_flags": vq.rhythm_review_flags(rctx)}
        out.append(p)
    _PLANS_CACHE = (signature, out)
    return out


def _reset_plans_cache() -> None:
    global _PLANS_CACHE
    _PLANS_CACHE = None


def _open_db():
    Db, tables, pid = sync._db_modules()
    if not DB.is_file():
        raise ApiError("NO_DB", "No encuentro la base de datos de Rekordbox.")
    db = Db(path=DB, db_dir=DB.parent)
    db.session.autoflush = False
    return db, tables, pid


def _cue_rows(d: dict) -> list[dict]:
    return [{"index": c.get("source_index"), "cue": c["comment"], "state_bits": c["state_bits"], "color_label": c["color_label"],
             "color": c["color"], "analyzer_ms": round(c["analyzer_ms"], 1), "ms": c["pqtz_ms"], "simple_ms": c["simple_ms"],
             "beat_in_bar": c["beat_in_bar"], "shift_beats": c["shift_beats"], "offset_ms": None if c["offset_ms"] is None else round(c["offset_ms"], 1),
             "quadrature": c.get("quadrature"), **({"state_scheme": c["state_scheme"]} if c.get("state_scheme") else {})}
            for c in d["cues"]]


def _with_bar_pulse(rows: list[dict], loc: Locator, ms_key: str = "ms") -> list[dict]:
    out = []
    for r in rows:
        pos = loc.locate(r.get(ms_key))
        # beat_index is Locator's own absolute, 0-indexed position on the WHOLE grid (never resets per bar, unlike
        # "pulse" == beat_in_bar which cycles 1..4) - exposed as 1-indexed "absolutePulse" so a cue can be
        # identified by a pulse count from the very first pulse of the track, not just its cyclic position.
        out.append({**r, "bar": pos["bar"] if pos else None, "pulse": pos["pulse"] if pos else None,
                     "absolutePulse": pos["beat_index"] + 1 if pos else None})
    return out


def _pos(loc: Locator, ms) -> dict | None:
    p = loc.locate(ms)
    return None if p is None else {"ms": ms, "bar": p["bar"], "pulse": p["pulse"], "offset_ms": p["offset_ms"]}


def _phase_table(plan: dict, grid, manual: int, base: dict, loc: Locator) -> dict:
    """What every cue would read under each phase 0..3 (same corrections, only the phase changes)."""
    out = {}
    for k in range(4):
        dk = sync.decide_track(plan, grid, manual, decision={"phase_offset_beats": k, "global_shift": base.get("global_shift") or {"bars": 0, "beats": 0},
                                                               "cue_overrides": base.get("cue_overrides") or {}}, force_manual=True)  # pure "what would phase k give"
        out[str(k)] = {"pulse": phase_bar_pulse(k), "sentence": phase_sentence(k), "status": dk["status"], "reasons": dk["reasons"],
                       "cues": [{"index": c["source_index"], "ms": c["pqtz_ms"], "bar": (loc.locate(c["pqtz_ms"]) or {}).get("bar"),
                                 "pulse": c["beat_in_bar"], "shift_beats": c["shift_beats"]} for c in sorted(dk["cues"], key=lambda c: c["source_index"])]}
    return out


def _decision_view(dec: dict | None) -> dict:
    if not dec:
        return {"status": "pending", "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0}, "cue_overrides": {}, "decided_at": None}
    return {k: dec.get(k) for k in ("status", "phase_offset_beats", "global_shift", "cue_overrides", "decided_at")}


def _phrase_view(ph: dict | None) -> dict | None:
    if not ph:
        return None
    return {"status": ph["status"], "reason": ph["reason"], "anchorBar": ph["anchor_bar"], "shiftBeats": ph["shift_beats"], "confidence": ph["confidence"]}


def entry(plan: dict, d: dict) -> dict:
    db_matches = None
    if d.get("in_rekordbox") and d["cues"]:
        want = sorted((c["pqtz_ms"], c["color"], c["comment"]) for c in d["cues"] if c["pqtz_ms"] is not None)
        have = sorted((c["ms"], c["color"], c["comment"]) for c in d["db_cues"])
        db_matches = want == have and not d.get("manual_cues")  # leftover non-PHA memory cues still need the write to replace them
    return {"key": d["key"], "contentId": d.get("content_id") or plan.get("content_id"), "trackId": plan.get("track_id"),
            "source": plan.get("source"), "name": plan.get("track"), "path": plan.get("path"), "proposedCues": len(plan["cues"]),
            "flags": d["flags"], "summary": d["summary"], "decision": _decision_view(d["decision"]), "stale": d["stale"],
            "eligible": d["eligible"], "eligibilityReason": d["eligibility_reason"], "inRekordbox": d["in_rekordbox"],
            "hasGrid": d["has_grid"], "dbMatchesDecision": db_matches, "stateHash": d["state_hash"], "phrase": _phrase_view(d.get("phrase")),
            "vocalChanged": bool(plan.get("vocal_changed")), "manualCues": d.get("manual_cues", 0)}


def _close(db) -> None:
    """Close the session AND dispose the engine: a leaked pooled connection keeps the WAL from being consolidated."""
    sync._release_db(db)


def _need_closed_for_write(pid):
    if pid():  # rekordbox.exe OR its background Agent (rekordboxAgent.exe)
        raise ApiError("REKORDBOX_OPEN", "Cerrá Rekordbox para escribir (también su Agent, si sigue abierto en segundo plano).")


def _group_tracks(entries: list[dict]) -> list[dict]:
    return [{"key": e["key"], "content_id": e["contentId"], "path": e["path"], "in_rekordbox": e["inRekordbox"]} for e in entries]


def _read_groups(db, tables, pid, tracks: list[dict]):
    """Playlist groups (read-only). Rekordbox playlists need Rekordbox closed; otherwise only Registry/.m3u8 /
    'Sin playlist' groups."""
    available = not pid()
    rb = pl.read_rekordbox_playlists(db.session, tables) if available else []
    return (*pl.assign_groups(tracks, rb, pl.read_m3u8_playlists(), pl.active_download_playlist(),
                              pl.read_registry_playlist_names()), available)


def cmd_review_list(req: dict) -> dict:
    sha_before = sync.sha256(DB)
    db, tables, pid = _open_db()
    out = []
    old, new = _vocal_contexts()
    policy = vq.load_policy()
    try:
        for plan in all_plans():
            plan = plan_vocal_pending(plan, old, new, policy)
            d = sync.inspect_track(db.session, tables, plan)
            if d.get("in_rekordbox") and plan.get("track_id") and not plan.get("content_id"):
                rd.migrate_to_content_id(plan, d["content_id"])
                tl.migrate_to_content_id(plan["track_id"], str(d["content_id"]))
            out.append(entry(plan, d))
        groups, membership, available = _read_groups(db, tables, pid, _group_tracks(out))
    finally:
        _close(db)
    for e in out:
        e["groups"] = membership.get(e["key"], ["none"])
    out.sort(key=lambda e: (-e["summary"]["doubt_score"], e["name"] or ""))
    unreadable_count = sum(1 for e in out if any(f["code"] == "CONTEXT_UNREADABLE" for f in e["flags"]))
    melody_pending_count = sum(1 for e in out if any(f["code"] == "MELODY_PENDING" for f in e["flags"]))
    rhythm_bands_pending_count = sum(1 for e in out if any(f["code"] == "RHYTHM_BANDS_PENDING" for f in e["flags"]))
    return {"ok": True, "rekordboxOpen": bool(pid()), "generatedAt": datetime.now().isoformat(), "tracks": out, "groups": groups, "playlistsAvailable": available,
            "masterDbUnchanged": sync.sha256(DB) == sha_before, "unreadableContextsCount": unreadable_count,
            "melodyPendingCount": melody_pending_count, "rhythmBandsPendingCount": rhythm_bands_pending_count}


def cmd_unanalyzed_tracks(req: dict) -> dict:
    """Rekordbox tracks with no PHA analysis at all yet (old/dev/new library plans don't know their path) -
    read-only, same "needs Rekordbox closed" gate as playlists (a bulk DjmdContent scan, like reading real
    playlists, needs the pyrekordbox session)."""
    db, tables, pid = _open_db()
    try:
        available = not pid()
        if not available:
            return {"ok": True, "rekordboxOpen": True, "available": False, "tracks": []}
        known_paths = {pl.normalize_path(p.get("path")) for p in all_plans()}
        tracks = ut.find_unanalyzed_tracks(db.session, tables, known_paths)
    finally:
        _close(db)
    return {"ok": True, "rekordboxOpen": bool(pid()), "available": True, "tracks": tracks}


def _resolve(db, tables, key: str, draft: dict | None = None):
    for plan in all_plans():
        if (plan.get("content_id") and str(plan["content_id"]) == key) or                 (plan.get("track_id") and key in (f"pha_{plan['track_id']}", str(plan["track_id"]))):
            return plan
    for plan in all_plans():  # new/dev tracks that already live in Rekordbox are addressed by ContentID
        if not plan.get("content_id"):
            tr, err = sync._find_track(db.session, tables, plan)
            if tr is not None and str(tr.ID) == key:
                return plan
    raise ApiError("UNKNOWN_TRACK", "No conozco ese track.")


def cmd_status(req: dict) -> dict:
    key = str(req.get("trackId") or req.get("key") or "")
    db, tables, pid = _open_db()
    try:
        res = {"ok": True, "rekordboxOpen": bool(pid()), "inRekordbox": None, "hasPqtz": None, "contentId": None}
        res["message"] = "Rekordbox está abierto: cerralo para escribir." if res["rekordboxOpen"] else "Rekordbox está cerrado."
        if key:
            plan = _resolve(db, tables, key)
            tr, err = sync._find_track(db.session, tables, plan)
            res["inRekordbox"] = tr is not None
            if tr is None:
                res["message"] = "Importá el track en Rekordbox y esperá a que analice."
            else:
                grid, gerr = sync.load_grid(tr)
                res.update({"contentId": str(tr.ID), "hasPqtz": bool(grid)})
                if not grid:
                    res["message"] = "Rekordbox todavía no analizó este track: esperá a que termine."
        return res
    finally:
        _close(db)


def _quadrature_view(plan: dict, d: dict, loc: Locator, decision: dict) -> dict:
    """Every quadrature of the track on the grid, with its current state and colour, plus what the editor needs to turn
    a colour into answers (the context key, the state scheme and its 8 colours). Empty when the track has no stored
    analysis context: nothing is guessed."""
    old, new = _vocal_contexts()
    ctx = _vocal_ctx_for_plan(plan, old, new) or _melody_ctx_for_plan(plan, old, new)
    if ctx is None or not loc.times:
        return {"quadratures": [], "quadratureInfo": None}
    # same policy the plan's own cues were built with (a dev plan keeps its stored vocal bits, see _plan_with_answers)
    policy = {"old_library_auto_rule": "v1"} if plan.get("source") == "dev" else vq.load_policy()
    rows = vq.quadrature_states(ctx, policy)
    scheme = "MVR" if vq.has_melody(ctx) else "HVR"
    return {"quadratures": qv.place_quadratures(rows, d.get("cues") or [], loc, (decision or {}).get("cue_overrides"), vq.dry.label),
            "quadratureInfo": {"contentId": vq.context_key(ctx), "scheme": scheme, "palette": qv.palette(scheme, vq.dry.label),
                               "kinds": list(qv.KIND_OF_BIT[scheme])}}


def cmd_preview(req: dict) -> dict:
    if req.get("keys") is not None:  # batch: only the state hashes + eligibility (no cue tables)
        db, tables, pid = _open_db()
        try:
            rows = []
            for key in [str(k) for k in req["keys"]][:300]:
                plan = _resolve(db, tables, key)
                e = entry(plan, sync.inspect_track(db.session, tables, plan))
                rows.append({k: e[k] for k in ("key", "name", "stateHash", "eligible", "eligibilityReason", "dbMatchesDecision", "manualCues")})
            return {"ok": True, "tracks": rows, "rekordboxOpen": bool(pid())}
        finally:
            _close(db)
    key = str(req.get("key") or "")
    db, tables, pid = _open_db()
    try:
        plan = with_vocal_pending(_resolve(db, tables, key))
        override = None
        if req.get("decision") is not None:
            try:
                override = rd.validate_decision(req["decision"], len(plan["cues"]))
            except ValueError as exc:
                raise ApiError("BAD_DECISION", str(exc))
        d = sync.inspect_track(db.session, tables, plan, decision_override=override)
        auto_plan = sync.onset_adjusted_plan(plan, d["grid"]) if d.get("grid") else plan
        auto = sync.decide_track(auto_plan, d["grid"], 0, audible_ms=d.get("first_audible_ms")) if d.get("grid") else None
        grid = d.get("grid") or []
        loc = Locator(grid)
        base = override if override is not None else (d["decision"] if rd.usable(d["decision"], d["fingerprint"]) else None) or {}
        proposal = _with_bar_pulse(_cue_rows(auto), loc) if auto else []
        for row in proposal:  # where the ANALYZER itself put the cue, in bars and pulses
            ap = loc.locate(row["analyzer_ms"])
            row["analyzer_bar"], row["analyzer_pulse"] = (ap["bar"], ap["pulse"]) if ap else (None, None)
        e = entry(plan, d)
        e.update({"after": _with_bar_pulse(_cue_rows(d), loc), "afterStatus": d["status"], "afterReasons": d["reasons"], "afterWarnings": d["warnings"],
                  "proposal": proposal, "currentInRekordbox": _with_bar_pulse(sorted(d["db_cues"], key=lambda c: c["ms"]), loc),
                  "phases": _phase_table(plan, grid, 0, base, loc) if grid else {},  # non-PHA memory cues are replaced: not counted
                  "firstAudible": _pos(loc, d.get("first_audible_ms")), "analyzerBeat1": _pos(loc, plan.get("first_beat_ms")),
                  "bar1Ms": next((t for t, b in zip(loc.times, loc.bib) if b == 1), None),
                  "grid": [[int(b["time_ms"]), int(b["beat_in_bar"])] for b in sorted(grid, key=lambda b: b["time_ms"])],
                  "firstAudibleMs": d.get("first_audible_ms"), "rekordboxOpen": bool(pid())})
        if req.get("quadratures") is True:  # "Editar cuadraturas": every quadrature on the grid (read-only, on request)
            e.update(_quadrature_view(plan, d, loc, base))
        if plan.get("vocal_changed") and plan.get("vocal_base_cues") is not None:
            # "Cambió por tu respuesta de voz": the cues as they were BEFORE the vocal answers, through the very same
            # snapping/decision as ``after``, so the screen can show exactly what the answers changed.
            d_before = sync.inspect_track(db.session, tables, {**plan, "cues": plan["vocal_base_cues"], "vocal_changed": False},
                                          decision_override=override)
            e["vocalBefore"] = _with_bar_pulse(_cue_rows(d_before), loc)
        return {"ok": True, **e}
    finally:
        _close(db)


def cmd_decision(req: dict) -> dict:
    action = req.get("action")
    db, tables, pid = _open_db()
    try:
        if action == "approve_clean":
            n = 0
            old, new = _vocal_contexts()
            policy = vq.load_policy()
            for plan in all_plans():
                plan = plan_vocal_pending(plan, old, new, policy)
                d = sync.inspect_track(db.session, tables, plan)
                dec = d["decision"]
                if d["in_rekordbox"] and d["summary"]["auto_eligible"] and (dec is None or dec.get("status") == "pending"):
                    rd.save_decision(d["key"], plan, d["fingerprint"], {"status": "approved"})
                    n += 1
            return {"ok": True, "approved": n}
        key = str(req.get("key") or "")
        plan = _resolve(db, tables, key)
        d = sync.inspect_track(db.session, tables, plan, probe=False)
        fp = d["fingerprint"]
        if fp is None:
            raise ApiError("NOT_IN_REKORDBOX", "Importá el track en Rekordbox y esperá a que analice antes de decidir.")
        if action == "restore":
            doc = rd.restore_proposal(d["key"], plan, fp)
        elif action == "save":
            try:
                doc = rd.save_decision(d["key"], plan, fp, req.get("decision") or {})
            except ValueError as exc:
                raise ApiError("BAD_DECISION", str(exc))
        else:
            raise ApiError("BAD_ACTION", "Acción desconocida.")
        return {"ok": True, "decision": _decision_view(doc), "key": d["key"]}
    finally:
        _close(db)


def cmd_vocal_mark_beat(req: dict) -> dict:
    """Marks the exact beat the user identified while listening to a vocal question's (extended-context) audio, as a
    real, persisted cue correction - NOT a vocal si/no/no_se answer (that stays a separate, independent action; see
    VocalSection.tsx). Finds the proposed cue nearest ``ms`` and pins it there via cue_overrides (review_decisions.py),
    merged into whatever decision already exists so other corrections (phase, global shift, other overrides) survive."""
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    ms = req.get("ms")
    if not isinstance(ms, (int, float)) or isinstance(ms, bool) or ms < 0:
        raise ApiError("BAD_MS", "Posición inválida.")
    db, tables, pid = _open_db()
    try:
        plan = _resolve(db, tables, key)
        cues = plan.get("cues") or []
        if not cues:
            raise ApiError("NO_CUES", "Este track no tiene cues propuestos para corregir.")
        idx = min(range(len(cues)), key=lambda i: abs(float(cues[i]["start_seconds"]) * 1000.0 - float(ms)))
        d = sync.inspect_track(db.session, tables, plan, probe=False)
        fp = d["fingerprint"]
        if fp is None:
            raise ApiError("NOT_IN_REKORDBOX", "Importá el track en Rekordbox y esperá a que analice antes de decidir.")
        base = d["decision"] or {}
        overrides = dict(base.get("cue_overrides") or {})
        overrides[str(idx)] = {"action": "pin", "ms": float(ms)}
        payload = {"status": "corrected", "phase_offset_beats": base.get("phase_offset_beats", 0),
                   "global_shift": base.get("global_shift") or {"bars": 0, "beats": 0}, "cue_overrides": overrides}
        try:
            doc = rd.save_decision(d["key"], plan, fp, payload)
        except ValueError as exc:
            raise ApiError("BAD_DECISION", str(exc))
        return {"ok": True, "decision": _decision_view(doc), "key": d["key"], "pinnedCueIndex": idx}
    finally:
        _close(db)


def cmd_write(req: dict) -> dict:
    keys = [str(k) for k in req.get("keys") or []]
    hashes = {str(k): v for k, v in (req.get("previewHashes") or {}).items()}
    if not keys:
        raise ApiError("NOTHING_TO_WRITE", "No hay tracks para escribir.")
    db, tables, pid = _open_db()
    try:
        _need_closed_for_write(pid)
        plans = [_resolve(db, tables, k) for k in keys]
        before = sync.snapshot_cue_hashes(db.session, tables)
    finally:
        _close(db)
    out_dir = ROOT / "output" / "rekordbox_sync_ui_v1" / datetime.now().strftime("%Y%m%d_%H%M%S")
    try:
        result = sync.run_write(plans, out_dir, DB, expected_hashes=hashes)
    except sync.BatchBlocked as exc:
        raise ApiError("BLOCKED", "No se escribió nada: " + "; ".join(b["reasons"][0] for b in exc.blocked[:3]))
    except sync.PersistenceUnconfirmed as exc:
        pr = exc.payload["persisted"]
        raise ApiError("PERSISTENCE_UNCONFIRMED",
                       "No se pudo confirmar que quedó guardado en Rekordbox. "
                       f"(archivo {'cambió' if pr['file_changed'] else 'NO cambió'}, WAL {pr['wal_bytes']} bytes, "
                       f"lectura en proceso nuevo {'OK' if pr['new_process_readback_ok'] else 'FALLÓ'}). "
                       f"Tenés una copia de seguridad en: {exc.payload['backup']}")
    except RuntimeError as exc:
        msg = str(exc)
        if msg.startswith("BLOCKED_REKORDBOX_OPEN"):
            raise ApiError("REKORDBOX_OPEN", "Cerrá Rekordbox para escribir.")
        raise ApiError("WRITE_FAILED", f"La escritura falló y se deshizo todo: {msg[:300]}")
    db, tables, pid = _open_db()
    try:
        after = sync.snapshot_cue_hashes(db.session, tables)
    finally:
        _close(db)
    ids = {str(r["content_id"]) for r in result["results"]}
    others_ok = all(before[t].get(c) == after[t].get(c) for t in ("cue", "contentcue")
                    for c in set(before[t]) | set(after[t]) if c not in ids) and before["contents"] == after["contents"]
    result["othersUnchanged"] = others_ok
    return {"ok": result["passed"] and others_ok, "backup": result["backup"], "integrity": result["integrity"],
            "persisted": {k: result["persisted"][k] for k in ("ok", "file_changed", "wal_bytes", "new_process_readback_ok", "tracks_checked")},
            "tracksWritten": result["tracks_rewritten"], "tracksUnchanged": result["tracks_unchanged"],
            "cuesVerified": result["cues_verified"], "readback": result["results"], "othersUnchanged": others_ok,
            "dbSha256Before": result["db_sha256_before"], "dbSha256After": result["db_sha256_after"],
            "message": "Escrito y verificado en Rekordbox." if result["passed"] and others_ok else "Verificación fallida."}


def cmd_health(req: dict) -> dict:
    """Read-only health check for the Settings screen (never deletes or repairs anything)."""
    import health_check
    return {"ok": True, "health": health_check.run_checks()}


# ------------------------------------------------------------------------------------------ vocal questions
def _find_ctx(content_id: str):
    for ctx in vq.old_contexts() + vq.new_contexts():
        if vq.context_key(ctx) == content_id:
            return ctx
    raise ApiError("UNKNOWN_TRACK", "No conozco ese track.")  # only tracks registered in the library are ever served


def _base_plan_for(ctx: dict, plans: list[dict] | None = None):
    """First base plan matching ``ctx``. ``plans``: an already built _base_plans() list - a caller looking up many
    contexts (vocal-list) builds it once instead of re-reading every plan file per context (~50 ms each time)."""
    for p in (_base_plans() if plans is None else plans):
        if (ctx["source"] == "old" and p.get("content_id") == ctx["content_id"]) or (ctx["source"] == "new" and p.get("track_id") == ctx["track_id"]):
            return p
    return None


def cmd_vocal_list(req: dict) -> dict:
    return _question_list(req, lambda ctx, grid, policy: vq.build_questions(ctx, grid=grid, policy=policy))


def cmd_question_list(req: dict) -> dict:
    """Preguntas: the doubt questions of one kind ("vocal" = exactly vocal-list; "melody" / "rhythm" = the same list
    shape built by vocal_questions.build_bit_questions), with the same playlist groups and progress."""
    kind = _kind(req)
    if kind == "vocal":
        return {**cmd_vocal_list(req), "kind": kind}
    return {**_question_list(req, lambda ctx, grid, policy: vq.build_bit_questions(ctx, kind, grid=grid, policy=policy)), "kind": kind}


def _question_list(req: dict, build) -> dict:
    sha_before = sync.sha256(DB)
    playlist = str(req.get("playlist") or "")
    db, tables, pid = _open_db()
    try:
        contexts = vq.old_contexts() + vq.new_contexts()
        policy = vq.load_policy()
        tracks, questions = [], []
        by_key = {}
        base_plans = _base_plans()  # built once for all contexts (it was rebuilt per context: ~13 s of ~20 s)
        for ctx in contexts:
            plan = _base_plan_for(ctx, base_plans)
            grid, in_rb, cid = None, False, ctx["content_id"]
            if plan is not None:
                tr, err = sync._find_track(db.session, tables, plan)
                if tr is not None:
                    in_rb, cid = True, str(tr.ID)
                    grid, _ = sync.load_grid(tr)
            key = vq.context_key(ctx)
            tracks.append({"key": key, "content_id": cid if in_rb else None, "path": ctx["path"], "in_rekordbox": in_rb})
            for q in build(ctx, grid, policy):
                by_key.setdefault(key, []).append(q)
        groups, membership, available = _read_groups(db, tables, pid, tracks)
    finally:
        _close(db)
    order = pl.group_sort_index(groups)
    for key, qs in by_key.items():
        for q in qs:
            q["groups"] = membership.get(key, ["none"])
            questions.append(q)
    for g in groups:
        inside = [q for q in questions if g["id"] in q["groups"]]
        g["questions"] = len(inside)
        g["pending"] = sum(1 for q in inside if q["answer"] is None or q["answerStale"])
    questions.sort(key=lambda q: (min(order[x] for x in q["groups"]), (q["track"] or "").lower(), q["quadrature"]))
    shown = [q for q in questions if playlist in q["groups"]] if playlist else questions
    if playlist:
        shown.sort(key=lambda q: ((q["track"] or "").lower(), q["quadrature"]))
    answered = sum(1 for q in shown if q["answer"] is not None and not q["answerStale"])
    return {"ok": True, "questions": shown, "groups": groups, "playlistsAvailable": available, "progress": {"answered": answered, "total": len(shown)},
            "policy": policy, "doubtBand": list(vq.DOUBT_BAND), "masterDbUnchanged": sync.sha256(DB) == sha_before}


def _ctx_from_content_id(req: dict):
    cid = str(req.get("contentId") or "")
    if not vq.SAFE_KEY.match(cid):
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    return _find_ctx(cid)


def _answer_common(req: dict):
    q = req.get("quadrature")
    if not isinstance(q, int) or isinstance(q, bool):
        raise ApiError("BAD_QUADRATURE", "Cuadratura inválida.")
    return _ctx_from_content_id(req), q


def _current_plan(ctx: dict) -> dict | None:
    """Snapshot of ctx's plan with all its CURRENT vocal answers already applied, taken BEFORE the caller makes its
    own change - lets _vocal_result tell whether that one change actually moved the resulting cues, so an existing
    plain approval can be carried forward onto them (see _carry_forward_vocal_approval)."""
    base = _base_plan_for(ctx)
    return vq.apply_to_plan(base, ctx) if base is not None else None


def _carry_forward_vocal_approval(ctx: dict, old_plan: dict | None, new_plan: dict | None) -> bool:
    """A vocal answer just changed this track's proposed cues. If it was already approved - a PLAIN approval, with
    no manual phase/shift/cue overrides - and that approval was still current right before this change, re-save the
    same approval onto the new cues automatically: the user already made an explicit decision (answering the vocal
    question), so re-clicking "Sí, está bien" in "Corregir cues" would only be re-confirming the same thing. A
    decision with any manual edit is left untouched (falls back into "Para revisar" as before) - its cue_overrides
    reference cue INDEXES that may no longer even apply once the cue list changes, so that judgment call stays with
    the user. This only ever refreshes the LOCAL decision file, exactly like clicking "Sí, está bien" would - never
    writes to Rekordbox by itself; "Escribir todos los aprobados" (or the batch write) stays a separate, explicit
    action the user still has to take."""
    if old_plan is None or new_plan is None:
        return False
    key = rd.decision_key(old_plan)
    decision = rd.load_decision(key)
    if decision is None or rd.has_edits(decision) or decision.get("status") not in ("approved", "corrected"):
        return False
    grid = _grid_for(ctx)
    old_fp = rd.fingerprint(old_plan, grid)
    if not rd.usable(decision, old_fp):
        return False
    new_fp = rd.fingerprint(new_plan, grid)
    if new_fp == old_fp:
        return False  # this change didn't actually move the cues - the existing approval is still exactly current
    try:
        rd.save_decision(key, new_plan, new_fp, {"status": decision["status"], "phase_offset_beats": 0, "global_shift": {"bars": 0, "beats": 0}, "cue_overrides": {}})
    except ValueError:
        return False
    return True


def _vocal_result(ctx: dict, old_plan: dict | None, extra: dict) -> dict:
    _reset_plans_cache()
    base = _base_plan_for(ctx)
    new_plan = vq.apply_to_plan(base, ctx) if base is not None else None
    changed = base is not None and new_plan is not base
    carried = _carry_forward_vocal_approval(ctx, old_plan, new_plan)
    if carried:
        message = "Guardado y vuelto a aprobar automáticamente con los nuevos cues (ya estaba aprobado): falta escribirlo en Rekordbox."
    elif changed:
        message = "Guardado. Este track vuelve a «Para revisar»: cambió por tu respuesta de voz."
    else:
        message = "Guardado."
    return {"ok": True, **extra, "cuesChanged": changed, "carriedApproval": carried, "message": message}


KIND_ES = {"melody": "melodía", "rhythm": "ritmo"}


def _kind(req: dict) -> str:
    kind = str(req.get("kind") or "vocal")
    if kind not in vq.KINDS:
        raise ApiError("BAD_KIND", "Tipo de pregunta inválido.")
    return kind


def _answer_plan_base(ctx: dict):
    """The base plan a melody/rhythm answer changes: ``ctx``'s own plan, or - for an old-library context whose track is
    shown as a dev plan (Rezident) - that dev plan with the same ContentID (Melody V1 uses this context for it)."""
    base = _base_plan_for(ctx)
    if base is None and ctx["source"] == "old":
        base = next((p for p in _base_plans() if p.get("source") == "dev" and p.get("content_id") == ctx["content_id"]), None)
    return base


def _plan_with_answers(ctx: dict, base: dict | None):
    if base is None:
        return None
    # a dev plan's cues were never built from vocal answers or the v2 policy: keep its stored vocal bits (v1)
    policy = {"old_library_auto_rule": "v1"} if base.get("source") == "dev" else None
    return vq.apply_to_plan(base, ctx, policy=policy)


def _bit_answers(req: dict, kind: str, quadratures: list[int], respuesta: str | None) -> dict:
    """Melody/Rhythm: save (respuesta) or undo (None) answers of ONE track, then the same result as a vocal answer
    (cues recomputed, a plain current approval carried forward). Validates the whole list before writing anything."""
    ctx = _ctx_from_content_id(req)
    if kind == "melody" and not vq.has_melody(ctx):
        raise ApiError("BAD_KIND", "Este track no tiene melodía calculada.")
    valid = {int(q["quadrature"]) for q in ctx["quadratures"]}
    bad = [qn for qn in quadratures if qn not in valid]
    if bad:
        raise ApiError("BAD_QUADRATURE", f"La cuadratura {bad[0]} no existe en este track.")
    base = _answer_plan_base(ctx)
    old_plan = _plan_with_answers(ctx, base)
    if respuesta is None:
        extra = {"undone": [qn for qn in quadratures if vq.undo_answer(ctx, qn, kind=kind)]}
    else:
        applied = []
        for qn in quadratures:
            try:
                applied.append(vq.save_answer(ctx, qn, respuesta, kind=kind))
            except ValueError as exc:
                raise ApiError("BAD_ANSWER", str(exc))
        extra = {"applied": applied, "answer": applied[0] if applied else None, "quadratures": [a["quadrature"] for a in applied]}
    _reset_plans_cache()
    base = _answer_plan_base(ctx)
    new_plan = _plan_with_answers(ctx, base)
    changed = new_plan is not None and old_plan is not None and \
        [(round(float(c["start_seconds"]), 3), c["state_bits"], c.get("state_scheme")) for c in new_plan["cues"]] != \
        [(round(float(c["start_seconds"]), 3), c["state_bits"], c.get("state_scheme")) for c in old_plan["cues"]]
    carried = _carry_forward_vocal_approval(ctx, old_plan, new_plan) if changed else False
    if carried:
        message = "Guardado y vuelto a aprobar automáticamente con los nuevos cues (ya estaba aprobado): falta escribirlo en Rekordbox."
    elif changed:
        message = f"Guardado. Este track vuelve a «Para revisar»: cambió por tu respuesta de {KIND_ES[kind]}."
    else:
        message = "Guardado."
    return {"ok": True, "kind": kind, **extra, "cuesChanged": changed, "carriedApproval": carried, "message": message}


def cmd_vocal_answer(req: dict) -> dict:
    kind = _kind(req)
    if kind != "vocal":
        q = req.get("quadrature")
        if not isinstance(q, int) or isinstance(q, bool):
            raise ApiError("BAD_QUADRATURE", "Cuadratura inválida.")
        return _bit_answers(req, kind, [q], str(req.get("respuesta") or ""))
    ctx, q = _answer_common(req)
    old_plan = _current_plan(ctx)
    try:
        entry_ = vq.save_answer(ctx, q, str(req.get("respuesta") or ""))
    except ValueError as exc:
        raise ApiError("BAD_ANSWER", str(exc))
    vq.export_labels_for(ctx, vq.old_contexts() + vq.new_contexts())  # only this track's rows are recomputed
    return _vocal_result(ctx, old_plan, {"answer": entry_})


def cmd_vocal_undo(req: dict) -> dict:
    kind = _kind(req)
    if kind != "vocal":
        q = req.get("quadrature")
        if not isinstance(q, int) or isinstance(q, bool):
            raise ApiError("BAD_QUADRATURE", "Cuadratura inválida.")
        res = _bit_answers(req, kind, [q], None)
        return {**res, "undone": bool(res["undone"])}
    ctx, q = _answer_common(req)
    old_plan = _current_plan(ctx)
    removed = vq.undo_answer(ctx, q)
    vq.export_labels_for(ctx, vq.old_contexts() + vq.new_contexts())  # only this track's rows are recomputed
    return _vocal_result(ctx, old_plan, {"undone": removed})


def _grid_for(ctx: dict):
    """Rekordbox PQTZ grid of ``ctx``'s track, read-only, or None if it is not (yet) matched in Rekordbox."""
    plan = _base_plan_for(ctx)
    if plan is None:
        return None
    db, tables, pid = _open_db()
    try:
        tr, err = sync._find_track(db.session, tables, plan)
        return sync.load_grid(tr)[0] if tr is not None else None
    finally:
        _close(db)


def _bar_pulse_or_time(grid, seconds: float) -> str:
    if not grid:
        return vq.mm_ss(seconds)
    pos = vq.Locator(grid).locate(seconds * 1000)
    return vq.bar_pulse_label(pos["bar"], pos["pulse"]) if pos else vq.mm_ss(seconds)


def cmd_vocal_siblings(req: dict) -> dict:
    """Other still-doubtful, still-pending quadratures of the SAME track as ``quadrature`` - candidates for
    "aplicar esta respuesta a las otras N dudas de este track", most-similar-first (never applied by this call)."""
    ctx, q = _answer_common(req)
    facts = vq.quadrature_facts(ctx)
    grid = _grid_for(ctx)
    siblings = vq.sibling_candidates(ctx, facts, q)
    return {"ok": True, "siblings": [{"quadrature": s["quadrature"], "startLabel": _bar_pulse_or_time(grid, s["start_seconds"]),
                                      "endLabel": _bar_pulse_or_time(grid, s["end_seconds"]), "coverage": s["coverage"],
                                      "correlation": s["correlation"], "similar": s["similar"]} for s in siblings]}


def _quadrature_list(req: dict) -> list[int]:
    quadratures = req.get("quadratures")
    if not isinstance(quadratures, list) or not quadratures or not all(isinstance(x, int) and not isinstance(x, bool) for x in quadratures):
        raise ApiError("BAD_QUADRATURE", "Lista de cuadraturas inválida.")
    return quadratures


def cmd_vocal_batch_answer(req: dict) -> dict:
    """Applies ONE response to an explicit list of quadratures of ONE track - only ever called after the user has
    seen that exact list and confirmed it (frontend); this function itself never discovers or adds quadratures."""
    kind = _kind(req)
    if kind != "vocal":
        return _bit_answers(req, kind, _quadrature_list(req), str(req.get("respuesta") or ""))
    ctx = _ctx_from_content_id(req)
    quadratures = _quadrature_list(req)
    respuesta = str(req.get("respuesta") or "")
    valid = {f["quadrature"] for f in vq.quadrature_facts(ctx)}
    bad = [qn for qn in quadratures if qn not in valid]
    if bad:  # validate the WHOLE list before writing anything - never a partial batch
        raise ApiError("BAD_QUADRATURE", f"La cuadratura {bad[0]} no existe en este track.")
    old_plan = _current_plan(ctx)
    applied = []
    for qn in quadratures:
        try:
            applied.append(vq.save_answer(ctx, qn, respuesta))
        except ValueError as exc:
            raise ApiError("BAD_ANSWER", str(exc))
    vq.export_labels_for(ctx, vq.old_contexts() + vq.new_contexts())  # only this track's rows are recomputed
    return _vocal_result(ctx, old_plan, {"applied": applied, "quadratures": [a["quadrature"] for a in applied]})


def cmd_vocal_batch_undo(req: dict) -> dict:
    """Undoes an explicit list of quadratures of ONE track (mirrors cmd_vocal_batch_answer, for 'deshacer el lote')."""
    kind = _kind(req)
    if kind != "vocal":
        return _bit_answers(req, kind, _quadrature_list(req), None)
    ctx = _ctx_from_content_id(req)
    quadratures = _quadrature_list(req)
    old_plan = _current_plan(ctx)
    undone = [qn for qn in quadratures if vq.undo_answer(ctx, qn)]
    vq.export_labels_for(ctx, vq.old_contexts() + vq.new_contexts())  # only this track's rows are recomputed
    return _vocal_result(ctx, old_plan, {"undone": undone})


FULL_TRACK_STREAM_SECONDS = 6 * 60 * 60  # generous upper bound (matches reviewGuards.ts's MAX_CUE_MS) - ffmpeg just
                                          # stops at EOF, so this is never actually reached by a real track


def cmd_vocal_audio_info(req: dict) -> dict:
    """Where to cut the audio of ONE quadrature (+ context, or the WHOLE track when ``full`` is true - point 2's
    "reproducción extendida real": the previous wider-pad control (still available, capped at 10s) was not what was
    asked for - genuine full-track playback, reusing the exact same ffmpeg streamClip() the short clip already
    uses, just with a 0 start and no meaningful end. Only tracks registered in the library, only audio files."""
    ctx, q = _answer_common(req)
    fact = next((f for f in vq.quadrature_facts(ctx) if f["quadrature"] == q), None)
    if fact is None:
        raise ApiError("BAD_QUADRATURE", "Esa cuadratura no existe.")
    path = Path(ctx["path"])
    if path.suffix.lower() not in vq.AUDIO_EXTENSIONS or not path.is_file():
        raise ApiError("NO_AUDIO", "No encuentro el archivo de audio de este track.")
    if req.get("full") is True:
        return {"ok": True, "path": str(path), "startSeconds": 0.0, "durationSeconds": FULL_TRACK_STREAM_SECONDS,
                "quadStartOffset": round(fact["start_seconds"], 3), "quadDuration": round(fact["end_seconds"] - fact["start_seconds"], 3)}
    pad = max(0.0, min(10.0, float(req.get("pad", 3.0))))
    start = max(0.0, fact["start_seconds"] - pad)
    return {"ok": True, "path": str(path), "startSeconds": round(start, 3), "durationSeconds": round(fact["end_seconds"] + pad - start, 3),
            "quadStartOffset": round(fact["start_seconds"] - start, 3), "quadDuration": round(fact["end_seconds"] - fact["start_seconds"], 3)}


def cmd_vocal_policy(req: dict) -> dict:
    if req.get("rule"):
        try:
            policy = vq.save_policy(str(req["rule"]))
        except ValueError as exc:
            raise ApiError("BAD_POLICY", str(exc))
        _reset_plans_cache()
        return {"ok": True, "policy": policy}
    return {"ok": True, "policy": vq.load_policy()}


def _resolve_content_id(db, tables, key: str) -> tuple[dict, str]:
    """(plan, contentId) for ``key`` - raises NOT_IN_REKORDBOX if the track isn't imported (nothing to delete there)."""
    plan = _resolve(db, tables, key)
    tr, err = sync._find_track(db.session, tables, plan)
    if tr is None:
        raise ApiError("NOT_IN_REKORDBOX", "Este track no está en Rekordbox: no hay nada que borrar ahí.")
    return plan, str(tr.ID)


def cmd_delete_preview(req: dict) -> dict:
    """Read-only: everything deleting this track would remove (name, playlists, cues, saved decisions/answers).
    Never mutates master.db, the app's data, or the audio file - see delete_track_v1.preview_delete."""
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    db, tables, pid = _open_db()
    try:
        _plan, content_id = _resolve_content_id(db, tables, key)
    finally:
        _close(db)
    result = dt.preview_delete(content_id)
    if not result.get("ok"):
        raise ApiError(str(result.get("error", "UNKNOWN_TRACK")), str(result.get("message", "No encuentro ese track.")))
    result["key"] = key
    return result


def _load_forget_state(key: str, plan: dict) -> tuple[dict | None, dict | None]:
    """(decision, vocal_doc) for `plan`, to archive via ft.forget_track() AFTER a real delete - must be READ before
    dt.delete_track() runs, since that call's own cleanup_sidecars() wipes review_decisions/vocal_answers for this
    track as part of the delete, so nothing would be left to read afterward."""
    old, new = _vocal_contexts()
    ctx = old.get(plan.get("content_id")) if plan.get("source") == "old" else new.get(plan.get("track_id")) if plan.get("source") == "new" else None
    vocal_doc = vq.load_answers(vq.context_key(ctx)) if ctx is not None else None
    return rd.load_decision(key), vocal_doc


def _forget_siblings_by_path(path: str | None, already_forgotten_key: str) -> None:
    """Archives every OTHER raw plan (old-library/dev/new-library, BEFORE _dedupe_by_path picks a single winner)
    that points at the SAME audio path as one already just forgotten - e.g. a track re-analyzed via the modern
    per-track pipeline gets a second, separate "new"-source plan for the exact same file (_dedupe_by_path's own
    docstring). Forgetting only the ONE key the user clicked/deleted left its "losing" duplicate lingering as its
    own NOT_IN_REKORDBOX ghost, which looks exactly like "the track I deleted/forgot came back" even though it
    never really did. Best-effort: never raises - called after the primary forget already succeeded, so a
    sibling not being found here is not itself a failure worth surfacing."""
    try:
        target_path = pl.normalize_path(path)
        if not target_path:
            return
        raw = sync.plans_from_old_library_all() + sync.plans_from_dev_projection()
        raw += sync.plans_from_new_library() if sync.NEW_LIBRARY.is_dir() else []
        for other in raw:
            if pl.normalize_path(other.get("path")) != target_path:
                continue
            other_key = rd.decision_key(other)
            if other_key == already_forgotten_key:
                continue
            ft.forget_track(other_key, other, None, None)
    except Exception:  # noqa: BLE001 - best-effort cleanup on top of an already-successful forget, never fatal
        pass


def _forget_after_delete(key: str, plan: dict, decision: dict | None, vocal_doc: dict | None) -> None:
    """Archives the plan the same way "Olvidar" does (forgotten_tracks.py), right after a real delete succeeds -
    without this, the track's ORIGINAL source (old-library/new-library/dev file) still points at it, so it
    reappears on the very next all_plans() call flagged NOT_IN_REKORDBOX, needing a second manual "Olvidar" step
    for something that's already gone. Also forgets any sibling plan sharing the same audio path
    (_forget_siblings_by_path) - see that function's own docstring for why. Best-effort throughout: a failure
    here never un-deletes the track (already committed to Rekordbox and disk) - worst case it leaves one or more
    ghost entries needing a manual "Olvidar" like before this existed."""
    try:
        ft.forget_track(key, plan, decision, vocal_doc)
    except Exception:  # noqa: BLE001 - archiving is a convenience on top of an already-successful delete, never fatal
        pass
    _forget_siblings_by_path(plan.get("path"), key)


def cmd_delete(req: dict) -> dict:
    """The REAL deletion: master.db (verified, all-or-nothing) -> move the audio file to "Eliminados" -> clean up
    PHA's own data -> archive the plan itself (_forget_after_delete) so it doesn't linger as a NOT_IN_REKORDBOX
    ghost needing a second "Olvidar". Requires Rekordbox closed AND an explicit ``confirm: true`` in the request
    body - the frontend gates this behind its own two-step confirmation dialog; this command is never invoked
    automatically."""
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", "Falta la confirmación explícita: no se borró nada.")
    db, tables, pid = _open_db()
    try:
        if pid():
            raise ApiError("REKORDBOX_OPEN", "Cerrá Rekordbox para borrar (también su Agent, si sigue abierto en segundo plano).")
        plan, content_id = _resolve_content_id(db, tables, key)
    finally:
        _close(db)
    decision, vocal_doc = _load_forget_state(key, plan)
    try:
        result = dt.delete_track(content_id, confirm=True, track_id=plan.get("track_id"))
    except dt.DeleteBlocked as exc:
        raise ApiError(exc.code, str(exc))
    _forget_after_delete(key, plan, decision, vocal_doc)
    _reset_plans_cache()
    result["key"] = key
    return result


def cmd_forget_track(req: dict) -> dict:
    """"Olvidar": removes a track from PHA's own review list that is NOT in Rekordbox any more (deleted by hand,
    outside the app) - never touches Rekordbox (nothing there to touch) nor the track's original analysis source;
    archives its plan/decision/vocal-answers into forgotten_tracks.py's list first (see its module docstring), then
    filters it out of all_plans(). Refuses a track that IS still in Rekordbox - "Eliminar track" (cmd_delete) is the
    only path for that, with its own stricter double confirmation."""
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    db, tables, pid = _open_db()
    try:
        plan = _resolve(db, tables, key)
        tr, _err = sync._find_track(db.session, tables, plan)
        if tr is not None:
            raise ApiError("STILL_IN_REKORDBOX", "Este track todavía está en Rekordbox: usá «Eliminar track» en vez de «Olvidar».")
    finally:
        _close(db)
    old, new = _vocal_contexts()
    ctx = old.get(plan.get("content_id")) if plan.get("source") == "old" else new.get(plan.get("track_id")) if plan.get("source") == "new" else None
    vocal_doc = vq.load_answers(vq.context_key(ctx)) if ctx is not None else None
    decision = rd.load_decision(key)
    entry_doc = ft.forget_track(key, plan, decision, vocal_doc)
    _forget_siblings_by_path(plan.get("path"), key)
    _reset_plans_cache()
    return {"ok": True, "key": key, "forgottenAt": entry_doc["forgotten_at"]}


MAX_BATCH_KEYS = 300  # matches the existing batch-preview slicing convention (cmd_preview's batch branch)


def _batch_keys(req: dict) -> list[str]:
    keys = [str(k) for k in (req.get("keys") or [])][:MAX_BATCH_KEYS]
    if not keys:
        raise ApiError("NOTHING_SELECTED", "No hay tracks seleccionados.")
    return keys


def cmd_delete_preview_batch(req: dict) -> dict:
    """Read-only: preview_delete() for every given key, one row each - never a partial mutation (see
    cmd_delete_preview). A key not in Rekordbox reports its own NOT_IN_REKORDBOX row instead of raising, so the
    frontend can show the whole batch (splitting it into "Eliminar" vs "Olvidar" candidates) in one dialog."""
    keys = _batch_keys(req)
    db, tables, pid = _open_db()
    try:
        rows = []
        for key in keys:
            try:
                _plan, content_id = _resolve_content_id(db, tables, key)
                result = dt.preview_delete(content_id)
                rows.append({**result, "key": key} if result.get("ok") else
                            {"ok": False, "key": key, "error": result.get("error", "UNKNOWN_TRACK"), "message": result.get("message")})
            except ApiError as exc:
                rows.append({"ok": False, "key": key, "error": exc.code, "message": exc.message})
        return {"ok": True, "tracks": rows, "rekordboxOpen": bool(pid())}
    finally:
        _close(db)


def cmd_delete_batch(req: dict) -> dict:
    """Batch "Eliminar track": the same all-or-nothing-PER-TRACK machinery as cmd_delete (backup, verified
    transaction, readback), run in sequence for every given key - never one all-or-nothing transaction across
    multiple tracks (each track's own audio-file move and DB delete stay independently safe). Requires Rekordbox
    closed AND confirm:true, exactly like the single-track version: the frontend's batch dialog gates this behind
    the same rigor (an acknowledgement checkbox + a typed confirmation bound to the exact count), just without
    retyping every individual title. One track's failure (blocked, or an unexpected integrity abort) is reported as
    its own row and never hides whether the OTHER tracks in the same batch actually succeeded."""
    keys = _batch_keys(req)
    if req.get("confirm") is not True:
        raise ApiError("CONFIRM_REQUIRED", "Falta la confirmación explícita: no se borró nada.")
    db, tables, pid = _open_db()
    try:
        if pid():
            raise ApiError("REKORDBOX_OPEN", "Cerrá Rekordbox para borrar (también su Agent, si sigue abierto en segundo plano).")
        resolved: list[tuple[str, dict | None, str | ApiError]] = []
        for key in keys:
            try:
                plan, content_id = _resolve_content_id(db, tables, key)
                resolved.append((key, plan, content_id))
            except ApiError as exc:
                resolved.append((key, None, exc))
    finally:
        _close(db)
    rows = []
    for key, plan, content_id_or_err in resolved:
        if plan is None:
            exc = content_id_or_err
            rows.append({"ok": False, "key": key, "error": exc.code, "message": exc.message})
            continue
        decision, vocal_doc = _load_forget_state(key, plan)
        try:
            result = dt.delete_track(content_id_or_err, confirm=True, track_id=plan.get("track_id"))
            rows.append({**result, "key": key})
            _forget_after_delete(key, plan, decision, vocal_doc)
        except dt.DeleteBlocked as exc:
            rows.append({"ok": False, "key": key, "error": exc.code, "message": str(exc)})
        except Exception as exc:  # noqa: BLE001 - an unexpected per-track abort must never erase the others' real results
            rows.append({"ok": False, "key": key, "error": "DELETE_FAILED", "message": str(exc)})
    _reset_plans_cache()
    return {"ok": True, "tracks": rows}


def cmd_forget_batch(req: dict) -> dict:
    """Batch "Olvidar" - runs cmd_forget_track for every given key, one row each. No Rekordbox/confirm requirement
    (matches the single-track version: nothing there to lose). A key still IN Rekordbox reports its own
    STILL_IN_REKORDBOX row instead of raising - the frontend routes those through delete-batch instead."""
    keys = _batch_keys(req)
    rows = []
    for key in keys:
        try:
            rows.append(cmd_forget_track({"key": key}))
        except ApiError as exc:
            rows.append({"ok": False, "key": key, "error": exc.code, "message": exc.message})
    return {"ok": True, "tracks": rows}


def cmd_waveform_3band(req: dict) -> dict:
    """Real Rekordbox 3-band waveform (PWV6 preview + PWV7 detail), read straight from this track's own ANLZ .2EX
    file via pyrekordbox - read-only, no audio decode of any kind. This is the SAME extraction
    scripts/rekordbox_readers/export_rekordbox_waveform_for_trainer_v1.py already uses for Mix Trainer's two demo
    tracks (imported and reused here, not reimplemented): PWV6/PWV7 are 3 raw bytes per column, order
    [low, mid, high], read directly from pyrekordbox's own already-parsed Construct entries - see that module's
    ``read_3band_entries`` docstring for the byte-order provenance/cross-checks.

    A "Para revisar" track is already `entry.inRekordbox` (it has a DjmdContent row and a PQTZ grid from its
    .EXT file), but PWV6/PWV7 live in a SEPARATE .2EX file that Rekordbox only writes when it has run its
    color-waveform analysis specifically - an older track, or one analyzed under different Rekordbox settings,
    can have a normal .EXT (so it works everywhere else in this app) but no .2EX yet. That case is reported as
    ``available: false`` here, never as an error and never by inventing a substitute band - the frontend must
    show plainly that there is nothing real to draw yet, exactly per this feature's guardrail against fabricated
    waveform data (an earlier attempt at approximating bands from ffmpeg band-pass filters over the plain audio
    was reverted for this same reason: it was never real Rekordbox data).
    """
    key = str(req.get("key") or "")
    if not key:
        raise ApiError("BAD_KEY", "Identificador de track inválido.")
    db, tables, pid = _open_db()
    try:
        _plan, content_id = _resolve_content_id(db, tables, key)
        track = db.session.query(tables.DjmdContent).filter_by(ID=content_id).one()
        analysis_data_path = str(track.AnalysisDataPath or "")
        duration_seconds = float(track.Length or 0)
    finally:
        _close(db)
    if not analysis_data_path:
        return {"ok": True, "available": False}
    ex2_path = waveform_export.anlz_2ex_path(analysis_data_path)
    if not ex2_path.is_file():
        return {"ok": True, "available": False}
    from pyrekordbox.anlz import AnlzFile
    ex2_file = AnlzFile.parse_file(str(ex2_path))
    pwv7 = ex2_file.get_tag("PWV7")  # 3-band detail, ~150 Hz
    pwv6 = ex2_file.get_tag("PWV6")  # 3-band preview, 1200 fixed buckets
    if pwv7 is None or pwv6 is None:
        return {"ok": True, "available": False}
    detail_low, detail_mid, detail_high = waveform_export.read_3band_entries(bytes(pwv7.content["entries"]))
    preview_low, preview_mid, preview_high = waveform_export.read_3band_entries(bytes(pwv6.content["entries"]))
    resolution_hz = waveform_export.PWV_DETAIL_HZ
    return {
        "ok": True, "available": True, "resolutionHz": resolution_hz, "durationSeconds": duration_seconds,
        "detail": {"low": detail_low, "mid": detail_mid, "high": detail_high},
        "preview": {"low": preview_low, "mid": preview_mid, "high": preview_high},
    }


# ------------------------------------------------------------------------------------------ user-defined libraries
# Purely organizational (custom name, created/renamed/deleted/assigned freely by the user) - NOT the old/new/dev
# `source` tag used everywhere above, which is a technical pipeline-provenance marker and is never touched here.
# See track_libraries.py's own module docstring. Every track key here is the same decision_key() scheme used
# throughout this file (Rekordbox ContentID, else `pha_<track_id>`). A library assignment survives a track
# migrating from track_id to content_id via the explicit tl.migrate_to_content_id(...) call in cmd_review_list
# below (mirroring rd.migrate_to_content_id); an assignment made before the track was even analyzed survives via
# track_registry_cli.py's own tl.migrate_registry_key(...) call once "Analizar" gives it a track_id. Neither step
# is automatic just because the key *scheme* matches - both migrations are real calls, not a side effect of this
# comment (2026-10-14: this comment used to claim the parity existed when no caller actually did it).
def cmd_library_list(req: dict) -> dict:
    doc = tl.list_libraries()
    return {"ok": True, "libraries": doc["libraries"], "assignments": doc["assignments"]}


def cmd_library_create(req: dict) -> dict:
    try:
        lib = tl.create_library(str(req.get("name") or ""))
    except ValueError as exc:
        raise ApiError("BAD_NAME", str(exc))
    return {"ok": True, "library": lib}


def cmd_library_rename(req: dict) -> dict:
    try:
        lib = tl.rename_library(str(req.get("id") or ""), str(req.get("name") or ""))
    except ValueError as exc:
        raise ApiError("BAD_NAME", str(exc))
    return {"ok": True, "library": lib}


def cmd_library_delete(req: dict) -> dict:
    library_id = str(req.get("id") or "")
    try:
        tl.delete_library(library_id)
    except ValueError as exc:
        raise ApiError("UNKNOWN_LIBRARY", str(exc))
    return {"ok": True, "id": library_id}


def cmd_library_assign(req: dict) -> dict:
    keys = req.get("keys")
    if not isinstance(keys, list) or not keys or not all(isinstance(k, str) for k in keys):
        raise ApiError("BAD_KEY", "Lista de tracks inválida.")
    library_id = req.get("libraryId")
    if library_id is not None and not isinstance(library_id, str):
        raise ApiError("BAD_LIBRARY", "Identificador de librería inválido.")
    try:
        moved = tl.assign(keys, library_id)
    except ValueError as exc:
        raise ApiError("BAD_ASSIGN", str(exc))
    return {"ok": True, "moved": moved, "libraryId": library_id}


def cmd_playlist_folders(req: dict) -> dict:
    """Existing Rekordbox PLAYLIST FOLDERS (DjmdPlaylist with Attribute==1), read-only, for the Settings target-
    playlist picker (2026-10-07, Discover "Fase 1" point 3) - never creates or writes anything. Same "needs
    Rekordbox closed" gate as every other bulk DjmdPlaylist scan in this file (cmd_unanalyzed_tracks, playlists_readonly)."""
    db, tables, pid = _open_db()
    try:
        available = not pid()
        if not available:
            return {"ok": True, "rekordboxOpen": True, "available": False, "folders": []}
        rows = db.session.query(tables.DjmdPlaylist).filter_by(Attribute=1).all()
        folders = sorted(({"id": str(r.ID), "name": r.Name} for r in rows), key=lambda f: f["name"].lower())
    finally:
        _close(db)
    return {"ok": True, "rekordboxOpen": bool(pid()), "available": True, "folders": folders}


def cmd_playlists(req: dict) -> dict:
    """Existing Rekordbox PLAYLISTS (DjmdPlaylist with Attribute==0, i.e. not a folder), read-only, for the
    Settings target-playlist picker (2026-10-07, Discover "Fase 2" point 1) - never creates or writes anything.
    Same "needs Rekordbox closed" gate as cmd_playlist_folders above."""
    db, tables, pid = _open_db()
    try:
        available = not pid()
        if not available:
            return {"ok": True, "rekordboxOpen": True, "available": False, "playlists": []}
        folders_by_id = {str(r.ID): r.Name for r in db.session.query(tables.DjmdPlaylist).filter_by(Attribute=1).all()}
        rows = db.session.query(tables.DjmdPlaylist).filter_by(Attribute=0).all()
        playlists = sorted(
            ({"id": str(r.ID), "name": r.Name, "folderId": str(r.ParentID) if r.ParentID != "root" else None,
              "folderName": folders_by_id.get(str(r.ParentID))} for r in rows),
            key=lambda p: ((p["folderName"] or "").lower(), p["name"].lower()),
        )
    finally:
        _close(db)
    return {"ok": True, "rekordboxOpen": bool(pid()), "available": True, "playlists": playlists}


COMMANDS = {"vocal-list": cmd_vocal_list, "vocal-answer": cmd_vocal_answer, "vocal-undo": cmd_vocal_undo, "vocal-audio-info": cmd_vocal_audio_info,
            "vocal-siblings": cmd_vocal_siblings, "vocal-batch-answer": cmd_vocal_batch_answer, "vocal-batch-undo": cmd_vocal_batch_undo,
            "vocal-policy": cmd_vocal_policy, "health": cmd_health, "status": cmd_status, "review-list": cmd_review_list, "preview": cmd_preview,
            "decision": cmd_decision, "vocal-mark-beat": cmd_vocal_mark_beat, "write": cmd_write,
            "delete-preview": cmd_delete_preview, "delete": cmd_delete, "forget-track": cmd_forget_track,
            "delete-preview-batch": cmd_delete_preview_batch, "delete-batch": cmd_delete_batch, "forget-batch": cmd_forget_batch,
            "waveform-3band": cmd_waveform_3band, "unanalyzed-tracks": cmd_unanalyzed_tracks,
            "question-list": cmd_question_list, "library-list": cmd_library_list, "library-create": cmd_library_create, "library-rename": cmd_library_rename,
            "library-delete": cmd_library_delete, "library-assign": cmd_library_assign, "playlist-folders": cmd_playlist_folders,
            "playlists": cmd_playlists}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        cmd = COMMANDS[argv[0]]
    except (IndexError, KeyError):
        print(json.dumps({"ok": False, "error": "BAD_COMMAND", "message": "Comando desconocido."}))
        return 2
    try:
        raw = sys.stdin.buffer.read().decode("utf-8").strip() if not sys.stdin.isatty() else ""
        result = cmd(json.loads(raw) if raw else {})
    except ApiError as exc:
        result = {"ok": False, "error": exc.code, "message": exc.message}
    except Exception as exc:  # never leak a traceback to the UI
        result = {"ok": False, "error": "INTERNAL", "message": f"Error interno: {str(exc)[:300]}"}
    print(json.dumps(result, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
