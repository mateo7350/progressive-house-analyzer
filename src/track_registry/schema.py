"""Track Registry V1 schema - dataclasses + enums matching
docs/TRACK_REGISTRY_V1_DESIGN.md section 6 (post R1-approval UUID4 revision).

Field names are snake_case on disk, matching the convention already used by
data/new_library_analysis/<id>/summary.json (track_id, audio_path,
source_url, ...). registryTrackId in the design doc's prose is
registry_track_id here.

Every dataclass has to_dict()/from_dict() for a stable, explicit JSON shape -
no generic dataclasses.asdict() reliance, so renaming a Python field never
silently renames the on-disk key.
"""
from __future__ import annotations

import dataclasses
import enum
from pathlib import Path
from typing import Any, Optional

from .errors import RegistryValidationError

SCHEMA_VERSION = 1
ENTRY_SCHEMA_VERSION = 1

# Repo-relative default; callers in tests/scripts should pass an explicit
# path rather than rely on cwd.
DEFAULT_REGISTRY_PATH = Path(__file__).resolve().parents[2] / "data" / "track_registry.json"


def normalize_audio_path(path: str) -> str:
    """The ONE rule for "is this the same track": the audio path with backslashes turned into forward slashes
    and lower-cased (Windows paths are case-insensitive). Every code path that creates an entry - Python
    directly, and the devserver through scripts/product/track_registry_cli.py - dedupes with it."""
    return str(path).replace("\\", "/").lower()


class _StrEnum(str, enum.Enum):
    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return self.value


class AnalysisStatus(_StrEnum):
    NOT_ANALYZED = "NOT_ANALYZED"
    RUNNING = "RUNNING"
    READY = "READY"
    FAILED = "FAILED"
    STALE = "STALE"


class GroundTruthStatus(_StrEnum):
    NONE = "NONE"
    PRESENT = "PRESENT"


class RekordboxImportedStatus(_StrEnum):
    NOT_IMPORTED = "NOT_IMPORTED"
    IMPORTED = "IMPORTED"
    UNKNOWN = "UNKNOWN"


class RekordboxSendStatus(_StrEnum):
    """2026-10-07: where a Discover-imported track stands in the (future) "Enviar a Rekordbox" flow - distinct
    from RekordboxImportedStatus above, which is about whether the track is confirmed to already exist for real
    in Rekordbox (used for Trainer eligibility, set by the sync/backfill scripts). This one is set by PHA's own
    Discover import and, later, by the batch sender - never by anything that reads real Rekordbox state."""
    IMPORTED = "imported"
    SENT_PENDING_ANALYSIS = "sent_pending_analysis"
    ANALYZED = "analyzed"


class PathStatus(_StrEnum):
    OK = "OK"
    MISSING = "MISSING"
    UNVERIFIED = "UNVERIFIED"
    POSSIBLY_REPLACED = "POSSIBLY_REPLACED"


class SourcePlatform(_StrEnum):
    BANDCAMP = "bandcamp"
    MANUAL = "manual"
    REKORDBOX_EXISTING = "rekordbox_existing"
    OTHER = "other"


class IngestMethod(_StrEnum):
    BANDCAMP_IMPORT = "bandcamp_import"
    MANUAL_ADD = "manual_add"
    LEGACY_SCAN = "legacy_scan"
    REKORDBOX_SCAN = "rekordbox_scan"
    OTHER = "other"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RegistryValidationError(message)


def _enum_from(enum_cls, value: Any, field_name: str):
    if isinstance(value, enum_cls):
        return value
    _require(isinstance(value, str), f"{field_name} must be a string, got {type(value).__name__}")
    try:
        return enum_cls(value)
    except ValueError:
        valid = ", ".join(m.value for m in enum_cls)
        raise RegistryValidationError(f"{field_name}={value!r} is not one of: {valid}")


def _optional_str(value: Any, field_name: str) -> Optional[str]:
    if value is None:
        return None
    _require(isinstance(value, str), f"{field_name} must be a string or null, got {type(value).__name__}")
    return value


def _optional_number(value: Any, field_name: str):
    if value is None:
        return None
    _require(isinstance(value, (int, float)) and not isinstance(value, bool), f"{field_name} must be a number or null")
    return value


def _optional_bool(value: Any, field_name: str) -> Optional[bool]:
    if value is None:
        return None
    _require(isinstance(value, bool), f"{field_name} must be a boolean or null, got {type(value).__name__}")
    return value


@dataclasses.dataclass
class FileSignature:
    size_bytes: int
    mtime_ms: float

    def to_dict(self) -> dict:
        return {"size_bytes": self.size_bytes, "mtime_ms": self.mtime_ms}

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> Optional["FileSignature"]:
        if data is None:
            return None
        _require(isinstance(data, dict), "path.file_signature must be an object or null")
        _require("size_bytes" in data and "mtime_ms" in data, "path.file_signature requires size_bytes and mtime_ms")
        return cls(size_bytes=data["size_bytes"], mtime_ms=data["mtime_ms"])


@dataclasses.dataclass
class SourceInfo:
    source_platform: SourcePlatform
    ingest_method: IngestMethod
    source_url: Optional[str] = None
    original_audio_path: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "source_platform": self.source_platform.value,
            "ingest_method": self.ingest_method.value,
            "source_url": self.source_url,
            "original_audio_path": self.original_audio_path,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SourceInfo":
        _require(isinstance(data, dict), "source must be an object")
        _require("source_platform" in data, "source.source_platform is required")
        _require("ingest_method" in data, "source.ingest_method is required")
        return cls(
            source_platform=_enum_from(SourcePlatform, data["source_platform"], "source.source_platform"),
            ingest_method=_enum_from(IngestMethod, data["ingest_method"], "source.ingest_method"),
            source_url=_optional_str(data.get("source_url"), "source.source_url"),
            original_audio_path=_optional_str(data.get("original_audio_path"), "source.original_audio_path"),
        )


@dataclasses.dataclass
class ContentInfo:
    audio_signature: Optional[str] = None

    def to_dict(self) -> dict:
        return {"audio_signature": self.audio_signature}

    @classmethod
    def from_dict(cls, data: dict) -> "ContentInfo":
        data = data or {}
        _require(isinstance(data, dict), "content must be an object")
        return cls(audio_signature=_optional_str(data.get("audio_signature"), "content.audio_signature"))


@dataclasses.dataclass
class PathInfo:
    current_audio_path: str
    status: PathStatus
    last_verified_at: Optional[str] = None
    file_signature: Optional[FileSignature] = None

    def to_dict(self) -> dict:
        return {
            "current_audio_path": self.current_audio_path,
            "status": self.status.value,
            "last_verified_at": self.last_verified_at,
            "file_signature": self.file_signature.to_dict() if self.file_signature else None,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "PathInfo":
        _require(isinstance(data, dict), "path must be an object")
        _require("current_audio_path" in data, "path.current_audio_path is required")
        _require(isinstance(data["current_audio_path"], str), "path.current_audio_path must be a string")
        _require("status" in data, "path.status is required")
        return cls(
            current_audio_path=data["current_audio_path"],
            status=_enum_from(PathStatus, data["status"], "path.status"),
            last_verified_at=_optional_str(data.get("last_verified_at"), "path.last_verified_at"),
            file_signature=FileSignature.from_dict(data.get("file_signature")),
        )


@dataclasses.dataclass
class MetadataInfo:
    title: Optional[str] = None
    artist: Optional[str] = None
    duration_seconds: Optional[float] = None
    bpm: Optional[float] = None
    key: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "artist": self.artist,
            "duration_seconds": self.duration_seconds,
            "bpm": self.bpm,
            "key": self.key,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MetadataInfo":
        data = data or {}
        _require(isinstance(data, dict), "metadata must be an object")
        return cls(
            title=_optional_str(data.get("title"), "metadata.title"),
            artist=_optional_str(data.get("artist"), "metadata.artist"),
            duration_seconds=_optional_number(data.get("duration_seconds"), "metadata.duration_seconds"),
            bpm=_optional_number(data.get("bpm"), "metadata.bpm"),
            key=_optional_str(data.get("key"), "metadata.key"),
        )


@dataclasses.dataclass
class AnalysisInfo:
    status: AnalysisStatus
    track_id: Optional[str] = None
    pipeline_version: Optional[str] = None
    artifact_dir: Optional[str] = None
    analyzed_at: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "track_id": self.track_id,
            "pipeline_version": self.pipeline_version,
            "artifact_dir": self.artifact_dir,
            "analyzed_at": self.analyzed_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AnalysisInfo":
        _require(isinstance(data, dict), "analysis must be an object")
        _require("status" in data, "analysis.status is required")
        return cls(
            status=_enum_from(AnalysisStatus, data["status"], "analysis.status"),
            track_id=_optional_str(data.get("track_id"), "analysis.track_id"),
            pipeline_version=_optional_str(data.get("pipeline_version"), "analysis.pipeline_version"),
            artifact_dir=_optional_str(data.get("artifact_dir"), "analysis.artifact_dir"),
            analyzed_at=_optional_str(data.get("analyzed_at"), "analysis.analyzed_at"),
        )


@dataclasses.dataclass
class GroundTruthInfo:
    status: GroundTruthStatus
    path: Optional[str] = None
    boundary_count: Optional[int] = None
    last_verified_at: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "path": self.path,
            "boundary_count": self.boundary_count,
            "last_verified_at": self.last_verified_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "GroundTruthInfo":
        _require(isinstance(data, dict), "ground_truth must be an object")
        _require("status" in data, "ground_truth.status is required")
        return cls(
            status=_enum_from(GroundTruthStatus, data["status"], "ground_truth.status"),
            path=_optional_str(data.get("path"), "ground_truth.path"),
            boundary_count=_optional_number(data.get("boundary_count"), "ground_truth.boundary_count"),
            last_verified_at=_optional_str(data.get("last_verified_at"), "ground_truth.last_verified_at"),
        )


@dataclasses.dataclass
class RekordboxInfo:
    imported_status: RekordboxImportedStatus
    content_id: Optional[str] = None
    folder_path_at_verification: Optional[str] = None
    anlz_available: Optional[bool] = None
    waveform_usable: Optional[bool] = None
    last_verified_at: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "imported_status": self.imported_status.value,
            "content_id": self.content_id,
            "folder_path_at_verification": self.folder_path_at_verification,
            "anlz_available": self.anlz_available,
            "waveform_usable": self.waveform_usable,
            "last_verified_at": self.last_verified_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RekordboxInfo":
        _require(isinstance(data, dict), "rekordbox must be an object")
        _require("imported_status" in data, "rekordbox.imported_status is required")
        return cls(
            imported_status=_enum_from(RekordboxImportedStatus, data["imported_status"], "rekordbox.imported_status"),
            content_id=_optional_str(data.get("content_id"), "rekordbox.content_id"),
            folder_path_at_verification=_optional_str(
                data.get("folder_path_at_verification"), "rekordbox.folder_path_at_verification"
            ),
            anlz_available=_optional_bool(data.get("anlz_available"), "rekordbox.anlz_available"),
            waveform_usable=_optional_bool(data.get("waveform_usable"), "rekordbox.waveform_usable"),
            last_verified_at=_optional_str(data.get("last_verified_at"), "rekordbox.last_verified_at"),
        )


@dataclasses.dataclass
class DiscoverClassificationInfo:
    """2026-10-07 (Discover "Fase 1"): the rating/color/target-playlist the user chose at import time, and where
    the track stands in the (future, not-yet-implemented) "Enviar a Rekordbox" flow. Optional/additive section -
    an entry with none of this (every entry before today) reads back with all fields None/the default status, no
    migration needed."""
    rating: Optional[int] = None
    color: Optional[str] = None
    playlist_name: Optional[str] = None
    rekordbox_status: RekordboxSendStatus = RekordboxSendStatus.IMPORTED

    def to_dict(self) -> dict:
        return {
            "rating": self.rating,
            "color": self.color,
            "playlist_name": self.playlist_name,
            "rekordbox_status": self.rekordbox_status.value,
        }

    @classmethod
    def from_dict(cls, data: Optional[dict]) -> "DiscoverClassificationInfo":
        data = data or {}
        _require(isinstance(data, dict), "discover_classification must be an object")
        rating = data.get("rating")
        if rating is not None:
            _require(isinstance(rating, int) and not isinstance(rating, bool) and 0 <= rating <= 5,
                     "discover_classification.rating must be an int 0-5 or null")
        return cls(
            rating=rating,
            color=_optional_str(data.get("color"), "discover_classification.color"),
            playlist_name=_optional_str(data.get("playlist_name"), "discover_classification.playlist_name"),
            rekordbox_status=_enum_from(RekordboxSendStatus, data.get("rekordbox_status", RekordboxSendStatus.IMPORTED.value),
                                        "discover_classification.rekordbox_status"),
        )


@dataclasses.dataclass
class Timestamps:
    registered_at: str
    updated_at: str

    def to_dict(self) -> dict:
        return {"registered_at": self.registered_at, "updated_at": self.updated_at}

    @classmethod
    def from_dict(cls, data: dict) -> "Timestamps":
        _require(isinstance(data, dict), "timestamps must be an object")
        _require("registered_at" in data, "timestamps.registered_at is required")
        _require("updated_at" in data, "timestamps.updated_at is required")
        _require(isinstance(data["registered_at"], str), "timestamps.registered_at must be a string")
        _require(isinstance(data["updated_at"], str), "timestamps.updated_at must be a string")
        return cls(registered_at=data["registered_at"], updated_at=data["updated_at"])


@dataclasses.dataclass
class TrackRegistryEntry:
    registry_track_id: str
    source: SourceInfo
    path: PathInfo
    analysis: AnalysisInfo
    ground_truth: GroundTruthInfo
    rekordbox: RekordboxInfo
    timestamps: Timestamps
    content: ContentInfo = dataclasses.field(default_factory=ContentInfo)
    metadata: MetadataInfo = dataclasses.field(default_factory=MetadataInfo)
    discover_classification: DiscoverClassificationInfo = dataclasses.field(default_factory=DiscoverClassificationInfo)
    entry_schema_version: int = ENTRY_SCHEMA_VERSION
    notes: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "registry_track_id": self.registry_track_id,
            "entry_schema_version": self.entry_schema_version,
            "source": self.source.to_dict(),
            "content": self.content.to_dict(),
            "path": self.path.to_dict(),
            "metadata": self.metadata.to_dict(),
            "analysis": self.analysis.to_dict(),
            "ground_truth": self.ground_truth.to_dict(),
            "rekordbox": self.rekordbox.to_dict(),
            "discover_classification": self.discover_classification.to_dict(),
            "timestamps": self.timestamps.to_dict(),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, key: str, data: dict) -> "TrackRegistryEntry":
        _require(isinstance(data, dict), f"track entry {key!r} must be an object")
        _require("registry_track_id" in data, f"track entry {key!r} is missing registry_track_id")
        _require(
            data["registry_track_id"] == key,
            f"track entry key {key!r} does not match its own registry_track_id "
            f"{data['registry_track_id']!r}",
        )
        for required_section in ("source", "path", "analysis", "ground_truth", "rekordbox", "timestamps"):
            _require(required_section in data, f"track entry {key!r} is missing required section {required_section!r}")

        entry_schema_version = data.get("entry_schema_version", ENTRY_SCHEMA_VERSION)
        _require(isinstance(entry_schema_version, int), f"track entry {key!r}: entry_schema_version must be an int")

        notes = _optional_str(data.get("notes"), f"track entry {key!r}: notes")

        return cls(
            registry_track_id=data["registry_track_id"],
            entry_schema_version=entry_schema_version,
            source=SourceInfo.from_dict(data["source"]),
            content=ContentInfo.from_dict(data.get("content", {})),
            path=PathInfo.from_dict(data["path"]),
            metadata=MetadataInfo.from_dict(data.get("metadata", {})),
            analysis=AnalysisInfo.from_dict(data["analysis"]),
            ground_truth=GroundTruthInfo.from_dict(data["ground_truth"]),
            rekordbox=RekordboxInfo.from_dict(data["rekordbox"]),
            discover_classification=DiscoverClassificationInfo.from_dict(data.get("discover_classification")),
            timestamps=Timestamps.from_dict(data["timestamps"]),
            notes=notes,
        )
