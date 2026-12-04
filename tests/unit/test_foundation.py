import io
import json
import logging

import pytest

from src.errors import ConfigurationError, ProcessingError, VoiceGuardError
from src.logging_config import configure_logging
from src.settings import Settings


def test_settings_defaults_and_case_normalization():
    assert Settings.from_env({}) == Settings()
    assert Settings.from_env({"VOICEGUARD_ENVIRONMENT": "TEST", "VOICEGUARD_LOG_LEVEL": "debug"}) == Settings("test", "DEBUG")


@pytest.mark.parametrize("env", [
    {"VOICEGUARD_ENVIRONMENT": "prod"}, {"VOICEGUARD_LOG_LEVEL": "verbose"},
    {"VOICEGUARD_LOG_LEVEL": ""},
])
def test_invalid_settings_fail_closed(env):
    with pytest.raises(ConfigurationError):
        Settings.from_env(env)


def test_exception_type_has_stable_code():
    assert isinstance(ProcessingError(), VoiceGuardError)
    assert ProcessingError.code == "PROCESSING_ERROR"


def test_logging_is_structured_and_ignores_unapproved_extra():
    stream = io.StringIO()
    configure_logging(Settings(log_level="DEBUG"), logging.StreamHandler(stream))
    logging.getLogger("voiceguard.test").info("evaluation complete", extra={"transcript": "secret"})
    payload = json.loads(stream.getvalue())
    assert payload["level"] == "INFO"
    assert payload["message"] == "evaluation complete"
    assert "secret" not in stream.getvalue()


def test_reconfigure_does_not_duplicate_logs():
    first, second = io.StringIO(), io.StringIO()
    configure_logging(Settings(), logging.StreamHandler(first))
    configure_logging(Settings(), logging.StreamHandler(second))
    logging.getLogger("voiceguard").warning("one event")
    assert first.getvalue() == ""
    assert len(second.getvalue().splitlines()) == 1
