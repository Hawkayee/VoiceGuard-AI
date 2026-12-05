"""Local synthetic-only API wiring; credentials must be set externally."""
import json
import os
from pathlib import Path

from examples.audit_demo import demo_service
from src.api.app import Credential, create_app
from src.settings import Settings
from src.storage.sqlite_store import SQLiteStore


def create_local_app():
    settings = Settings.from_env()
    if settings.environment == "production":
        raise ValueError("Synthetic API cannot run in production")
    try:
        values = json.loads(os.environ["VOICEGUARD_API_CREDENTIALS"])
        if not isinstance(values, list) or not values:
            raise ValueError
        credentials = tuple(Credential(**item) for item in values)
    except (KeyError, TypeError, ValueError):
        raise ValueError("VOICEGUARD_API_CREDENTIALS must configure local credentials") from None
    path = Path(os.environ.get("VOICEGUARD_DB_PATH", "voiceguard-local.sqlite3"))
    demo_mode = os.environ.get("VOICEGUARD_DEMO_MODE", "0") == "1"
    return create_app(service=demo_service(), store=SQLiteStore(path), credentials=credentials, settings=settings, demo_mode=demo_mode)
