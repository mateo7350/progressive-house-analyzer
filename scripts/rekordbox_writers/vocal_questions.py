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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
for extra in (ROOT, ROOT / "scripts" / "product", Path(__file__).resolve().parent):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import post_vocal_v2 as v2  # noqa: E402
from rhythm_jump_rule import rhythm_bits  # noqa: E402,F401  (shared with the analyzer)
from rhythm_kick_floor import KICK_BARS_DIR, RHYTHM_RULE, load_kick_bars, rhythm_bits_with_kick  # noqa: E402,F401  (shared with the analyzer)
from melody_rule_v1 import MELODY_BARS_DIR, MELODY_RULE, load_melody_bars  # noqa: E402,F401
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


def has_melody(ctx: dict | None) -> bool:
    return bool(ctx and ctx.get("melody"))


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


# ------------------------------------------------------------------------------------------ answers (IO)
def _answers_file(content_key: str, directory: Path) -> Path:
    if not SAFE_KEY.match(content_key):
        raise ValueError(f"unsafe key: {content_key!r}")
    return Path(directory) / f"{content_key}.json"


def load_answers(content_key: str, directory: Path | None = None, kind: str = "vocal") -> dict:
    directory = answers_dir(directory, kind)
    p = _answers_file(content_key, directory)
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {"content_id": content_key, "track": None, "answers": [], "history": []}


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
