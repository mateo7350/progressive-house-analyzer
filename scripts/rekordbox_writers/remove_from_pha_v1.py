"""Library "Quitar de PHA" (2026-10-14): removes a track from PHA entirely, WITHOUT ever touching Rekordbox -
distinct from delete_track_v1.py (which deletes from Rekordbox's own master.db first, then cleans up PHA's side)
and distinct from forgotten_tracks.py's "Olvidar" (which deletes nothing real, only archives a plan and hides it
from "Para revisar"). This module never imports pyrekordbox, never opens master.db, by construction - if the
track already exists in the user's real Rekordbox library (rekordbox.content_id set on its Registry entry), it
stays there exactly as it is; this only stops PHA from tracking/showing it.

Keyed by registryTrackId (data/track_registry.json's own key) - the one identifier every Library row has, real or
"sin analizar todavía" virtual, read straight off the already-fetched /api/tracks response, no extra round trip.
A track with no Registry entry at all (pre-Registry "old"/"dev" library sources) has nothing here to remove - out
of scope, same boundary send_to_rekordbox_v1.py and the Registry itself already draw.

What gets removed (READ-ONLY preview first, exactly like delete_track_v1.py's own preview/confirm shape):
  1. The Registry entry itself (data/track_registry.json).
  2. The audio file + its `.pha.json` sidecar (bandcampProxyPlugin.ts), MOVED (never unlinked outright) into an
     "Eliminados" folder next to it - same reasoning and the same move_to_eliminados() delete_track_v1.py already
     uses, reused here directly: irreplaceable original data gets a recovery window, not a hard delete.
  3. The library assignment in data/track_libraries.json - checked under EVERY key scheme a track could have been
     assigned under during its lifetime (registry_<id> before analysis, pha_<track_id> after analysis, the real
     ContentID once matched in Rekordbox - see track_libraries.py's migrate_registry_key/migrate_to_content_id),
     not just whichever one applies today.
  4. review_decisions + vocal_answers + melody_answers + rhythm_answers for this track's decision_key(s)
     (ContentID and/or pha_<track_id>).
  5. data/new_library_analysis/<track_id>/ - PERMANENTLY rmtree'd, not moved: this is PHA's own derived analysis
     output (regenerable by re-running Analyze), never original user data, so it gets the same treatment research/
     output artifacts always get in this codebase. Deleting this folder is also what makes the track stop
     appearing as a ghost in "Para revisar" - rekordbox_sync.plans_from_new_library() builds that list by
     scanning this exact directory, so a track with no folder here simply never becomes a plan again. No separate
     "Olvidar"/forget_track step is needed for a 'new'-pipeline track for this reason.

Usage:
    python remove_from_pha_v1.py --registry-track-id ID                 (preview only, nothing touched)
    python remove_from_pha_v1.py --registry-track-id ID --confirm       (the real removal)
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import review_decisions as rd  # noqa: E402
import vocal_questions as vq  # noqa: E402
import track_libraries as tl  # noqa: E402
from delete_track_v1 import move_to_eliminados  # noqa: E402 - same "move, never unlink" helper, reused as-is
from src.track_registry import DEFAULT_REGISTRY_PATH, TrackRegistry  # noqa: E402

NEW_LIBRARY_DIR = ROOT / "data" / "new_library_analysis"


class RemoveBlocked(RuntimeError):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


def _decision_keys(content_id: str | None, track_id: str | None) -> list[str]:
    return [k for k in (content_id, f"pha_{track_id}" if track_id else None) if k]


def _library_keys(registry_track_id: str, content_id: str | None, track_id: str | None) -> list[str]:
    """Every key scheme track_libraries.json could have this track assigned under, across its whole lifetime -
    see this module's own docstring point 3."""
    return [k for k in (f"registry_{registry_track_id}", f"pha_{track_id}" if track_id else None, content_id) if k]


def preview_remove(registry_track_id: str, registry_path: Path | None = None, decisions_dir: Path | None = None,
                    answers_dir: Path | None = None, new_library_dir: Path | None = None, libraries_path: Path | None = None) -> dict:
    """Everything "Quitar de PHA" would remove - never mutates anything. Never opens master.db (only reads cached
    Rekordbox facts already stored on the Registry entry from the last real sync)."""
    registry_path = Path(registry_path) if registry_path is not None else DEFAULT_REGISTRY_PATH
    new_library_dir = Path(new_library_dir) if new_library_dir is not None else NEW_LIBRARY_DIR
    registry = TrackRegistry.load(registry_path)
    entry = registry.get_track(registry_track_id)
    if entry is None:
        return {"ok": False, "error": "NOT_FOUND", "message": "Ese track ya no está en el registro de PHA."}
    content_id = entry.rekordbox.content_id if entry.rekordbox else None
    track_id = entry.analysis.track_id if entry.analysis else None
    audio_path = entry.path.current_audio_path if entry.path else None
    rekordbox_status = entry.discover_classification.rekordbox_status.value if entry.discover_classification and entry.discover_classification.rekordbox_status else None
    decisions_dir_p = rd.decisions_dir(decisions_dir)
    vocal_dir = vq.answers_dir(answers_dir)
    melody_dir = vq.answers_dir(None, kind="melody")
    rhythm_dir = vq.answers_dir(None, kind="rhythm")
    keys = _decision_keys(content_id, track_id)
    has_decision = any((decisions_dir_p / f"{k}.json").is_file() for k in keys)
    has_vocal = any((vocal_dir / f"{k}.json").is_file() for k in keys)
    has_melody = any((melody_dir / f"{k}.json").is_file() for k in keys)
    has_rhythm = any((rhythm_dir / f"{k}.json").is_file() for k in keys)
    analysis_dir = (new_library_dir / track_id) if track_id else None
    lib_doc = tl.load(libraries_path)
    lib_keys = _library_keys(registry_track_id, content_id, track_id)
    current_library_id = next((lib_doc["assignments"][k] for k in lib_keys if k in lib_doc["assignments"]), None)
    current_library_name = next((lib["name"] for lib in lib_doc["libraries"] if lib["id"] == current_library_id), None) if current_library_id else None
    return {
        "ok": True, "registryTrackId": registry_track_id,
        "title": entry.metadata.title if entry.metadata else None, "artist": entry.metadata.artist if entry.metadata else None,
        "audioPath": audio_path, "contentId": content_id, "trackId": track_id, "rekordboxStatus": rekordbox_status,
        # True the moment a ContentID is on record at all - whether or not Rekordbox has since analyzed it, this
        # track exists as a real DjmdContent row right now, and "Quitar de PHA" will never touch it.
        "stillInRekordbox": content_id is not None,
        "hasDecision": has_decision, "hasVocalAnswers": has_vocal, "hasMelodyAnswers": has_melody, "hasRhythmAnswers": has_rhythm,
        "hasAnalysisFolder": bool(analysis_dir and analysis_dir.is_dir()),
        "audioFileExists": bool(audio_path and Path(audio_path).is_file()),
        "phaJsonExists": bool(audio_path and Path(f"{audio_path}.pha.json").is_file()),
        "libraryName": current_library_name,
    }


def remove_from_pha(registry_track_id: str, confirm: bool = False, registry_path: Path | None = None,
                     decisions_dir: Path | None = None, answers_dir: Path | None = None,
                     new_library_dir: Path | None = None, libraries_path: Path | None = None) -> dict:
    """The whole removal, in order: (1) move the audio file + .pha.json sidecar, (2) delete the sidecar JSON
    stores (decisions/vocal/melody/rhythm answers) and the Registry entry, (3) unassign every library key, (4)
    rmtree the analysis folder. Never raises past step 1 on a missing file/folder - a track that was already
    partly cleaned up (e.g. a previous attempt that failed partway) is safe to retry. Never touches master.db."""
    if not confirm:
        raise RemoveBlocked("Falta confirmación explícita: no se quitó nada.", "CONFIRM_REQUIRED")
    registry_path = Path(registry_path) if registry_path is not None else DEFAULT_REGISTRY_PATH
    new_library_dir = Path(new_library_dir) if new_library_dir is not None else NEW_LIBRARY_DIR
    registry = TrackRegistry.load(registry_path)
    entry = registry.get_track(registry_track_id)
    if entry is None:
        raise RemoveBlocked("Ese track ya no está en el registro de PHA.", "NOT_FOUND")
    content_id = entry.rekordbox.content_id if entry.rekordbox else None
    track_id = entry.analysis.track_id if entry.analysis else None
    audio_path = entry.path.current_audio_path if entry.path else None

    audio_result = move_to_eliminados(audio_path) if audio_path else {"movedFrom": None, "movedTo": None, "error": "NO_AUDIO_PATH"}
    pha_json_result = {"movedFrom": None, "movedTo": None, "error": "NO_AUDIO_PATH"}
    if audio_path:
        pha_json_result = move_to_eliminados(f"{audio_path}.pha.json")

    decisions_dir_p = rd.decisions_dir(decisions_dir)
    vocal_dir = vq.answers_dir(answers_dir)
    melody_dir = vq.answers_dir(None, kind="melody")
    rhythm_dir = vq.answers_dir(None, kind="rhythm")
    removed_sidecars: dict[str, list[str]] = {"reviewDecisions": [], "vocalAnswers": [], "melodyAnswers": [], "rhythmAnswers": []}
    for key in _decision_keys(content_id, track_id):
        for label, directory in (("reviewDecisions", decisions_dir_p), ("vocalAnswers", vocal_dir), ("melodyAnswers", melody_dir), ("rhythmAnswers", rhythm_dir)):
            f = directory / f"{key}.json"
            if f.is_file():
                f.unlink()
                removed_sidecars[label].append(key)

    # tl.assign()'s return value is just len(keys) attempted, not how many actually changed - check the real
    # before/after assignments ourselves so `libraryUnassigned` means what it says.
    lib_keys = _library_keys(registry_track_id, content_id, track_id)
    had_assignment = any(k in tl.load(libraries_path)["assignments"] for k in lib_keys)
    tl.assign(lib_keys, None, libraries_path)
    moved_from_library = had_assignment

    def apply(entries: dict) -> bool:
        return entries.pop(registry_track_id, None) is not None

    registry_removed = registry.mutate(apply)

    analysis_dir = (new_library_dir / track_id) if track_id else None
    analysis_folder_removed = False
    if analysis_dir and analysis_dir.is_dir():
        shutil.rmtree(analysis_dir)
        analysis_folder_removed = True

    return {
        "ok": True, "registryTrackId": registry_track_id, "registryRemoved": registry_removed,
        "audio": audio_result, "phaJson": pha_json_result, "libraryUnassigned": moved_from_library,
        "sidecarsRemoved": removed_sidecars, "analysisFolderRemoved": analysis_folder_removed,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--registry-track-id", required=True)
    p.add_argument("--confirm", action="store_true", help="REQUIRED to actually remove. Default: preview only, nothing touched.")
    p.add_argument("--registry-path", type=Path, default=None)
    a = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if not a.confirm:
        print(json.dumps(preview_remove(a.registry_track_id, registry_path=a.registry_path), ensure_ascii=False, indent=2))
        return 0
    try:
        print(json.dumps(remove_from_pha(a.registry_track_id, confirm=True, registry_path=a.registry_path), ensure_ascii=False, indent=2))
        return 0
    except RemoveBlocked as exc:
        print(json.dumps({"ok": False, "error": exc.code, "message": str(exc)}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    sys.exit(main())
