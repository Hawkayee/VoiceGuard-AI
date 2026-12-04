"""JSON logging with a restricted schema; callers must not log sensitive data."""

import json
import logging
from datetime import datetime, timezone

from src.settings import Settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Do not serialize arbitrary `extra`, exception messages, or stack traces.
        return json.dumps(payload, ensure_ascii=True)


def configure_logging(settings: Settings, handler: logging.Handler | None = None) -> None:
    """Configure only the application logger and avoid accumulating handlers."""
    logger = logging.getLogger("voiceguard")
    for existing in logger.handlers[:]:
        if getattr(existing, "_voiceguard_handler", False):
            logger.removeHandler(existing)
            existing.close()
    target = handler if handler is not None else logging.StreamHandler()
    target.setFormatter(JsonFormatter())
    target._voiceguard_handler = True
    logger.addHandler(target)
    logger.setLevel(settings.log_level)
    logger.propagate = False
