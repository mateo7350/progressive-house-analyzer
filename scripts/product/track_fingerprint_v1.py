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

# 2026-12-22: the code fingerprint covers EVERY local module the plan computation reaches, found by following imports
# (inside functions too) from the entry point that computes and stores a plan, harm_library_batch_v1.process_track -
# never a list kept by hand. The hand list that used to be here missed process_track itself (the plan fields added there,
# human_cue_replaced and the like, never staled a plan) and the modules under build_harm_plan_v1 (section_marks_v1,
# vocal_questions, cue_budget_v1, ...). A new import under the entry point is hashed from the day it appears.
PLAN_ENTRY_MODULE = "harm_library_batch_v1"

# The ONLY modules the walk does not enter: {module: (the modules allowed to import it, why)}. Any OTHER importer is an
# error (plan_code_files() raises): hiding it there would hide real plan code.
NOT_PLAN_CODE = {
    "rekordbox_sync": (("harm_library_batch_v1", "track_fingerprint_v1"),
                       "reads Rekordbox / the old library; the plan only takes values from it (a path, the file hash), "
                       "none of its code decides what a plan contains"),
    "harm_write_v1": (("harm_library_batch_v1",), "the Rekordbox write side; run_batch only borrows its lock"),
    "decision_visibility_v1": (("harm_library_batch_v1",), "a report of silent conflicts for the run summary; never part of a plan"),
}

_LOCAL_DIRS = ("scripts/product", "scripts/rekordbox_writers", "src")


def _module_file(name: str) -> str | None:
    """'src.x' -> src/x.py; a bare name -> the file of that name under scripts/product or scripts/rekordbox_writers."""
    if name.startswith("src."):
        rel = f"src/{name[4:]}.py"
        return rel if "." not in name[4:] and (ROOT / rel).is_file() else None
    for d in _LOCAL_DIRS[:2]:
        if "." not in name and (ROOT / d / f"{name}.py").is_file():
            return f"{d}/{name}.py"
    return None


def _imported_names(path: Path) -> set[str]:
    import ast
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names.update(f"{node.module}.{a.name}" for a in node.names if node.module == "src")
            names.update(a.name for a in node.names)
    return names


def plan_code_files() -> tuple:
    """Every local file the plan computation reaches, sorted. See PLAN_ENTRY_MODULE / NOT_PLAN_CODE."""
    entry = _module_file(PLAN_ENTRY_MODULE)
    found = {entry}
    todo = [entry]
    while todo:
        rel = todo.pop()
        importer = Path(rel).stem
        for name in sorted(_imported_names(ROOT / rel)):
            target = _module_file(name)
            if target is None:
                continue
            leaf = Path(target).stem
            if leaf in NOT_PLAN_CODE:
                if importer not in NOT_PLAN_CODE[leaf][0]:
                    raise AssertionError(f"{rel} imports {leaf}, which NOT_PLAN_CODE hides: only {NOT_PLAN_CODE[leaf][0]} may")
                continue
            if target not in found:
                found.add(target)
                todo.append(target)
    return tuple(sorted(found))


HARM_CODE_FILES = plan_code_files()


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
