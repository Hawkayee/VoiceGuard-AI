"""Explicit environment-backed application settings."""

from dataclasses import dataclass
from typing import Mapping
import os

from src.errors import ConfigurationError


@dataclass(frozen=True, slots=True)
class Settings:
    environment: str = "development"
    log_level: str = "INFO"

    def __post_init__(self) -> None:
        if self.environment not in {"development", "test", "production"}:
            raise ConfigurationError("Unsupported VOICEGUARD_ENVIRONMENT")
        if self.log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ConfigurationError("Unsupported VOICEGUARD_LOG_LEVEL")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "Settings":
        source = os.environ if environ is None else environ
        return cls(
            environment=source.get("VOICEGUARD_ENVIRONMENT", "development").lower(),
            log_level=source.get("VOICEGUARD_LOG_LEVEL", "INFO").upper(),
        )
