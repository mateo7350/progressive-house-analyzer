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
