"""Shared application exception types with stable, non-sensitive codes."""


class VoiceGuardError(Exception):
    """Base for application failures; do not include sensitive data in messages."""

    code = "VOICEGUARD_ERROR"


class ConfigurationError(VoiceGuardError):
    """Configuration is invalid or incomplete."""

    code = "CONFIGURATION_ERROR"


class ValidationError(VoiceGuardError):
    """Input is invalid for an application operation."""

    code = "VALIDATION_ERROR"


class ProcessingError(VoiceGuardError):
    """An operation could not be completed."""

    code = "PROCESSING_ERROR"
