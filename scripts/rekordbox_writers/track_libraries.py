"""User-defined track libraries: data/track_libraries.json.

A "library" here is a purely user-organizational grouping (custom name, created/renamed/
deleted at will) - it is NOT the old/new/dev `source` tag used elsewhere (rekordbox_sync.py,
review_api.py, vocal_questions.py), which is a technical pipeline-provenance marker and stays
untouched by this module. A track belongs to at most ONE library at a time (like a folder);
starting with none (unassigned) is normal and never hides a track from "Para revisar"/Library.

Key = same scheme as review_decisions.decision_key() (Rekordbox ContentID, else
``pha_<track_id>``) - reused rather than reinvented, so a track's identity is looked up the
exact same way everywhere in the app.

One file, not one-per-track (review_decisions' pattern): libraries are few and small, and every
operation here (list/create/rename/delete/assign) needs to see all of them together anyway.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORE_PATH = ROOT / "data" / "track_libraries.json"
SAFE_KEY = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
MAX_NAME_LEN = 60


def store_path(path: Path | str | None = None) -> Path:
    """The track-libraries store file. ``None`` means the module-level ``STORE_PATH``, looked up at CALL time (not
    bound as a default argument at import time), so pointing ``STORE_PATH`` at a temp file redirects every read and
    write in this module."""
    return Path(path) if path is not None else STORE_PATH


def _empty() -> dict:
    return {"schema": "pha_track_libraries_v1", "libraries": [], "assignments": {}}


def load(path: Path | None = None) -> dict:
    path = store_path(path)
    if not path.is_file():
        return _empty()
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc.setdefault("libraries", [])
    doc.setdefault("assignments", {})
    return doc


def _save(doc: dict, path: Path | None = None) -> None:
    path = store_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False), encoding="utf-8")


def _clean_name(name: str) -> str:
    name = " ".join(str(name or "").split())  # collapse whitespace/newlines
    if not name:
        raise ValueError("El nombre de la librería no puede estar vacío.")
    if len(name) > MAX_NAME_LEN:
        raise ValueError(f"El nombre de la librería no puede tener más de {MAX_NAME_LEN} caracteres.")
    return name


def list_libraries(path: Path | None = None) -> dict:
    """Raw doc ({libraries, assignments}) - counts are computed by the caller against the
    actual known tracks (this module has no notion of which tracks exist)."""
    path = store_path(path)
    return load(path)


def create_library(name: str, path: Path | None = None) -> dict:
    path = store_path(path)
    clean = _clean_name(name)
    doc = load(path)
    if any(lib["name"].lower() == clean.lower() for lib in doc["libraries"]):
        raise ValueError(f"Ya existe una librería llamada «{clean}».")
    lib = {"id": uuid.uuid4().hex[:12], "name": clean, "createdAt": datetime.now(timezone.utc).isoformat()}
    doc["libraries"].append(lib)
    _save(doc, path)
    return lib


def rename_library(library_id: str, name: str, path: Path | None = None) -> dict:
    path = store_path(path)
    clean = _clean_name(name)
    doc = load(path)
    lib = next((x for x in doc["libraries"] if x["id"] == library_id), None)
    if lib is None:
        raise ValueError("Esa librería ya no existe.")
    if any(x["name"].lower() == clean.lower() and x["id"] != library_id for x in doc["libraries"]):
        raise ValueError(f"Ya existe una librería llamada «{clean}».")
    lib["name"] = clean
    _save(doc, path)
    return lib


def delete_library(library_id: str, path: Path | None = None) -> None:
    """Deletes the library; every track assigned to it goes back to unassigned (never deleted,
    never reassigned to a guess - the user reorganizes from a clean unassigned state)."""
    path = store_path(path)
    doc = load(path)
    before = len(doc["libraries"])
    doc["libraries"] = [x for x in doc["libraries"] if x["id"] != library_id]
    if len(doc["libraries"]) == before:
        raise ValueError("Esa librería ya no existe.")
    doc["assignments"] = {k: v for k, v in doc["assignments"].items() if v != library_id}
    _save(doc, path)


def migrate_registry_key(registry_track_id: str, new_key: str, path: Path | None = None) -> bool:
    """Moves an assignment made on a "sin analizar todavía" row (key ``registry_<registryTrackId>``, see
    frontend/src/library/libraryUnanalyzedLogic.ts's registryKey()) onto the real decision_key() the track gets
    the moment analysis assigns it a track_id - otherwise a library picked before "Analizar" ran is orphaned under
    the old key and the newly-analyzed row looks unassigned (2026-10-14 bug). Never overwrites an assignment
    already made under ``new_key`` (a newer/manual choice always wins); returns True only if it actually moved
    something."""
    path = store_path(path)
    old_key = f"registry_{registry_track_id}"
    doc = load(path)
    if old_key not in doc["assignments"] or new_key in doc["assignments"]:
        return False
    doc["assignments"][new_key] = doc["assignments"].pop(old_key)
    _save(doc, path)
    return True


def migrate_to_content_id(track_id: str, content_id: str, path: Path | None = None) -> bool:
    """Same idea as review_decisions.migrate_to_content_id: once a track matches a real Rekordbox ContentID, its
    library assignment (made under ``pha_<track_id>``, either straight from "Analizar" or from
    migrate_registry_key above) moves onto the stable ContentID key, same as review_decisions/vocal_answers already
    do - the module docstring's claim of that parity used to be aspirational (no caller actually did it); this is
    the caller. Never overwrites an assignment already made under the ContentID key."""
    path = store_path(path)
    old_key = f"pha_{track_id}"
    doc = load(path)
    if old_key not in doc["assignments"] or content_id in doc["assignments"]:
        return False
    doc["assignments"][content_id] = doc["assignments"].pop(old_key)
    _save(doc, path)
    return True


def assign(keys: list[str], library_id: str | None, path: Path | None = None) -> int:
    """Moves every track in ``keys`` into ``library_id`` (None = unassign), all at once - a
    single track and a bulk move are the exact same call with a list of 1 or many. Returns how
    many keys were actually valid/changed."""
    path = store_path(path)
    bad = [k for k in keys if not SAFE_KEY.match(k)]
    if bad:
        raise ValueError(f"Identificador de track inválido: {bad[0]!r}")
    doc = load(path)
    if library_id is not None and not any(x["id"] == library_id for x in doc["libraries"]):
        raise ValueError("Esa librería ya no existe.")
    for key in keys:
        if library_id is None:
            doc["assignments"].pop(key, None)
        else:
            doc["assignments"][key] = library_id
    _save(doc, path)
    return len(keys)
