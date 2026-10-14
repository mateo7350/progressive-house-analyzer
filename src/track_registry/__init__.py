"""Track Registry V1 - index/control-plane over track identity and state.

Implements the schema and access layer approved in
docs/TRACK_REGISTRY_V1_DESIGN.md (R1 scope: schema + persistence + access
layer only - no integration with Bandcamp import, Analyze, Prepare,
Discover, Mix Trainer, or Rekordbox).

Public API re-exported here is the whole intended surface for this module;
avoid importing from the submodules directly outside this package.
"""

from .api import TrackRegistry, load_registry, strip_artist_prefix
from .errors import (
    RegistryConflictError,
    RegistryCorruptionError,
    RegistryDuplicateTrackError,
    RegistryError,
    RegistryLockTimeoutError,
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

__all__ = [
    "TrackRegistry",
    "load_registry",
    "strip_artist_prefix",
    "RegistryError",
    "RegistryValidationError",
    "RegistryCorruptionError",
    "RegistryConflictError",
    "RegistryDuplicateTrackError",
    "RegistryLockTimeoutError",
    "RegistrySourceConflictError",
    "normalize_audio_path",
    "DEFAULT_REGISTRY_PATH",
    "SCHEMA_VERSION",
    "TrackRegistryEntry",
    "SourceInfo",
    "ContentInfo",
    "PathInfo",
    "FileSignature",
    "MetadataInfo",
    "AnalysisInfo",
    "GroundTruthInfo",
    "RekordboxInfo",
    "Timestamps",
    "AnalysisStatus",
    "GroundTruthStatus",
    "RekordboxImportedStatus",
    "PathStatus",
    "SourcePlatform",
    "IngestMethod",
    "DiscoverClassificationInfo",
    "RekordboxSendStatus",
]
