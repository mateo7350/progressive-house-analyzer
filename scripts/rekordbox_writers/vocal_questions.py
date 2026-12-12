"""Vocal doubt questions: where the system is unsure about the V bit of a quadrature, the USER decides.

Background: post_vocal_v2 (real-coverage rule R1, >= 0.40) met its protocol but with weak evidence (4 Jamendo tracks,
not EDM). Instead of swapping rules silently, every quadrature where the current rule (v1) and v2 disagree, or whose real
coverage falls in the DOUBT BAND, becomes a question. Answers ``si`` / ``no`` pin the V bit of that quadrature and win
over every automatic rule; ``no_se`` (or no answer) keeps the automatic result.

DOUBT BAND (defined on the DEV half of the Jamendo corpus only; HOLDOUT untouched): real coverage of the labeled DEV
windows (15.7 s, positive >= 25 % labeled vocal / negative < 5 %): the negatives reach up to 0.351 and the positives
start at 0.124 - that overlap is where the human labels mix. Rounded outward: [0.12, 0.36]. Below 0.10 there were no
positives (0 of 11) and above 0.40 no negatives (0 of 61). See output/vocal_doubt_band_v1.md.

Automatic result (what "no answer" means): NEW tracks -> v2; OLD library -> v1 (the stored bits, nothing changes) until
the user accepts v2 (data/vocal_answers/_policy.json).

Data is read from stored raw outputs only; the vocal model is never run and master.db is never touched here.
"""
from __future__ import annotations

import bisect
import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT, ROOT / "scripts" / "product", Path(__file__).resolve().parent):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import post_vocal_v2 as v2  # noqa: E402
import vocal_rule_v2_dryrun_v1 as dry  # noqa: E402  (state_runs / project_state_runs / canonical colours, unchanged logic)
from bar_positions import Locator, bar_pulse_label  # noqa: E402
from rhythm_jump_rule import rhythm_bits, rhythm_threshold  # noqa: E402,F401  (shared with the analyzer)
from rhythm_kick_floor import KICK_BARS_DIR, RHYTHM_RULE, load_kick_bars, rhythm_bits_with_kick  # noqa: E402,F401  (shared with the analyzer)
from melody_rule_v1 import MELODY_BARS_DIR, MELODY_RULE, load_melody_bars, melody_state, review_flags as melody_review_flags  # noqa: E402,F401
from rhythm_kick_floor import kick_filter_windows, load_other_bands, rhythm_edges_with_kick  # noqa: E402
from rhythm_jump_rule import RHYTHM_EDGE_MARGIN  # noqa: E402,F401

DOUBT_BAND = (0.12, 0.36)
ANSWERS_DIR = ROOT / "data" / "vocal_answers"
# "Preguntas" (2026-10-02): the same si/no/no_se mechanism for the Melody (Melody V1 tracks only) and Rhythm bits.
# Each kind has its own folder and fingerprint; "vocal" stays exactly as it always was.
MELODY_ANSWERS_DIR = ROOT / "data" / "melody_answers"
RHYTHM_ANSWERS_DIR = ROOT / "data" / "rhythm_answers"
KINDS = ("vocal", "melody", "rhythm")
LIBRARY = ROOT / "output" / "memory_cue_library_preparation_v1" / "full_frozen_hvr_v1"
NEW_LIBRARY = ROOT / "data" / "new_library_analysis"
RESPONSES = ("si", "no", "no_se")
SAFE_KEY = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
PROFILE_STEP = 0.25
DEFAULT_POLICY = {"old_library_auto_rule": "v1"}  # "v2" only after the user accepts it
COLOR_ES = {"GREEN": "verde", "AQUAMARINE": "aguamarina", "YELLOW": "amarillo", "BLUE": "azul", "PINK": "rosa", "PURPLE": "violeta", "ORANGE": "naranja", "RED": "rojo"}
AUDIO_EXTENSIONS = (".wav", ".mp3", ".flac", ".m4a", ".aiff", ".aif", ".ogg")


def answers_dir(directory: Path | str | None = None, kind: str = "vocal") -> Path:
    """The vocal-answers folder to read/write. ``None`` means the module-level ``ANSWERS_DIR``, looked up at CALL time
    rather than bound as a default argument at import time: pointing ``ANSWERS_DIR`` at a temp folder (as the tests do)
    therefore redirects EVERY read and write here, including export_labels() and the review_api handlers that call it.
    ``kind`` "melody"/"rhythm" -> MELODY_ANSWERS_DIR / RHYTHM_ANSWERS_DIR, looked up the same way."""
    if directory is not None:
        return Path(directory)
    if kind == "melody":
        return MELODY_ANSWERS_DIR
    if kind == "rhythm":
        return RHYTHM_ANSWERS_DIR
    return ANSWERS_DIR


_NATIVE_CACHE: dict[str, tuple[float, list[dict]]] = {}


# ------------------------------------------------------------------------------------------ contexts (IO)
def _load_native(path: Path, key: str | None = None) -> list[dict]:
    mtime = path.stat().st_mtime
    hit = _NATIVE_CACHE.get(str(path))
    if hit and hit[0] == mtime:
        return hit[1]
    payload = json.loads(path.read_text(encoding="utf-8"))
    native = payload["native"] if isinstance(payload, dict) else payload
    _NATIVE_CACHE[str(path)] = (mtime, native)
    return native


# ------------------------------------------------------------------------------------------ rhythm bit (jump rule + kick floor)
# The rule itself lives in scripts/product/rhythm_jump_rule.py + rhythm_kick_floor.py (shared with the New Library analyzer, which already
# stores its bits). Applied here to every context read, so analyses stored with the old fixed threshold (the frozen
# old library, and new tracks analyzed before 2026-09-29) are shown with it too. The stored bit stays available as
# ``rhythm_loaded_frozen``.
def with_rhythm_rule(quadratures: list[dict], kick_db: list[list[float]] | None = None) -> list[dict]:
    """Quadratures with ``rhythm_loaded`` from the current rule (the frozen bit kept as ``rhythm_loaded_frozen``):
    the kick floor (rhythm_kick_floor, 2026-09-30) when the track's per-bar kick values are given, else the plain jump
    rule. Rows without ``rhythm_activity`` (synthetic contexts) are returned untouched."""
    if not quadratures or any("rhythm_activity" not in q for q in quadratures):
        return quadratures
    bits = rhythm_bits_with_kick([float(q["rhythm_activity"]) for q in quadratures], kick_db)
    return [{**q, "rhythm_loaded_frozen": q.get("rhythm_loaded_frozen", q["rhythm_loaded"]), "rhythm_loaded": b} for q, b in zip(quadratures, bits)]


def rhythm_rule_changed(ctx: dict) -> bool:
    return any(q.get("rhythm_loaded_frozen", q["rhythm_loaded"]) != q["rhythm_loaded"] for q in ctx["quadratures"])


def plan_cue(c: dict) -> dict:
    """A projected cue in the plan shape. ``state_scheme`` is only present on Melody V1 (M/V/R) cues, so H/V/R cues
    keep exactly the shape (and decision fingerprint) they always had. ``is_first_section`` ("cue del inicio",
    2026-10-05) is only present on the track's very first cue - real colour/comment like any other, but excluded
    from the decision fingerprint (review_decisions.fingerprint) so it alone never invalidates an approval."""
    scheme = c.get("state_scheme")
    out = {"start_seconds": c["start_seconds"], "state_bits": c["state_bits"], "color_label": dry.label(c["state_bits"], scheme), "source_color_label": None}
    if scheme:
        out["state_scheme"] = scheme
    if c.get("is_first_section"):
        out["is_first_section"] = True
    return out


def base_cues(ctx: dict) -> list[dict]:
    """The track's proposed cues BEFORE any vocal answer, with the current rhythm rule: the stored (frozen) vocal bits,
    through the same projection the frozen library used. Same cue shape apply_to_plan() produces."""
    return [plan_cue(c) for c in cues_from_bits(ctx, [int(q["vocal"]) for q in ctx["quadratures"]])]


def has_melody(ctx: dict | None) -> bool:
    return bool(ctx and ctx.get("melody"))


def melody_flags(ctx: dict, bits: list[int], rhythm: list[int] | None = None) -> dict | None:
    """Melody V1 review windows (Posible confusión / Evidencia breve) for the final V (and R) bits; None without melody."""
    if not has_melody(ctx):
        return None
    st = melody_state(ctx["melody"], bits, [int(q["rhythm_loaded"]) for q in ctx["quadratures"]] if rhythm is None else list(rhythm))
    return melody_review_flags(st, ctx["quadratures"])


def _windows_from_bool(flagged: list[bool], quadratures: list[dict]) -> list[dict]:
    """Contiguous runs of ``flagged`` as {start_seconds, end_seconds, quadratures} windows - same shape
    rhythm_kick_floor.kick_filter_windows() and melody_rule_v1.review_flags() already use."""
    out, i = [], 0
    while i < len(flagged):
        if not flagged[i]:
            i += 1
            continue
        j = i
        while j < len(flagged) and flagged[j]:
            j += 1
        out.append({"start_seconds": float(quadratures[i]["start_seconds"]), "end_seconds": float(quadratures[j - 1]["end_seconds"]),
                    "quadratures": [int(quadratures[k]["quadrature"]) for k in range(i, j)]})
        i = j
    return out


def rhythm_review_flags(ctx: dict) -> dict | None:
    """Review windows for "Cambio de ritmo al borde" and "Posible filtro de kick" (docs/REVIEW_FLAGS_HUMAN_EAR_V1.md) -
    computed from the track's own rhythm activity/kick evidence, independent of any current Preguntas-Ritmo answer
    (same spirit as melody's confusion/brief: these describe how marginal the AUTOMATIC evidence was, not whether the
    user already decided). None when the track has no rhythm_activity at all (synthetic/incomplete contexts)."""
    qs = ctx.get("quadratures") or []
    if not qs or any("rhythm_activity" not in q for q in qs):
        return None
    activity = [float(q["rhythm_activity"]) for q in qs]
    folder = Path(ctx["native_path"]).parent if ctx.get("source") == "new" and ctx.get("native_path") else None
    kick_db = load_kick_bars(context_key(ctx), qs, folder)
    edge = _windows_from_bool(rhythm_edges_with_kick(activity, kick_db), qs)
    kick_filter = []
    if kick_db is not None:
        other_bands = load_other_bands(context_key(ctx), qs, folder)
        kick_filter = kick_filter_windows(qs, kick_db, other_bands, activity)
    return {"edge": edge, "kick_filter": kick_filter}


# old_contexts/new_contexts still bind their default paths at import time. Reviewed 2026-09-27 and accepted as low
# risk: they only read. See docs/PATH_DEFAULTS_AUDIT_V1.md.
def old_contexts(library: Path = LIBRARY) -> list[dict]:
    summary = json.loads((library / "summary.json").read_text(encoding="utf-8"))
    out = []
    for tr in summary["tracks"]:
        raw = library / "vocal" / f"{tr['audio_sha256']}.json"
        if raw.is_file():
            ctx = {"content_id": str(tr["content_id"]), "track_id": None, "track": tr["track"], "path": tr["path"], "source": "old",
                   "audio_sha256": tr["audio_sha256"], "quadratures": with_rhythm_rule(tr["quadratures"], load_kick_bars(str(tr["content_id"]), tr["quadratures"])), "native_path": raw}
            out.append(_with_melody(ctx))
    return out


def old_contexts_unreadable(library: Path = LIBRARY) -> list[dict]:
    """docs/PENDIENTES.md (2026-10-02): the tracks old_contexts() silently drops because its vocal-scores file could
    not be read (missing, moved, a disk that isn't attached, a path too long for this machine - see the doc for how
    this was first found). Read-only; never raises - a track whose own fields are missing/malformed is still listed
    with whatever it has, since the whole POINT is to never hide a failure the way the original code did."""
    summary = json.loads((library / "summary.json").read_text(encoding="utf-8"))
    out = []
    for tr in summary["tracks"]:
        raw = library / "vocal" / f"{tr.get('audio_sha256')}.json"
        if raw.is_file():
            continue
        reason = "No se encuentra el archivo de voz" if not raw.exists() else "El archivo de voz no se puede leer"
        out.append({"content_id": str(tr.get("content_id")), "track": tr.get("track"), "path": tr.get("path"), "reason": f"{reason} ({raw})."})
    return out


def _with_melody(ctx: dict) -> dict:
    """Attaches the stored Melody V1 evidence (only when it exists for this exact quadrature grid). Without it the
    context is returned untouched and the track keeps the Harmony bit everywhere."""
    melody = load_melody_bars(context_key(ctx), ctx["quadratures"])
    return {**ctx, "melody": melody} if melody is not None else ctx


def new_contexts(root: Path = NEW_LIBRARY) -> list[dict]:
    out = []
    if not root.is_dir():
        return out
    for folder in sorted(root.iterdir()):
        timeline, native, summary = folder / "three_bit_timeline.json", folder / "vocal_native.json", folder / "summary.json"
        if not (timeline.is_file() and native.is_file() and summary.is_file()):
            continue
        s = json.loads(summary.read_text(encoding="utf-8"))
        tid = s.get("track_id") or folder.name
        qs = json.loads(timeline.read_text(encoding="utf-8"))["quadratures"]
        ctx = {"content_id": None, "track_id": tid, "track": Path(s["audio_path"]).stem, "path": s["audio_path"], "source": "new",
               "audio_sha256": None, "quadratures": with_rhythm_rule(qs, load_kick_bars(f"pha_{tid}", qs, folder)), "native_path": native,
               # Only set when THIS run's own analyze_new_library_track_v1.py attempted the chained Melody/other-bands
               # stages and that attempt failed - absent (not "FAILED") for a track analysed before this feature
               # existed, so an already-analysed track's flags never change just because this field is now read.
               "melody_evidence_status": (s.get("melody") or {}).get("status"), "other_bands_status": (s.get("other_bands") or {}).get("status")}
        out.append(_with_melody(ctx))
    return out


def context_key(ctx: dict) -> str:
    return ctx["content_id"] or f"pha_{ctx['track_id']}"


def new_library_native_file(audio_path: str | None, root: Path | None = None) -> Path | None:
    """The stored vocal scores of a track analysed through Discover: the analysis folder whose summary names this
    audio file. None when there is none (or it holds no scores)."""
    root = Path(NEW_LIBRARY if root is None else root)
    if not audio_path or not root.is_dir():
        return None
    want = _path_key(audio_path)
    for folder in sorted(root.iterdir()):
        native, summary = folder / "vocal_native.json", folder / "summary.json"
        if not (native.is_file() and summary.is_file()):
            continue
        try:
            if _path_key(json.loads(summary.read_text(encoding="utf-8"))["audio_path"]) == want and _load_native(native):
                return native
        except (OSError, ValueError, KeyError, TypeError):
            continue  # a half-written or damaged folder is not this track's evidence
    return None


def _path_key(path: str) -> str:
    return str(path).replace("\\", "/").casefold()


def native_scores(audio_sha256: str | None, audio_path: str | None, library: Path | None = None,
                  new_root: Path | None = None) -> list[dict] | None:
    """THE reader of a track's raw vocal scores, wherever they were stored: the old library's cache (by audio content)
    or the Discover analysis of that audio file. Both come from the same detector (run_vocal_specialist_keums, same
    weights), so they are interchangeable. None = this track has no voice evidence."""
    if audio_sha256:
        old = Path(LIBRARY if library is None else library) / "vocal" / f"{audio_sha256}.json"
        if old.is_file():
            return _load_native(old)
    new = new_library_native_file(audio_path, new_root)
    return _load_native(new) if new is not None else None


def native_of(ctx: dict) -> list[dict]:
    return ctx["native"] if "native" in ctx else _load_native(Path(ctx["native_path"]))


def fingerprint(ctx: dict) -> str:
    """Identity of the raw vocal scores + the quadrature grid the questions refer to. If either changes, answers go stale."""
    h = hashlib.sha256()
    h.update(str(ctx.get("audio_sha256")).encode())
    for f in native_of(ctx):
        h.update(f"{float(f['time_start']):.3f}:{float(f['vocal_score']):.4f};".encode())
    for q in ctx["quadratures"]:
        h.update(f"{q['quadrature']}:{float(q['start_seconds']):.3f}-{float(q['end_seconds']):.3f};".encode())
    return h.hexdigest()


# ------------------------------------------------------------------------------------------ pure logic
def mm_ss(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 60}:{s % 60:02d}"


def quadrature_facts(ctx: dict) -> list[dict]:
    """Per quadrature: real coverage, scores, the stored/current bit (v1), the v2 bit, and whether it is doubtful."""
    native = native_of(ctx)
    starts = v2.frame_starts(native)
    ends = [float(f["time_end"]) for f in native]
    # Frames are sorted by time (real_coverage relies on it too), so the frames overlapping a quadrature - time_end > s
    # and time_start < e - form one contiguous run, found by bisection instead of scanning every frame of the track
    # for every quadrature. Unsorted frames (never seen in real data) fall back to the full scan: same result.
    sorted_frames = all(a <= b for a, b in zip(starts, starts[1:])) and all(a <= b for a, b in zip(ends, ends[1:]))
    lo, hi = DOUBT_BAND
    facts = []
    for q in ctx["quadratures"]:
        s, e = float(q["start_seconds"]), float(q["end_seconds"])
        cov = v2.real_coverage(native, s, e, starts=starts)
        if sorted_frames:
            overlapping = native[bisect.bisect_right(ends, s):bisect.bisect_left(starts, e)]
        else:
            overlapping = [f for f in native if float(f["time_end"]) > s and float(f["time_start"]) < e]
        scores = [float(f["vocal_score"]) for f in overlapping]
        v1 = int(q["vocal"])
        v2_bit = int(cov >= v2.MIN_REAL_COVERAGE)
        in_band = lo <= cov <= hi
        reasons = (["Las dos reglas no coinciden."] if v1 != v2_bit else []) + (["La voz detectada es dudosa."] if in_band else [])
        facts.append({"quadrature": int(q["quadrature"]), "start_seconds": s, "end_seconds": e, "coverage": round(cov, 4), "v1": v1, "v2": v2_bit,
                      "mean_score": round(sum(scores) / len(scores), 4) if scores else 0.0, "max_score": round(max(scores), 4) if scores else 0.0,
                      "in_band": in_band, "doubtful": v1 != v2_bit or in_band, "reasons": reasons})
    return facts


_FACTS_CACHE: dict[tuple, tuple[list[dict], str]] = {}


def cached_facts_and_fingerprint(ctx: dict) -> tuple[list[dict], str]:
    """quadrature_facts(ctx) + fingerprint(ctx), memoized on exactly what they are computed from: the native vocal
    file (path + mtime), the quadrature grid (number, start, end, v1 bit) and audio_sha256. A long-lived worker thus
    stops re-scoring every track on every review-list; any change of those inputs recomputes. READ-ONLY result
    (shared between calls): callers must not mutate it. Contexts carrying their native scores inline are not cached."""
    if "native" in ctx:
        return quadrature_facts(ctx), fingerprint(ctx)
    path = Path(ctx["native_path"])
    key = (str(path), path.stat().st_mtime_ns, str(ctx.get("audio_sha256")),
           tuple((q["quadrature"], q["start_seconds"], q["end_seconds"], q["vocal"]) for q in ctx["quadratures"]))
    hit = _FACTS_CACHE.get(key)
    if hit is None:
        hit = _FACTS_CACHE[key] = (quadrature_facts(ctx), fingerprint(ctx))
    return hit


def auto_bits(ctx: dict, facts: list[dict], policy: dict | None = None) -> list[int]:
    """The automatic result: new tracks -> v2; old library -> v1 until the user accepts v2."""
    use_v2 = ctx["source"] == "new" or (policy or DEFAULT_POLICY).get("old_library_auto_rule") == "v2"
    return [f["v2"] if use_v2 else f["v1"] for f in facts]


def apply_answers(auto: list[int], facts: list[dict], answers: dict[int, str]) -> list[int]:
    """si -> 1, no -> 0 (win over any rule); no_se / no answer -> the automatic bit."""
    bits = list(auto)
    for i, f in enumerate(facts):
        r = answers.get(f["quadrature"])
        if r == "si":
            bits[i] = 1
        elif r == "no":
            bits[i] = 0
    return bits


def cues_from_bits(ctx: dict, bits: list[int], rhythm: list[int] | None = None, melody_answers: dict[int, str] | None = None) -> list[dict]:
    """Timeline -> state runs -> project_state_runs -> cues with canonical colours.

    ``bits`` = final V bits. ``rhythm`` = final R bits (the current rule with the user's rhythm answers applied); None
    = the context's own R bits. Order (2026-10-02): Rhythm answers -> Voice answers -> the Melody rule, which uses
    those final V and R (its hole rule depends on them) -> Melody answers (``melody_answers``, {quadrature: si/no/no_se}).

    Melody V1: a track WITH stored melody evidence uses M/V/R and the Melody colour table; its "Evidencia breve"
    quadratures are protected from compression. A track without it keeps H/V/R exactly as before."""
    return dry.project(state_rows(ctx, bits, rhythm, melody_answers))


def state_rows(ctx: dict, bits: list[int], rhythm: list[int] | None = None, melody_answers: dict[int, str] | None = None) -> list[dict]:
    """One row per quadrature with its final ``state_bits`` - exactly what cues_from_bits() projects into cues."""
    rbits = [int(q["rhythm_loaded"]) for q in ctx["quadratures"]] if rhythm is None else [int(r) for r in rhythm]
    rows = []
    if has_melody(ctx):
        st = melody_state(ctx["melody"], list(bits), rbits)
        m = apply_answers(st["m"], ctx["quadratures"], melody_answers or {})
        brief = set(st["brief"])
        for i, (q, b, r) in enumerate(zip(ctx["quadratures"], bits, rbits)):
            row = {**q, "vocal": b, "rhythm_loaded": r, "melody": m[i], "state_bits": f"{m[i]}{b}{r}", "state_scheme": "MVR"}
            if i in brief:
                row["protected"] = True
            rows.append(row)
        return rows
    for q, b, r in zip(ctx["quadratures"], bits, rbits):
        rows.append({**q, "vocal": b, "state_bits": f"{q['harmonic']}{b}{r}"})
    return rows


def quadrature_states(ctx: dict, policy: dict | None = None) -> list[dict]:
    """Read-only: the final state of EVERY quadrature (current rules + every current answer), as state_rows(). The
    same bits effective_state() builds its cues from, through the cached facts so one track is cheap to ask for."""
    facts, fp = cached_facts_and_fingerprint(ctx)
    applied = valid_answers(load_answers(context_key(ctx)), fp)[0]
    bits = apply_answers(auto_bits(ctx, facts, policy if policy is not None else load_policy()), facts, applied)
    rhythm = apply_answers([int(q["rhythm_loaded"]) for q in ctx["quadratures"]], ctx["quadratures"], kind_answers(ctx, "rhythm")[0])
    return state_rows(ctx, bits, rhythm, kind_answers(ctx, "melody")[0] if has_melody(ctx) else {})


def diff_cues(before: list[dict], after: list[dict]) -> list[dict]:
    b = {c["quadrature"]: c for c in before}
    a = {c["quadrature"]: c for c in after}
    changes = []
    def lab(c: dict) -> str:
        return dry.label(c["state_bits"], c.get("state_scheme"))
    for q in sorted(set(a) | set(b)):
        if q in b and q not in a:
            changes.append({"kind": "removed", "quadrature": q, "time_seconds": b[q]["start_seconds"], "before": lab(b[q]), "after": None})
        elif q in a and q not in b:
            changes.append({"kind": "added", "quadrature": q, "time_seconds": a[q]["start_seconds"], "before": None, "after": lab(a[q])})
        elif a[q]["state_bits"] != b[q]["state_bits"] or a[q].get("state_scheme") != b[q].get("state_scheme"):
            changes.append({"kind": "recolored", "quadrature": q, "time_seconds": a[q]["start_seconds"], "before": lab(b[q]), "after": lab(a[q])})
    return changes


def impact_text(answer: str, changes: list[dict], same_as_current: bool) -> str:
    word = "Sí" if answer == "si" else "No"
    if same_as_current:
        return f"Si respondés {word}, no cambia nada: es lo que ya se usa."
    if not changes:
        return f"Si respondés {word}, no cambia ningún cue."
    parts = []
    for c in changes[:3]:
        when = mm_ss(c["time_seconds"])
        if c["kind"] == "recolored":
            parts.append(f"el cue de {when} pasa a {COLOR_ES[c['after']]}")
        elif c["kind"] == "added":
            parts.append(f"se agrega un cue {COLOR_ES[c['after']]} en {when}")
        else:
            parts.append(f"se quita el cue {COLOR_ES[c['before']]} de {when}")
    extra = f" y {len(changes) - 3} cambios más" if len(changes) > 3 else ""
    return f"Si respondés {word}, " + "; ".join(parts) + extra + "."


def answer_impact(ctx: dict, facts: list[dict], current_bits: list[int], quadrature: int, *, rhythm: list[int] | None = None,
                  melody_answers: dict[int, str] | None = None) -> dict:
    """What each answer would do to the cues, relative to the bits in use right now (with the current rhythm and
    melody answers, so the preview matches what applying it really does)."""
    idx = next(i for i, f in enumerate(facts) if f["quadrature"] == quadrature)
    before = cues_from_bits(ctx, current_bits, rhythm=rhythm, melody_answers=melody_answers)
    out = {}
    for ans, bit in (("si", 1), ("no", 0)):
        bits = list(current_bits)
        bits[idx] = bit
        after = cues_from_bits(ctx, bits, rhythm=rhythm, melody_answers=melody_answers)
        changes = diff_cues(before, after)
        out[ans] = {"cuesBefore": len(before), "cuesAfter": len(after), "sameAsCurrent": current_bits[idx] == bit, "changes": [
            {"kind": c["kind"], "quadrature": c["quadrature"], "timeMs": round(c["time_seconds"] * 1000), "timeLabel": mm_ss(c["time_seconds"]), "before": c["before"], "after": c["after"]} for c in changes],
            "text": impact_text(ans, changes, current_bits[idx] == bit)}
    return out


def score_profile(native: list[dict], t0: float, t1: float, step: float = PROFILE_STEP) -> list[float]:
    """Mean native score per ``step`` seconds (for the mini chart)."""
    out, t = [], t0
    frames = [(float(f["time_start"]), float(f["time_end"]), float(f["vocal_score"])) for f in native if float(f["time_end"]) > t0 and float(f["time_start"]) < t1]
    while t < t1:
        sel = [s for a, b, s in frames if b > t and a < t + step]
        out.append(round(sum(sel) / len(sel), 3) if sel else 0.0)
        t += step
    return out


# ------------------------------------------------------------------------------------------ same-track similarity
# For "apply this answer to the other doubtful quadratures of this track", a similar-shaped one is suggested first.
# Measure: Pearson correlation of each quadrature's own native vocal-score curve, resampled to SIMILARITY_BINS equal
# bins of ITS OWN span (so two quadratures of slightly different length are still compared position-for-position,
# start to end). This reuses the same raw scores as the mini chart (score_profile); no new model, no MFCC/chroma
# available in the stored raw outputs, so the score curve itself is the "simple, already available" signal.
#
# Threshold picked by measuring every same-track pair of doubtful quadratures across the 118-track old library
# (1057 pairs, 65 tracks with >=2 doubtful quadratures each): min -0.65, median 0.25, p75 0.62, p90 0.85, max 0.99.
# 0.75 sits between p75 and p90 - past "somewhat alike by chance", still catching pairs whose score-curve shape
# visibly repeats (a chorus/hook rhythmic pattern recurring). It is a display-ordering cue only (never a gate on
# what the user can batch): of the 361 doubtful quadratures found in that same library, 349 have >=1 other doubtful
# quadrature in the same track (so the batch button can appear) and 164 have >=1 candidate at/above this threshold.
SIMILARITY_BINS = 16
SIMILARITY_THRESHOLD = 0.75


def score_profile_bins(native: list[dict], start: float, end: float, bins: int = SIMILARITY_BINS) -> list[float]:
    """Mean native score in each of ``bins`` equal slices of [start, end) - a fixed-length shape vector."""
    if end <= start or not native:
        return [0.0] * bins
    width = (end - start) / bins
    sums, counts = [0.0] * bins, [0] * bins
    for f in native:
        center = (float(f["time_start"]) + float(f["time_end"])) / 2
        if start <= center < end:
            idx = min(bins - 1, int((center - start) / width))
            sums[idx] += float(f["vocal_score"])
            counts[idx] += 1
    return [sums[i] / counts[i] if counts[i] else 0.0 for i in range(bins)]


def pearson(a: list[float], b: list[float]) -> float:
    """Pearson correlation of two equal-length vectors; 0.0 for degenerate (empty/constant) input."""
    n = len(a)
    if n == 0 or n != len(b):
        return 0.0
    ma, mb = sum(a) / n, sum(b) / n
    da, db = [x - ma for x in a], [x - mb for x in b]
    num = sum(x * y for x, y in zip(da, db))
    den = (sum(x * x for x in da) * sum(y * y for y in db)) ** 0.5
    return num / den if den > 0 else 0.0


def similarity(native: list[dict], fact_a: dict, fact_b: dict) -> float:
    va = score_profile_bins(native, fact_a["start_seconds"], fact_a["end_seconds"])
    vb = score_profile_bins(native, fact_b["start_seconds"], fact_b["end_seconds"])
    return round(pearson(va, vb), 4)


def sibling_candidates(ctx: dict, facts: list[dict], quadrature: int, *, directory: Path | None = None) -> list[dict]:
    """Other quadratures of THIS track worth batch-applying the same answer to: still doubtful and still pending
    (no answer, or a stale one), excluding ``quadrature`` itself. Sorted most-similar-first."""
    directory = answers_dir(directory)
    native = native_of(ctx)
    fp = fingerprint(ctx)
    doc = load_answers(context_key(ctx), directory)
    applied, stale = valid_answers(doc, fp)
    origin = next((f for f in facts if f["quadrature"] == quadrature), None)
    if origin is None:
        return []
    out = []
    for f in facts:
        if f["quadrature"] == quadrature or not f["doubtful"]:
            continue
        if f["quadrature"] in applied and f["quadrature"] not in stale:
            continue  # already has a current answer: not a "pending doubt" any more
        r = similarity(native, origin, f)
        out.append({"quadrature": f["quadrature"], "start_seconds": f["start_seconds"], "end_seconds": f["end_seconds"],
                    "coverage": f["coverage"], "correlation": r, "similar": r >= SIMILARITY_THRESHOLD})
    out.sort(key=lambda x: (-x["similar"], -x["correlation"], x["quadrature"]))
    return out


# ------------------------------------------------------------------------------------------ answers (IO)
def _answers_file(content_key: str, directory: Path) -> Path:
    if not SAFE_KEY.match(content_key):
        raise ValueError(f"unsafe key: {content_key!r}")
    return Path(directory) / f"{content_key}.json"


def load_answers(content_key: str, directory: Path | None = None, kind: str = "vocal") -> dict:
    directory = answers_dir(directory, kind)
    p = _answers_file(content_key, directory)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {"content_id": content_key, "track": None, "answers": [], "history": []}


def valid_answers(doc: dict, current_fp: str) -> tuple[dict[int, str], list[int]]:
    """({quadrature: respuesta} that are applied, [quadratures whose answer is STALE - kept but not applied])."""
    applied, stale = {}, []
    for a in doc.get("answers", []):
        if a.get("fingerprint") == current_fp:
            applied[int(a["quadrature"])] = a["respuesta"]
        else:
            stale.append(int(a["quadrature"]))
    return applied, stale


def save_answer(ctx: dict, quadrature: int, respuesta: str, directory: Path | None = None, now: datetime | None = None, kind: str = "vocal") -> dict:
    directory = answers_dir(directory, kind)
    if respuesta not in RESPONSES:
        raise ValueError("Respuesta inválida (sí, no o no sé).")
    if kind == "vocal":
        facts = {f["quadrature"]: f for f in quadrature_facts(ctx)}
    else:
        _check_kind(ctx, kind)
        facts = {int(q["quadrature"]): {"start_seconds": float(q["start_seconds"]), "end_seconds": float(q["end_seconds"])} for q in ctx["quadratures"]}
    if quadrature not in facts:
        raise ValueError("Esa cuadratura no existe.")
    key = context_key(ctx)
    doc = load_answers(key, directory)
    f = facts[quadrature]
    entry = {"quadrature": quadrature, "cuadrante": {"start_seconds": round(f["start_seconds"], 3), "end_seconds": round(f["end_seconds"], 3)},
             "respuesta": respuesta, "answered_at": (now or datetime.now(timezone.utc)).isoformat(), "fingerprint": kind_fingerprint(ctx, kind)}
    doc["content_id"], doc["track"] = key, ctx["track"]
    old = [a for a in doc["answers"] if int(a["quadrature"]) == quadrature]
    doc.setdefault("history", []).extend({**a, "replaced_at": entry["answered_at"]} for a in old)
    doc["answers"] = [a for a in doc["answers"] if int(a["quadrature"]) != quadrature] + [entry]
    doc["answers"].sort(key=lambda a: int(a["quadrature"]))
    Path(directory).mkdir(parents=True, exist_ok=True)
    _answers_file(key, directory).write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return entry


def undo_answer(ctx: dict, quadrature: int, directory: Path | None = None, now: datetime | None = None, kind: str = "vocal") -> bool:
    """Removes the answer (kept in ``history``); returns whether there was one."""
    directory = answers_dir(directory, kind)
    key = context_key(ctx)
    doc = load_answers(key, directory)
    gone = [a for a in doc["answers"] if int(a["quadrature"]) == quadrature]
    if not gone:
        return False
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    doc.setdefault("history", []).extend({**a, "undone_at": stamp} for a in gone)
    doc["answers"] = [a for a in doc["answers"] if int(a["quadrature"]) != quadrature]
    _answers_file(key, directory).write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")
    return True


def load_policy(directory: Path | None = None) -> dict:
    directory = answers_dir(directory)
    p = Path(directory) / "_policy.json"
    return {**DEFAULT_POLICY, **(json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {})}


def save_policy(rule: str, directory: Path | None = None) -> dict:
    directory = answers_dir(directory)
    if rule not in ("v1", "v2"):
        raise ValueError("Regla inválida.")
    Path(directory).mkdir(parents=True, exist_ok=True)
    policy = {"old_library_auto_rule": rule, "accepted_at": datetime.now(timezone.utc).isoformat()}
    (Path(directory) / "_policy.json").write_text(json.dumps(policy, indent=2), encoding="utf-8")
    return policy


def export_labels(contexts: list[dict], directory: Path | None = None) -> Path:
    """data/vocal_answers/labels_export.csv - every answer as a human label for future validation."""
    directory = answers_dir(directory)
    rows = []
    for ctx in contexts:
        rows += _label_rows(ctx, directory)
    return _write_labels(directory, rows)


LABEL_FIELDS = ["track", "cuadrante", "respuesta", "cobertura", "score", "content_id", "answered_at"]


def _label_rows(ctx: dict, directory: Path) -> list[dict]:
    doc = load_answers(context_key(ctx), directory)
    if not doc["answers"]:
        return []
    facts = {f["quadrature"]: f for f in quadrature_facts(ctx)}
    rows = []
    for a in doc["answers"]:
        f = facts.get(int(a["quadrature"]))
        if f:
            rows.append({"track": ctx["track"], "cuadrante": f"{a['quadrature']} ({mm_ss(f['start_seconds'])}-{mm_ss(f['end_seconds'])})", "respuesta": a["respuesta"],
                         "cobertura": f["coverage"], "score": f["mean_score"], "content_id": context_key(ctx), "answered_at": a["answered_at"]})
    return rows


def _write_labels(directory: Path, rows: list[dict]) -> Path:
    out = Path(directory) / "labels_export.csv"
    Path(directory).mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=LABEL_FIELDS)
        w.writeheader()
        w.writerows(rows)
    return out


def export_labels_for(ctx: dict, contexts: list[dict], directory: Path | None = None) -> Path:
    """Same file export_labels(contexts) would write, but after a change to ONE track (``ctx``) only that track's rows
    are recomputed; every other track's rows are copied from the current file. Falls back to the full export whenever
    the current file cannot be trusted to equal a full regeneration for the other tracks: missing/other header, rows
    of an unknown track or out of the ``contexts`` order, a repeated track key, or rows that no longer match another
    track's answers file (quadrature, answer, time)."""
    directory = answers_dir(directory)
    keys = [context_key(c) for c in contexts]
    target = context_key(ctx)
    out = Path(directory) / "labels_export.csv"
    if len(set(keys)) != len(keys) or target not in keys or not out.is_file():
        return export_labels(contexts, directory)
    with out.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != LABEL_FIELDS:
            return export_labels(contexts, directory)
        current = list(reader)
    by_key: dict[str, list[dict]] = {}
    order: list[str] = []
    for r in current:
        k = r["content_id"]
        if k not in by_key:
            by_key[k] = []
            order.append(k)
        elif order[-1] != k:  # rows of one track not contiguous
            return export_labels(contexts, directory)
        by_key[k].append(r)
    position = {k: i for i, k in enumerate(keys)}
    if any(k not in position for k in order) or [position[k] for k in order] != sorted(position[k] for k in order):
        return export_labels(contexts, directory)
    for k in keys:
        if k == target:
            continue
        answers = load_answers(k, directory)["answers"]
        want = [(str(a["quadrature"]), a["respuesta"], a["answered_at"]) for a in answers]
        have = [(r["cuadrante"].split(" ", 1)[0], r["respuesta"], r["answered_at"]) for r in by_key.get(k, [])]
        if want != have:
            return export_labels(contexts, directory)
    rows = []
    for k in keys:
        rows += _label_rows(ctx, directory) if k == target else by_key.get(k, [])
    return _write_labels(directory, rows)


# ------------------------------------------------------------------------------------------ effective cues for a plan
def effective_state(ctx: dict, directory: Path | None = None, policy: dict | None = None) -> dict:
    """Facts, automatic bits, applied answers, final bits and cues of one track."""
    directory = answers_dir(directory)
    facts = quadrature_facts(ctx)
    fp = fingerprint(ctx)
    doc = load_answers(context_key(ctx), directory)
    applied, stale = valid_answers(doc, fp)
    auto = auto_bits(ctx, facts, policy if policy is not None else load_policy(directory))
    bits = apply_answers(auto, facts, applied)
    # Rhythm and Melody answers (their own folders/fingerprints). Without any, rhythm == the context's R bits and
    # melody_applied == {} - exactly the cues this function always returned.
    rhythm_applied = kind_answers(ctx, "rhythm")[0]
    rhythm = apply_answers([int(q["rhythm_loaded"]) for q in ctx["quadratures"]], ctx["quadratures"], rhythm_applied)
    melody_applied = kind_answers(ctx, "melody")[0] if has_melody(ctx) else {}
    return {"facts": facts, "fingerprint": fp, "doc": doc, "applied": applied, "stale": stale, "auto": auto, "bits": bits,
            "rhythm": rhythm, "rhythm_applied": rhythm_applied, "melody_applied": melody_applied,
            "cues": cues_from_bits(ctx, bits, rhythm=rhythm, melody_answers=melody_applied)}



def build_questions(ctx: dict, *, grid: list[dict] | None = None, directory: Path | None = None, policy: dict | None = None, pad: float = 3.0) -> list[dict]:
    """All doubtful quadratures of a track as ready-to-show questions (answered ones included, flagged)."""
    directory = answers_dir(directory)
    st = effective_state(ctx, directory, policy)
    loc = Locator(grid) if grid else None
    native = native_of(ctx)
    answers_by_q = {int(a["quadrature"]): a for a in st["doc"]["answers"]}
    out = []
    for f in st["facts"]:
        answered = answers_by_q.get(f["quadrature"])
        if not (f["doubtful"] or answered):
            continue
        s, e = f["start_seconds"], f["end_seconds"]
        sp, ep = (loc.locate(s * 1000), loc.locate(e * 1000)) if loc else (None, None)
        t0 = max(0.0, s - pad)
        out.append({
            "id": f"{context_key(ctx)}:{f['quadrature']}", "contentId": context_key(ctx), "track": ctx["track"], "source": ctx["source"], "quadrature": f["quadrature"],
            "startMs": round(s * 1000), "endMs": round(e * 1000), "startLabel": bar_pulse_label(sp["bar"], sp["pulse"]) if sp else mm_ss(s), "endLabel": bar_pulse_label(ep["bar"], ep["pulse"]) if ep else mm_ss(e),
            "coverage": f["coverage"], "meanScore": f["mean_score"], "maxScore": f["max_score"], "v1": f["v1"], "v2": f["v2"], "inBand": f["in_band"], "reasons": f["reasons"],
            "autoBit": st["auto"][f["quadrature"] - 1] if f["quadrature"] - 1 < len(st["auto"]) else None,
            "answer": answered["respuesta"] if answered else None, "answerStale": f["quadrature"] in st["stale"], "answeredAt": answered["answered_at"] if answered else None,
            "impact": answer_impact(ctx, st["facts"], apply_answers(st["auto"], st["facts"], {q: r for q, r in st["applied"].items() if q != f["quadrature"]}), f["quadrature"],
                                    rhythm=st["rhythm"], melody_answers=st["melody_applied"]),
            "profile": {"t0": round(t0, 3), "step": PROFILE_STEP, "scores": score_profile(native, t0, e + pad), "threshold": v2.THRESHOLD, "quadStart": round(s, 3), "quadEnd": round(e, 3)},
        })
    return out


# ------------------------------------------------------------------------------------------ Melody / Rhythm questions
# "Preguntas" (2026-10-02): the same si/no/no_se mechanism as Vocales, for the M bit (Melody V1 tracks) and the R bit.
# Answers live in MELODY_ANSWERS_DIR / RHYTHM_ANSWERS_DIR with the same JSON shape as the vocal ones; each kind has
# its own fingerprint, so an answer goes stale (kept, not applied) when the data it was given on changes. Questions
# are only asked where there is a real doubt: Melody -> the "Evidencia breve" window or "Posible confusión";
# Rhythm -> a flip "al borde" (rhythm_jump_rule.rhythm_edges, docs/REVIEW_FLAGS_HUMAN_EAR_V1.md).
MELODY_REASON_TEXT = {
    "breve": "Evidencia breve de melodía: una sola cuadratura con melodía, o vecina de una con algo de melodía.",
    "grave": "La melodía detectada es muy grave: puede ser el bajo.",
    "nota_fija": "Casi toda en la misma nota: puede ser un riff o una nota sostenida, no una melodía.",
    "debil": "Muy poca melodía detectada en esta cuadratura.",
}
RHYTHM_REASON_TEXT = {
    "edge": "El ritmo cambia por muy poco en esta cuadratura: escuchá si el cambio es real.",
    "kick_filter": "El kick baja de a poco pero hats y shakers siguen: puede ser un filtro, no una caída real.",
}


def _check_kind(ctx: dict, kind: str) -> None:
    if kind not in KINDS:
        raise ValueError("Tipo de pregunta inválido.")
    if kind == "melody" and not has_melody(ctx):
        raise ValueError("Este track no tiene melodía calculada.")


def kind_fingerprint(ctx: dict, kind: str) -> str:
    """Identity of what an answer of ``kind`` was given on. "vocal" = fingerprint() (unchanged). "melody" = the stored
    melody evidence + grid. "rhythm" = rhythm activity + current R bits (rule + kick floor) + grid."""
    if kind == "vocal":
        return fingerprint(ctx)
    h = hashlib.sha256()
    h.update(f"{kind};{ctx.get('audio_sha256')};".encode())
    for q in ctx["quadratures"]:
        h.update(f"{q['quadrature']}:{float(q['start_seconds']):.3f}-{float(q['end_seconds']):.3f};".encode())
    if kind == "melody":
        h.update(json.dumps((ctx.get("melody") or {}).get("quadratures"), sort_keys=True).encode())
    else:
        for q in ctx["quadratures"]:
            h.update(f"{float(q.get('rhythm_activity', 0.0)):.4f}:{int(q['rhythm_loaded'])};".encode())
    return h.hexdigest()


def kind_answers(ctx: dict, kind: str) -> tuple[dict[int, str], list[int], dict]:
    """(applied {quadrature: respuesta}, stale quadratures, the answers doc) of ``kind`` for this track."""
    doc = load_answers(context_key(ctx), kind=kind)
    if not doc.get("answers"):
        return {}, [], doc
    applied, stale = valid_answers(doc, kind_fingerprint(ctx, kind))
    return applied, stale, doc


def has_answer_files(content_key: str) -> bool:
    """True if this track has an answers file of any kind (vocal, melody or rhythm)."""
    return any(_answers_file(content_key, answers_dir(kind=k)).is_file() for k in KINDS)


def rhythm_edge_quadratures(ctx: dict) -> list[bool]:
    """Per quadrature: the R flip there is "al borde" (same activity + kick floor the R bit came from)."""
    if any("rhythm_activity" not in q for q in ctx["quadratures"]):
        return [False] * len(ctx["quadratures"])
    folder = Path(ctx["native_path"]).parent if ctx.get("source") == "new" and ctx.get("native_path") else None
    kick = load_kick_bars(context_key(ctx), ctx["quadratures"], folder)
    return rhythm_edges_with_kick([float(q["rhythm_activity"]) for q in ctx["quadratures"]], kick)


def _bit_impact(ctx: dict, st: dict, kind: str, idx: int, quadrature: int) -> dict:
    """What si/no on this melody/rhythm question would do to the cues, relative to every OTHER current answer."""
    qs = ctx["quadratures"]
    m_ans = dict(st["melody_applied"])
    r_ans = dict(st["rhythm_applied"])
    if kind == "melody":
        m_ans.pop(quadrature, None)
        rhythm = st["rhythm"]
        current = melody_state(ctx["melody"], st["bits"], rhythm)["m"][idx]
    else:
        r_ans.pop(quadrature, None)
        rhythm = apply_answers([int(q["rhythm_loaded"]) for q in qs], qs, r_ans)
        current = rhythm[idx]
    before = cues_from_bits(ctx, st["bits"], rhythm=rhythm, melody_answers=m_ans)
    out = {}
    for ans, bit in (("si", 1), ("no", 0)):
        if kind == "melody":
            after = cues_from_bits(ctx, st["bits"], rhythm=rhythm, melody_answers={**m_ans, quadrature: ans})
        else:
            r2 = list(rhythm)
            r2[idx] = bit
            after = cues_from_bits(ctx, st["bits"], rhythm=r2, melody_answers=m_ans)
        changes = diff_cues(before, after)
        out[ans] = {"cuesBefore": len(before), "cuesAfter": len(after), "sameAsCurrent": current == bit, "changes": [
            {"kind": c["kind"], "quadrature": c["quadrature"], "timeMs": round(c["time_seconds"] * 1000), "timeLabel": mm_ss(c["time_seconds"]), "before": c["before"], "after": c["after"]} for c in changes],
            "text": impact_text(ans, changes, current == bit)}
    return out


def build_bit_questions(ctx: dict, kind: str, *, grid: list[dict] | None = None, policy: dict | None = None) -> list[dict]:
    """Melody or Rhythm doubt questions of one track, in the SAME shape as build_questions() (vocal-only fields filled
    neutrally) plus ``kind``. ``profile`` drives the same mini chart: Melody = the 8 per-bar melody shares of the
    quadrature with the 10 % line; Rhythm = the rhythm activity of the previous, this and the next quadrature with the
    track's threshold (scaled to 0..1)."""
    if kind not in ("melody", "rhythm") or (kind == "melody" and not has_melody(ctx)):
        return []
    qs = ctx["quadratures"]
    applied, stale, doc = kind_answers(ctx, kind)
    answers_by_q = {int(a["quadrature"]): a for a in doc.get("answers", [])}
    if kind == "rhythm":
        edges = rhythm_edge_quadratures(ctx)
        rflags = rhythm_review_flags(ctx) or {}
        kick_filter_qs = {n for w in rflags.get("kick_filter", []) for n in w["quadratures"]}
        kick_filter = [int(q["quadrature"]) in kick_filter_qs for q in qs]
        if not any(edges) and not any(kick_filter) and not answers_by_q:
            return []  # nothing doubtful and nothing answered: skip the (costly) effective state entirely
    st = effective_state(ctx, policy=policy)
    if kind == "melody":
        ms = melody_state(ctx["melody"], st["bits"], st["rhythm"])
        doubt = {i: ["breve"] for i in ms["brief"]}
        for i, why in ms["confusion"].items():
            doubt.setdefault(i, []).extend(why)
        auto = ms["m"]
    else:
        doubt: dict[int, list[str]] = {}
        for i, e in enumerate(edges):
            if e:
                doubt.setdefault(i, []).append("edge")
        for i, k in enumerate(kick_filter):
            if k:
                doubt.setdefault(i, []).append("kick_filter")
        auto = [int(q["rhythm_loaded"]) for q in qs]
        act = [float(q.get("rhythm_activity", 0.0)) for q in qs]
        thr = rhythm_threshold(act) if act else 0.0
    loc = Locator(grid) if grid else None
    out = []
    for i, q in enumerate(qs):
        qn = int(q["quadrature"])
        answered = answers_by_q.get(qn)
        if not (i in doubt or answered):
            continue
        s, e = float(q["start_seconds"]), float(q["end_seconds"])
        sp, ep = (loc.locate(s * 1000), loc.locate(e * 1000)) if loc else (None, None)
        if kind == "melody":
            bars = [float(b) for b in ctx["melody"]["quadratures"][i]["bars"]]
            reasons = [MELODY_REASON_TEXT[r] for r in doubt.get(i, [])]
            profile = {"t0": round(s, 3), "step": round((e - s) / len(bars), 4), "scores": [round(b, 4) for b in bars], "threshold": 0.10,
                       "quadStart": round(s, 3), "quadEnd": round(e, 3)}
            extra = {"bars": bars, "ownBars": ms["own_bars"][i], "f0": ctx["melody"]["quadratures"][i].get("f0_median_hz")}
        else:
            lo, hi = max(0, i - 1), min(len(qs) - 1, i + 1)
            window = act[lo:hi + 1]
            scale = max(max(window), thr) * 1.25 or 1.0
            t0 = float(qs[lo]["start_seconds"])
            profile = {"t0": round(t0, 3), "step": round((float(qs[hi]["end_seconds"]) - t0) / len(window), 4), "scores": [round(a / scale, 4) for a in window],
                       "threshold": round(thr / scale, 4), "quadStart": round(s, 3), "quadEnd": round(e, 3)}
            reasons = [RHYTHM_REASON_TEXT[r] for r in doubt.get(i, [])]
            extra = {"activity": round(act[i], 4), "previousActivity": round(act[i - 1], 4) if i else None, "threshold": round(thr, 4)}
        out.append({
            "id": f"{context_key(ctx)}:{kind}:{qn}", "kind": kind, "contentId": context_key(ctx), "track": ctx["track"], "source": ctx["source"], "quadrature": qn,
            "startMs": round(s * 1000), "endMs": round(e * 1000), "startLabel": bar_pulse_label(sp["bar"], sp["pulse"]) if sp else mm_ss(s),
            "endLabel": bar_pulse_label(ep["bar"], ep["pulse"]) if ep else mm_ss(e),
            "coverage": 0.0, "meanScore": 0.0, "maxScore": 0.0, "v1": auto[i], "v2": auto[i], "inBand": False, "reasons": reasons,
            "autoBit": auto[i], "answer": answered["respuesta"] if answered else None, "answerStale": qn in stale,
            "answeredAt": answered["answered_at"] if answered else None,
            "impact": _bit_impact(ctx, st, kind, i, qn), "profile": profile, **extra,
        })
    return out
