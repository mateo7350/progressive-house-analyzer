"""Exceptions for the Track Registry. Failures are loud, never silently repaired."""


class RegistryError(Exception):
    """Base class for all Track Registry errors."""


class RegistryValidationError(RegistryError):
    """Raised when registry data (loaded or about to be written) fails schema validation."""


class RegistryCorruptionError(RegistryError):
    """Raised when the registry file (and its backup, if any) cannot be parsed at all."""


class RegistryConflictError(RegistryError):
    """Raised when an operation targets a track id that does not exist, or a duplicate
    would be created where the design forbids it (e.g. reusing a registryTrackId)."""


class RegistryDuplicateTrackError(RegistryConflictError):
    """Raised when registering an audio file that already has an entry. Identity is the
    normalized audio path (schema.normalize_audio_path); ``existing`` is that entry."""

    def __init__(self, message: str, existing):
        super().__init__(message)
        self.existing = existing


class RegistrySourceConflictError(RegistryConflictError):
    """Raised when an import's source URL is already registered for a different audio file that still exists."""


class RegistryLockTimeoutError(RegistryError):
    """Raised when the registry write lock could not be acquired in time (another writer
    is still holding a fresh lock). Nothing was written."""
