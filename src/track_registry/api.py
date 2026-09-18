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

import copy
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional, Union

from . import storage
from .errors import RegistryConflictError, RegistryValidationError
from .schema import (
    DEFAULT_REGISTRY_PATH,
    SCHEMA_VERSION,
    AnalysisInfo,
    AnalysisStatus,
    ContentInfo,
    FileSignature,
    GroundTruthInfo,
    GroundTruthStatus,
    IngestMethod,
    MetadataInfo,
    PathInfo,
    PathStatus,
    RekordboxImportedStatus,
    RekordboxInfo,
    SourceInfo,
    SourcePlatform,
    Timestamps,
    TrackRegistryEntry,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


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
    instruction that registerTrack, etc. "persiste atomicamente"). This
    makes each call a self-contained, durable unit rather than requiring a
    separate explicit save() - callers who want to batch multiple changes
    into one disk write should mutate a loaded registry's entries directly
    and call save() once, but that is not exposed as a bulk API here.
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
        if not current_audio_path or not isinstance(current_audio_path, str):
            raise RegistryValidationError("current_audio_path is required and must be a non-empty string")

        source_platform = _coerce_enum(SourcePlatform, source_platform, "source_platform")
        ingest_method = _coerce_enum(IngestMethod, ingest_method, "ingest_method")
        path_status = _coerce_enum(PathStatus, path_status, "path_status")

        registry_track_id = self._generate_unused_id()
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

        self._entries[registry_track_id] = entry
        try:
            self.save()
        except Exception:
            # Roll back the in-memory mutation so a caller that catches this
            # and retries never sees a phantom, never-persisted entry.
            del self._entries[registry_track_id]
            raise
        return entry

    def _generate_unused_id(self) -> str:
        for _ in range(10):
            candidate = str(uuid.uuid4())
            if candidate not in self._entries:
                return candidate
        # Practically unreachable at uuid4's collision rate; fail loudly
        # rather than ever silently reuse an existing id.
        raise RegistryConflictError("could not generate an unused registryTrackId after 10 attempts")

    def _require_entry(self, registry_track_id: str) -> TrackRegistryEntry:
        entry = self._entries.get(registry_track_id)
        if entry is None:
            raise RegistryConflictError(f"no track registered with registryTrackId={registry_track_id!r}")
        return entry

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
        entry = self._require_entry(registry_track_id)
        status = _coerce_enum(AnalysisStatus, status, "status")
        snapshot = copy.deepcopy(entry)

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
        try:
            self.save()
        except Exception:
            self._entries[registry_track_id] = snapshot
            raise
        return entry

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
        entry = self._require_entry(registry_track_id)
        snapshot = copy.deepcopy(entry)

        resolved_path = ground_truth_path or entry.ground_truth.path
        if resolved_path is None and entry.analysis.artifact_dir:
            resolved_path = str(Path(entry.analysis.artifact_dir) / "section_ground_truth.json")

        if exists is None:
            if resolved_path is None:
                raise RegistryValidationError(
                    "refresh_ground_truth_status requires either exists=/boundary_count=, "
                    "an explicit ground_truth_path=, or an entry with analysis.artifact_dir set"
                )
            file_path = Path(resolved_path)
            exists = file_path.exists()
            if exists and boundary_count is None:
                with open(file_path, "r", encoding="utf-8") as f:
                    gt_data = json.load(f)  # read-only; never written by this method
                boundary_count = len(gt_data.get("boundaries", []))

        entry.ground_truth.status = GroundTruthStatus.PRESENT if exists else GroundTruthStatus.NONE
        entry.ground_truth.path = resolved_path
        entry.ground_truth.boundary_count = boundary_count if exists else None
        entry.ground_truth.last_verified_at = _now_iso()

        entry.timestamps.updated_at = _now_iso()
        try:
            self.save()
        except Exception:
            self._entries[registry_track_id] = snapshot
            raise
        return entry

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
        entry = self._require_entry(registry_track_id)
        snapshot = copy.deepcopy(entry)

        if imported_status is not _UNSET:
            entry.rekordbox.imported_status = _coerce_enum(
                RekordboxImportedStatus, imported_status, "imported_status"
            )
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
        try:
            self.save()
        except Exception:
            self._entries[registry_track_id] = snapshot
            raise
        return entry

    def set_notes(self, registry_track_id: str, notes: Optional[str]) -> TrackRegistryEntry:
        """R6: freeform provenance note (schema section 6's `notes` field
        already existed since R1 but had no setter - added here, minimal
        and additive, same rollback-on-save-failure pattern as every other
        update_* method). Used by backfill scripts to record which pipeline
        an entry's facts actually came from when that isn't obvious from
        the other fields alone (e.g. a legacy pre-Registry track whose
        analysis.trackId is a Trainer export slug, not a New Official
        Library sha256 hash)."""
        entry = self._require_entry(registry_track_id)
        snapshot = copy.deepcopy(entry)
        entry.notes = notes
        entry.timestamps.updated_at = _now_iso()
        try:
            self.save()
        except Exception:
            self._entries[registry_track_id] = snapshot
            raise
        return entry


def load_registry(path: Union[str, Path] = DEFAULT_REGISTRY_PATH) -> TrackRegistry:
    """Module-level convenience wrapper around TrackRegistry.load()."""
    return TrackRegistry.load(path)
