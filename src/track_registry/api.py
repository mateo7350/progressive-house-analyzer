"""Track Registry V1 access layer.

Implements exactly the operations approved for R1
(docs/TRACK_REGISTRY_V1_DESIGN.md section 13, R1 scope): loadRegistry,
getTrack, listTracks, registerTrack, updateAnalysisState,
refreshGroundTruthStatus, updateRekordboxIdentity, findByAnalysisTrackId,
plus the derived getGame4EligibleTracks helper the design already specifies.

No speculative operations. No Bandcamp/Analyze/Prepare/Discover/Trainer/
Rekordbox integration - updateRekordboxIdentity only ever writes fields on
this registry's own entries; it never imports pyrekordbox or opens master.db.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional, TypeVar, Union

from . import storage
from .errors import (
    RegistryConflictError,
    RegistryDuplicateTrackError,
    RegistrySourceConflictError,
    RegistryValidationError,
)
from .schema import (
    DEFAULT_REGISTRY_PATH,
    SCHEMA_VERSION,
    AnalysisInfo,
    AnalysisStatus,
    ContentInfo,
    DiscoverClassificationInfo,
    FileSignature,
    GroundTruthInfo,
    GroundTruthStatus,
    IngestMethod,
    MetadataInfo,
    PathInfo,
    PathStatus,
    RekordboxImportedStatus,
    RekordboxInfo,
    RekordboxSendStatus,
    SourceInfo,
    SourcePlatform,
    Timestamps,
    TrackRegistryEntry,
    normalize_audio_path,
)

T = TypeVar("T")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def strip_artist_prefix(title: Optional[str], artist: Optional[str]) -> Optional[str]:
    """Some Bandcamp releases store a track's own title as "<artist> - <real title>" (the artist typed it that
    way on Bandcamp). Strips exactly one leading "<artist> - " (case-insensitive), and ONLY that - a " - "
    elsewhere in the title (e.g. "Title - Dub Mix") is never touched, since it doesn't match the artist at the
    start. Mirrors frontend/devserver/downloadFinalize.ts's stripArtistPrefix (Node already applies it before a
    Discover import reaches the registry) - this is the Python-side twin, applied defensively in
    register_import() so metadata.title is clean regardless of caller. None/empty title or artist -> unchanged."""
    if not title or not artist:
        return title
    t = title.strip()
    a = artist.strip()
    if not t or not a:
        return t
    prefix = f"{a} - "
    if t[: len(prefix)].lower() == prefix.lower():
        return t[len(prefix):].strip()
    return t


# Sentinel distinguishing "caller didn't pass this argument, leave the
# field alone" from "caller explicitly passed None, clear this field."
# Added in R5 (Rekordbox sync) because a NOT_FOUND match result needs to
# be able to null out a previously-cached content_id/anlz_available/
# waveform_usable - plain None couldn't express that before (it always
# meant "don't touch"). Backward compatible: every existing caller that
# simply omits a keyword still gets the old "leave alone" behavior.
_UNSET = object()


def _coerce_enum(enum_cls, value, field_name: str):
    if value is None:
        return None
    if isinstance(value, enum_cls):
        return value
    if isinstance(value, str):
        try:
            return enum_cls(value)
        except ValueError:
            valid = ", ".join(m.value for m in enum_cls)
            raise RegistryValidationError(f"{field_name}={value!r} is not one of: {valid}")
    raise RegistryValidationError(f"{field_name} must be a {enum_cls.__name__} or string")


class TrackRegistry:
    """In-memory Track Registry bound to a JSON file on disk.

    Every mutating method persists atomically before returning (per the R1
    instruction that registerTrack, etc. "persiste atomicamente"). Each one
    takes the registry write lock, re-reads the file from disk, applies its
    change to that fresh copy and writes it (see _mutate), so a long-lived
    TrackRegistry object never overwrites another process's newer changes
    with its stale in-memory view. Reads (get_track, list_tracks, find_*)
    use the view from load() or from this object's last write.
    """

    def __init__(self, path: Path, schema_version: int, entries: dict[str, TrackRegistryEntry]):
        self.path = path
        self.schema_version = schema_version
        self._entries: dict[str, TrackRegistryEntry] = entries

    # ------------------------------------------------------------------
    # Load / save
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, path: Union[str, Path] = DEFAULT_REGISTRY_PATH) -> "TrackRegistry":
        """Load the registry from disk. If the file does not exist, returns a
        fresh, empty, in-memory registry (nothing is written until save()/a
        mutating operation is called)."""
        path = Path(path)
        if not path.exists():
            return cls(path=path, schema_version=SCHEMA_VERSION, entries={})

        raw = storage.read_raw(path)
        raw = storage.validate_raw(raw)
        entries = storage.parse_entries(raw)
        return cls(path=path, schema_version=raw["schemaVersion"], entries=entries)

    def save(self) -> None:
        """Writes this object's in-memory entries as-is (under the write lock). A full overwrite: only for callers
        that edited ``_entries`` directly on purpose (tests, bulk tools). Every normal mutation goes through
        _mutate(), which re-reads the file inside the lock instead of trusting this in-memory copy."""
        with storage.registry_lock(self.path):
            storage.write_raw(self.path, self.schema_version, self._entries)

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    def get_track(self, registry_track_id: str) -> Optional[TrackRegistryEntry]:
        return self._entries.get(registry_track_id)

    def list_tracks(
        self,
        *,
        analysis_status: Optional[Union[AnalysisStatus, str]] = None,
        ground_truth_status: Optional[Union[GroundTruthStatus, str]] = None,
        rekordbox_imported_status: Optional[Union[RekordboxImportedStatus, str]] = None,
        source_platform: Optional[Union[SourcePlatform, str]] = None,
        title_contains: Optional[str] = None,
        artist_contains: Optional[str] = None,
    ) -> list[TrackRegistryEntry]:
        analysis_status = _coerce_enum(AnalysisStatus, analysis_status, "analysis_status")
        ground_truth_status = _coerce_enum(GroundTruthStatus, ground_truth_status, "ground_truth_status")
        rekordbox_imported_status = _coerce_enum(
            RekordboxImportedStatus, rekordbox_imported_status, "rekordbox_imported_status"
        )
        source_platform = _coerce_enum(SourcePlatform, source_platform, "source_platform")

        results = []
        for entry in self._entries.values():
            if analysis_status is not None and entry.analysis.status != analysis_status:
                continue
            if ground_truth_status is not None and entry.ground_truth.status != ground_truth_status:
                continue
            if rekordbox_imported_status is not None and entry.rekordbox.imported_status != rekordbox_imported_status:
                continue
            if source_platform is not None and entry.source.source_platform != source_platform:
                continue
            if title_contains is not None:
                title = (entry.metadata.title or "")
                if title_contains.lower() not in title.lower():
                    continue
            if artist_contains is not None:
                artist = (entry.metadata.artist or "")
                if artist_contains.lower() not in artist.lower():
                    continue
            results.append(entry)
        return results

    def find_by_analysis_track_id(self, analysis_track_id: str) -> Optional[TrackRegistryEntry]:
        for entry in self._entries.values():
            if entry.analysis.track_id == analysis_track_id:
                return entry
        return None

    def find_by_audio_path(self, audio_path: str) -> Optional[TrackRegistryEntry]:
        """The entry for this audio file under the one identity rule (normalize_audio_path), or None."""
        return _find_by_audio_path(self._entries, audio_path)

    def get_game4_eligible_tracks(self) -> list[TrackRegistryEntry]:
        """Derived, never persisted (docs/TRACK_REGISTRY_V1_DESIGN.md section 8.3/9).

        Current rule: imported into Rekordbox, ANLZ confirmed available,
        the real waveform confirmed usable, and analysis READY. Ground
        truth is explicitly NOT required (per the design doc's own
        restatement of the Game 4 spec).

        R6 correction: added the `waveform_usable` check. R1 originally
        omitted it; R6's audit of the real frontend loader
        (frontend/src/data/realWaveformData.ts) confirmed it unconditionally
        requires the full real waveform payload (PWV3/4/5/6/7) to resolve a
        track at all - a track with ANLZ present but an unusable/incomplete
        waveform was never actually playable by the real Trainer loader, so
        `anlz_available` alone was an insufficient gate."""
        eligible = []
        for entry in self._entries.values():
            if entry.rekordbox.imported_status != RekordboxImportedStatus.IMPORTED:
                continue
            if entry.rekordbox.anlz_available is not True:
                continue
            if entry.rekordbox.waveform_usable is not True:
                continue
            if entry.analysis.status != AnalysisStatus.READY:
                continue
            eligible.append(entry)
        return eligible

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    def register_track(
        self,
        *,
        source_platform: Union[SourcePlatform, str],
        ingest_method: Union[IngestMethod, str],
        current_audio_path: str,
        source_url: Optional[str] = None,
        original_audio_path: Optional[str] = None,
        path_status: Union[PathStatus, str] = PathStatus.UNVERIFIED,
        metadata: Optional[dict] = None,
    ) -> TrackRegistryEntry:
        """Creates a new entry. Raises RegistryDuplicateTrackError (carrying the existing entry) if the same audio
        file - compared with normalize_audio_path, the one identity rule - is already registered."""
        if not current_audio_path or not isinstance(current_audio_path, str):
            raise RegistryValidationError("current_audio_path is required and must be a non-empty string")

        source_platform = _coerce_enum(SourcePlatform, source_platform, "source_platform")
        ingest_method = _coerce_enum(IngestMethod, ingest_method, "ingest_method")
        path_status = _coerce_enum(PathStatus, path_status, "path_status")

        def apply(entries: dict[str, TrackRegistryEntry]) -> TrackRegistryEntry:
            existing = _find_by_audio_path(entries, current_audio_path)
            if existing is not None:
                raise RegistryDuplicateTrackError(
                    f"{current_audio_path!r} is already registered as {existing.registry_track_id} "
                    f"({existing.path.current_audio_path!r}); refusing to create a duplicate entry",
                    existing,
                )
            registry_track_id = _generate_unused_id(entries)
            now = _now_iso()
            entry = TrackRegistryEntry(
                registry_track_id=registry_track_id,
                source=SourceInfo(
                    source_platform=source_platform,
                    ingest_method=ingest_method,
                    source_url=source_url,
                    original_audio_path=original_audio_path or current_audio_path,
                ),
                content=ContentInfo(audio_signature=None),
                path=PathInfo(
                    current_audio_path=current_audio_path,
                    status=path_status,
                    last_verified_at=None,
                    file_signature=None,
                ),
                metadata=MetadataInfo.from_dict(metadata or {}),
                analysis=AnalysisInfo(status=AnalysisStatus.NOT_ANALYZED),
                ground_truth=GroundTruthInfo(status=GroundTruthStatus.NONE),
                rekordbox=RekordboxInfo(imported_status=RekordboxImportedStatus.UNKNOWN),
                timestamps=Timestamps(registered_at=now, updated_at=now),
            )
            entries[registry_track_id] = entry
            return entry

        return self._mutate(apply)

    def _require_entry(self, registry_track_id: str) -> TrackRegistryEntry:
        return _require_entry(self._entries, registry_track_id)

    def update_analysis_state(
        self,
        registry_track_id: str,
        *,
        status: Union[AnalysisStatus, str],
        analyzed_at: Optional[str] = None,
        pipeline_version: Optional[str] = None,
        track_id: Optional[str] = None,
        artifact_dir: Optional[str] = None,
    ) -> TrackRegistryEntry:
        status = _coerce_enum(AnalysisStatus, status, "status")

        def apply(entries: dict[str, TrackRegistryEntry]) -> TrackRegistryEntry:
            entry = _require_entry(entries, registry_track_id)
            entry.analysis.status = status
            if analyzed_at is not None:
                entry.analysis.analyzed_at = analyzed_at
            if pipeline_version is not None:
                entry.analysis.pipeline_version = pipeline_version
            if track_id is not None:
                entry.analysis.track_id = track_id
            if artifact_dir is not None:
                entry.analysis.artifact_dir = artifact_dir
            entry.timestamps.updated_at = _now_iso()
            return entry

        return self._mutate(apply)

    def refresh_ground_truth_status(
        self,
        registry_track_id: str,
        *,
        ground_truth_path: Optional[str] = None,
        exists: Optional[bool] = None,
        boundary_count: Optional[int] = None,
    ) -> TrackRegistryEntry:
        """Re-derives ground_truth.status from the existence (and, if present,
        the boundary count) of section_ground_truth.json. Never writes that
        file - read-only at most.

        Two ways to call this:
        - explicit override: pass exists=/boundary_count= directly (no disk I/O)
        - path-based: pass ground_truth_path= (or rely on the entry's own
          analysis.artifact_dir to derive the default path), and this method
          reads (never writes) that file to determine presence/boundary count.
        """
        def apply(entries: dict[str, TrackRegistryEntry]) -> TrackRegistryEntry:
            entry = _require_entry(entries, registry_track_id)
            found, count = exists, boundary_count
            resolved_path = ground_truth_path or entry.ground_truth.path
            if resolved_path is None and entry.analysis.artifact_dir:
                resolved_path = str(Path(entry.analysis.artifact_dir) / "section_ground_truth.json")

            if found is None:
                if resolved_path is None:
                    raise RegistryValidationError(
                        "refresh_ground_truth_status requires either exists=/boundary_count=, "
                        "an explicit ground_truth_path=, or an entry with analysis.artifact_dir set"
                    )
                file_path = Path(resolved_path)
                found = file_path.exists()
                if found and count is None:
                    with open(file_path, "r", encoding="utf-8") as f:
                        gt_data = json.load(f)  # read-only; never written by this method
                    count = len(gt_data.get("boundaries", []))

            entry.ground_truth.status = GroundTruthStatus.PRESENT if found else GroundTruthStatus.NONE
            entry.ground_truth.path = resolved_path
            entry.ground_truth.boundary_count = count if found else None
            entry.ground_truth.last_verified_at = _now_iso()
            entry.timestamps.updated_at = _now_iso()
            return entry

        return self._mutate(apply)

    def update_rekordbox_identity(
        self,
        registry_track_id: str,
        *,
        imported_status: Union[RekordboxImportedStatus, str, None, object] = _UNSET,
        content_id: Union[str, None, object] = _UNSET,
        folder_path_at_verification: Union[str, None, object] = _UNSET,
        anlz_available: Union[bool, None, object] = _UNSET,
        waveform_usable: Union[bool, None, object] = _UNSET,
    ) -> TrackRegistryEntry:
        """Writes only this registry's own cached fields. Never opens master.db,
        never imports pyrekordbox - the caller (R5's read-only Rekordbox sync
        job) is responsible for producing these values by reading Rekordbox
        itself; this method has no knowledge of Rekordbox at all.

        Omitting a keyword leaves that field untouched. Passing an explicit
        value (including None) sets it - this lets a NOT_FOUND/ambiguous
        sync result null out a previously-cached content_id/anlz_available/
        waveform_usable when appropriate, which plain "None means skip"
        couldn't express (see the _UNSET sentinel above)."""
        if imported_status is not _UNSET:
            imported_status = _coerce_enum(RekordboxImportedStatus, imported_status, "imported_status")

        def apply(entries: dict[str, TrackRegistryEntry]) -> TrackRegistryEntry:
            entry = _require_entry(entries, registry_track_id)
            if imported_status is not _UNSET:
                entry.rekordbox.imported_status = imported_status
            if content_id is not _UNSET:
                entry.rekordbox.content_id = content_id
            if folder_path_at_verification is not _UNSET:
                entry.rekordbox.folder_path_at_verification = folder_path_at_verification
            if anlz_available is not _UNSET:
                entry.rekordbox.anlz_available = anlz_available
            if waveform_usable is not _UNSET:
                entry.rekordbox.waveform_usable = waveform_usable
            entry.rekordbox.last_verified_at = _now_iso()
            entry.timestamps.updated_at = _now_iso()
            return entry

        return self._mutate(apply)

    def set_notes(self, registry_track_id: str, notes: Optional[str]) -> TrackRegistryEntry:
        """R6: freeform provenance note (schema section 6's `notes` field
        already existed since R1 but had no setter - added here, minimal
        and additive, same rollback-on-save-failure pattern as every other
        update_* method). Used by backfill scripts to record which pipeline
        an entry's facts actually came from when that isn't obvious from
        the other fields alone (e.g. a legacy pre-Registry track whose
        analysis.trackId is a Trainer export slug, not a New Official
        Library sha256 hash)."""
        def apply(entries: dict[str, TrackRegistryEntry]) -> TrackRegistryEntry:
            entry = _require_entry(entries, registry_track_id)
            entry.notes = notes
            entry.timestamps.updated_at = _now_iso()
            return entry

        return self._mutate(apply)

    def set_metadata_title(self, registry_track_id: str, title: Optional[str]) -> TrackRegistryEntry:
        """2026-10-07 (Joggen title fix): a one-off correction for an entry whose metadata.title was captured
        BEFORE register_import()'s own strip_artist_prefix existed (so it still has the artist prefixed, e.g.
        "Agustin Buttini - Joggen" instead of "Joggen") - touches ONLY metadata.title, same minimal pattern as
        set_notes/set_discover_rekordbox_status. Not applied automatically to every legacy entry; used
        explicitly, one entry at a time, with an approved before/after shown first."""
        def apply(entries: dict[str, TrackRegistryEntry]) -> TrackRegistryEntry:
            entry = _require_entry(entries, registry_track_id)
            entry.metadata.title = title
            entry.timestamps.updated_at = _now_iso()
            return entry

        return self._mutate(apply)

    def set_discover_rekordbox_status(
        self, registry_track_id: str, status: Union[RekordboxSendStatus, str],
    ) -> TrackRegistryEntry:
        """2026-10-07 (Discover "Fase 2"): advances discover_classification.rekordbox_status - "imported" ->
        "sent_pending_analysis" (set by send_to_rekordbox_v1.py right after a confirmed, passed batch write) ->
        "analyzed" (set by a separate, read-only check once Rekordbox's own analysis fills in BPM/AnalysisDataPath/
        grid). Touches ONLY this one field - rating/color/playlist_name are never altered here, matching the rule
        that importing/sending again never changes what the user originally chose."""
        status = _coerce_enum(RekordboxSendStatus, status, "status")

        def apply(entries: dict[str, TrackRegistryEntry]) -> TrackRegistryEntry:
            entry = _require_entry(entries, registry_track_id)
            entry.discover_classification.rekordbox_status = status
            entry.timestamps.updated_at = _now_iso()
            return entry

        return self._mutate(apply)

    def register_import(
        self,
        *,
        source_platform: Union[SourcePlatform, str],
        ingest_method: Union[IngestMethod, str],
        source_url: Optional[str],
        current_audio_path: str,
        title: Optional[str] = None,
        artist: Optional[str] = None,
        rating: Optional[int] = None,
        color: Optional[str] = None,
        playlist_name: Optional[str] = None,
        path_exists: Callable[[str], bool] = os.path.exists,
    ) -> tuple[TrackRegistryEntry, bool]:
        """Registers an imported audio file (e.g. a Bandcamp download) that is already on disk; returns
        (entry, created). One locked read-modify-write, formerly the devserver's own resolveImportRegistration:

        - Same source_url already registered: same file (normalized path) -> that entry, unchanged. Its old file is
          gone from disk -> that entry is repointed to the new file (same id). Its old file still exists -> a
          RegistrySourceConflictError, never a silent duplicate or overwrite.
        - Otherwise, the same audio file already registered from any source (the one identity rule) -> that entry,
          unchanged.
        - Otherwise a new entry: path status OK (the file was just written), Rekordbox NOT_IMPORTED, not analyzed.

        ``rating``/``color``/``playlist_name`` (2026-10-07, Discover "Fase 1"/"Fase 1 fix") are stored on
        ``discover_classification`` for a brand-new entry, and ALSO for an entry reused via source_url/audio-path
        match - but only when that entry's discover_classification is still completely empty (rating, color AND
        playlist_name all None, e.g. a track whose first import predates this feature, or whose rating/color never
        got attached for any other reason). An entry that already has any one of the three is returned exactly as
        it was - reimporting never overwrites a real choice already made."""
        if not current_audio_path or not isinstance(current_audio_path, str):
            raise RegistryValidationError("current_audio_path is required and must be a non-empty string")
        if rating is not None and (not isinstance(rating, int) or isinstance(rating, bool) or not 0 <= rating <= 5):
            raise RegistryValidationError(f"rating must be an int 0-5 or null, got {rating!r}")
        title = strip_artist_prefix(title, artist)
        source_platform = _coerce_enum(SourcePlatform, source_platform, "source_platform")
        ingest_method = _coerce_enum(IngestMethod, ingest_method, "ingest_method")
        changed = []

        def _fill_classification_if_empty(entry: TrackRegistryEntry) -> None:
            """2026-10-07: a reimport of an EXISTING entry fills discover_classification only if it is still
            completely empty (rating, color AND playlist_name all None - i.e. it was never set by any earlier
            import) - an entry that already has any one of the three keeps it exactly as it was; this never
            overwrites a real choice, it only fills in a gap a pre-Fase-1 (or classification-less) import left
            behind."""
            dc = entry.discover_classification
            if dc.rating is None and dc.color is None and dc.playlist_name is None and (rating is not None or color is not None or playlist_name is not None):
                dc.rating = rating
                dc.color = color
                dc.playlist_name = playlist_name
                entry.timestamps.updated_at = _now_iso()
                changed.append(True)

        def apply(entries: dict[str, TrackRegistryEntry]) -> tuple[TrackRegistryEntry, bool]:
            now = _now_iso()
            by_url = next((e for e in entries.values() if source_url and e.source.source_url == source_url), None)
            if by_url is not None:
                if normalize_audio_path(by_url.path.current_audio_path) == normalize_audio_path(current_audio_path):
                    _fill_classification_if_empty(by_url)
                    return by_url, False
                if path_exists(by_url.path.current_audio_path):
                    raise RegistrySourceConflictError(
                        f"sourceUrl {source_url} is already registered as {by_url.registry_track_id} with a different, "
                        f"still-existing audio path ({by_url.path.current_audio_path}) than this import "
                        f"({current_audio_path}). Refusing to silently create a duplicate entry or overwrite an "
                        "existing valid path."
                    )
                other = _find_by_audio_path(entries, current_audio_path)
                if other is not None and other.registry_track_id != by_url.registry_track_id:
                    raise RegistryDuplicateTrackError(
                        f"{current_audio_path!r} is already registered as {other.registry_track_id}; refusing to "
                        f"repoint {by_url.registry_track_id} onto it", other)
                by_url.path.current_audio_path = current_audio_path
                by_url.path.status = PathStatus.OK
                by_url.path.last_verified_at = now
                by_url.timestamps.updated_at = now
                changed.append(True)
                _fill_classification_if_empty(by_url)
                return by_url, False
            same_audio = _find_by_audio_path(entries, current_audio_path)
            if same_audio is not None:
                _fill_classification_if_empty(same_audio)
                return same_audio, False
            registry_track_id = _generate_unused_id(entries)
            entry = TrackRegistryEntry(
                registry_track_id=registry_track_id,
                source=SourceInfo(source_platform=source_platform, ingest_method=ingest_method, source_url=source_url,
                                  original_audio_path=current_audio_path),
                content=ContentInfo(audio_signature=None),
                path=PathInfo(current_audio_path=current_audio_path, status=PathStatus.OK, last_verified_at=now,
                              file_signature=None),
                metadata=MetadataInfo(title=title, artist=artist),
                analysis=AnalysisInfo(status=AnalysisStatus.NOT_ANALYZED),
                ground_truth=GroundTruthInfo(status=GroundTruthStatus.NONE),
                rekordbox=RekordboxInfo(imported_status=RekordboxImportedStatus.NOT_IMPORTED),
                discover_classification=DiscoverClassificationInfo(rating=rating, color=color, playlist_name=playlist_name),
                timestamps=Timestamps(registered_at=now, updated_at=now),
            )
            entries[registry_track_id] = entry
            changed.append(True)
            return entry, True

        return self._mutate(apply, write=lambda _result: bool(changed))

    def attach_analysis_run(
        self,
        audio_path: str,
        *,
        status: Union[AnalysisStatus, str],
        track_id: Union[str, None, object] = _UNSET,
        artifact_dir: Union[str, None, object] = _UNSET,
        analyzed_at: Union[str, None, object] = _UNSET,
    ) -> Optional[TrackRegistryEntry]:
        """Records analysis progress on the entry for this audio file (the one identity rule). Returns None - and
        writes nothing - when the file has no entry (a track can be analyzed without ever being registered). An
        omitted keyword leaves that field alone; an explicit None clears it."""
        status = _coerce_enum(AnalysisStatus, status, "status")

        def apply(entries: dict[str, TrackRegistryEntry]) -> Optional[TrackRegistryEntry]:
            entry = _find_by_audio_path(entries, audio_path)
            if entry is None:
                return None
            entry.analysis.status = status
            if track_id is not _UNSET:
                entry.analysis.track_id = track_id
            if artifact_dir is not _UNSET:
                entry.analysis.artifact_dir = artifact_dir
            if analyzed_at is not _UNSET:
                entry.analysis.analyzed_at = analyzed_at
            entry.timestamps.updated_at = _now_iso()
            return entry

        return self._mutate(apply, write=lambda result: result is not None)

    def mutate(self, apply: Callable[[dict[str, TrackRegistryEntry]], T]) -> T:
        """Public form of the locked read-modify-write every method above uses, for callers (the devserver CLI, the
        duplicate-merge script) that need one custom change applied atomically. ``apply`` receives the entries
        freshly re-read from disk under the lock and mutates them in place."""
        return self._mutate(apply)

    def _mutate(self, apply: Callable[[dict[str, TrackRegistryEntry]], T], *,
                write: Optional[Callable[[T], bool]] = None) -> T:
        """Lock -> re-read the registry from disk -> apply -> write -> unlock. The in-memory view is replaced only
        after a successful write, so a failed write never leaves a phantom change in memory. ``write`` (optional)
        decides from apply's result whether anything changed; when it says no, the file is left untouched."""
        with storage.registry_lock(self.path):
            schema_version, entries = _read_entries(self.path)
            result = apply(entries)
            if write is None or write(result):
                storage.write_raw(self.path, schema_version, entries)
        self.schema_version, self._entries = schema_version, entries
        return result


def _read_entries(path: Path) -> tuple[int, dict[str, TrackRegistryEntry]]:
    if not path.exists():
        return SCHEMA_VERSION, {}
    raw = storage.validate_raw(storage.read_raw(path))
    return raw["schemaVersion"], storage.parse_entries(raw)


def _find_by_audio_path(entries: dict[str, TrackRegistryEntry], audio_path: str) -> Optional[TrackRegistryEntry]:
    wanted = normalize_audio_path(audio_path)
    for entry in entries.values():
        if normalize_audio_path(entry.path.current_audio_path) == wanted:
            return entry
    return None


def _require_entry(entries: dict[str, TrackRegistryEntry], registry_track_id: str) -> TrackRegistryEntry:
    entry = entries.get(registry_track_id)
    if entry is None:
        raise RegistryConflictError(f"no track registered with registryTrackId={registry_track_id!r}")
    return entry


def _generate_unused_id(entries: dict[str, TrackRegistryEntry]) -> str:
    for _ in range(10):
        candidate = str(uuid.uuid4())
        if candidate not in entries:
            return candidate
    # Practically unreachable at uuid4's collision rate; fail loudly
    # rather than ever silently reuse an existing id.
    raise RegistryConflictError("could not generate an unused registryTrackId after 10 attempts")


def load_registry(path: Union[str, Path] = DEFAULT_REGISTRY_PATH) -> TrackRegistry:
    """Module-level convenience wrapper around TrackRegistry.load()."""
    return TrackRegistry.load(path)
