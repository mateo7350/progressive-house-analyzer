"""track_fingerprint_v1 (2026-11-02, plan B5): four independent fingerprints - audio, grid, code,
decisiones - that together say whether a previously-computed HARM plan for a track is still valid or
needs recomputing. Replaces any manual "re-analyze" button: if none of the four changed, the plan is
current; if any did, it is stale and must be recomputed before being trusted for Review or a write.

Identity (2026-11-02, explicit rule): a track's identity is (audio_sha256, rekordbox_content_id) -
NEVER the file path. A path rename/move must never look like "a different track", and two different
files at the same path must never look like "the same track" - both real failure modes this project has
already hit once (34 tracks hidden by a path-based identity scheme earlier this session).
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "rekordbox_writers"))
sys.path.insert(0, str(ROOT / "scripts" / "product"))

from rekordbox_sync import sha256 as _file_sha256  # noqa: E402
import human_decisions_v1 as hd  # noqa: E402

# The source files whose content actually changes what build_harm_plan() computes for a track - adding a
# new one here is the ONLY maintenance this needs when the real algorithm grows another module.
HARM_CODE_FILES = (
    "scripts/product/build_harm_plan_v1.py",
    "scripts/product/unified_phase_v1.py",
    "scripts/product/phase_anchors_v1.py",
    "scripts/product/harmonic_compat_color_v1.py",
    "scripts/product/post_vocal_v2.py",
    "scripts/product/vocal_conflict_policy_v1.py",
    "scripts/product/cue_times_v1.py",
    "scripts/product/local_marker_v1.py",
    "scripts/product/kick_anchor_review_v1.py",
    # 2026-12-21: the colour of a compressed track's cues comes from these two. A tie-break that depended on set order
    # (PYTHONHASHSEED) once gave the same section two colours in two runs; a change here must make stored plans stale.
    "scripts/product/cue_plan_adapter_v1.py",
    "scripts/product/cue_plan_v1.py",
    "scripts/product/plan_texts_v1.py",
)


def track_identity(content_id: str, audio_path: str | Path) -> dict:
    """(audio_sha256, content_id) - never the path itself. The path is only ever used to COMPUTE the
    audio hash, never stored or compared as part of identity."""
    return {"content_id": str(content_id), "audio_sha256": _file_sha256(Path(audio_path))}


def grid_fingerprint(grid: list[dict]) -> str:
    """Delegates to human_decisions_v1's own grid_fingerprint() - one implementation, not two."""
    return hd.grid_fingerprint(grid)


def hash_sources(read) -> str:
    """The one hashing of HARM_CODE_FILES: ``read(rel) -> bytes | None``. Line endings are ignored (CRLF counts
    as LF): git, an editor or a checkout can flip them without changing what the code computes, and that must
    never turn the whole library stale."""
    h = hashlib.sha256()
    for rel in HARM_CODE_FILES:
        data = read(rel)
        h.update(rel.encode("utf-8"))
        h.update(b"<missing>" if data is None else data.replace(b"\r\n", b"\n"))
    return h.hexdigest()


def code_fingerprint(root: Path | None = None) -> str:
    """Hash of every file in HARM_CODE_FILES, in a fixed order - changes the instant the content of any of
    them does (line endings aside, see hash_sources())."""
    base = root or ROOT
    return hash_sources(lambda rel: (base / rel).read_bytes() if (base / rel).is_file() else None)


def decisions_fingerprint(content_id: str, directory: Path | None = None) -> str:
    """Hash of every CLOSED decision's (decision_id, kind, grid_beat_index, seconds, answer) for this
    track, in stored order - a new answer, or any change to an existing closed one, changes this. Pending
    ("no_se_por_ahora") decisions are excluded on purpose: they do not change what gets COMPUTED yet, only
    closed ones do."""
    rows = [(d["decision_id"], d["kind"], d["grid_beat_index"], d["seconds"], d["answer"])
            for d in hd.load(content_id, directory) if d["closes"]]
    return hashlib.sha256(repr(rows).encode("utf-8")).hexdigest()


def compute_fingerprints(content_id: str, audio_path: str | Path, grid: list[dict],
                         decisions_dir: Path | None = None, code_root: Path | None = None) -> dict:
    """The full set, computed fresh - what a caller stores alongside a plan right after computing it, and
    recomputes later to check staleness (is_stale())."""
    identity = track_identity(content_id, audio_path)
    return {"content_id": identity["content_id"], "audio_sha256": identity["audio_sha256"],
            "grid_fingerprint": grid_fingerprint(grid), "code_fingerprint": code_fingerprint(code_root),
            "decisions_fingerprint": decisions_fingerprint(content_id, decisions_dir)}


def dedupe_by_audio_identity(entries: list[dict], sha256_of) -> tuple[list[dict], list[dict]]:
    """2026-11-11 (Opus checkpoint 2, point 2): Review (path-based dedupe) and the batch (no dedupe at
    all) disagreed on how many real tracks exist (202 vs 203) - harmless today only because the 2 extra
    ones (Four Candles, Deepmind) are already excluded elsewhere, but in mate's real library this exact
    gap could hide a genuine duplicate (the same audio imported twice, at two different paths, two
    different content_ids) from Review forever, or have the batch quietly process it twice. This is the
    ONE canonical grouping, built on this module's own identity rule (audio_sha256, never the path - see
    the module docstring) - meant to be the single thing Review's known_tracks(), the batch's run_batch(),
    and cmd_fix_grid (which already resolves through known_tracks()) all call, never three separate
    ad-hoc universes again.

    ``entries``: dicts with at least "content_id" and "path". ``sha256_of(content_id, path) -> str | None``
    is caller-supplied (dependency injection, same pattern as every other module this session) - callers
    should check an already-cached fingerprint first and only hash the real file as a fallback, never
    re-analyze audio to answer this. Returns (canonical, duplicates): ``canonical`` keeps exactly one entry
    per real audio identity (lowest content_id in the group - deterministic, never a content judgement),
    plus every entry with no path/content_id or no computable hash (nothing to compare, kept as-is).
    ``duplicates`` reports every excluded entry with what it lost to - NEVER silent, same "log every real
    multi-candidate choice" rule review_api.py's own path-based _dedupe_by_path() already follows."""
    groups: dict[str, list[dict]] = {}
    canonical: list[dict] = []
    for e in entries:
        path, cid = e.get("path"), e.get("content_id")
        h = sha256_of(cid, path) if path and cid else None
        if h is None:
            canonical.append(e)
            continue
        groups.setdefault(h, []).append(e)
    duplicates: list[dict] = []
    for h, members in groups.items():
        if len(members) == 1:
            canonical.append(members[0])
            continue
        members_sorted = sorted(members, key=lambda e: str(e["content_id"]))
        canonical.append(members_sorted[0])
        duplicates.append({"audio_sha256": h, "kept": members_sorted[0], "discarded": members_sorted[1:]})
    return canonical, duplicates


def is_stale(stored: dict, current: dict) -> dict:
    """Compares a stored fingerprint set (saved alongside a plan) against a freshly computed one. Returns
    {"stale": bool, "changed": [...]} - which of audio/grid/code/decisions changed, never just a bare
    True/False, so the caller can explain WHY a plan needs recomputing instead of just that it does."""
    changed = [k for k in ("audio_sha256", "grid_fingerprint", "code_fingerprint", "decisions_fingerprint")
              if stored.get(k) != current.get(k)]
    return {"stale": bool(changed), "changed": changed}
