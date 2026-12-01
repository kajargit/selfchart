import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.fixture
def environment(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///test.db")
    monkeypatch.setenv("FILES_DIR", str(tmp_path))
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")
    return monkeypatch


def missing_fields(error: ValidationError) -> set[str]:
    return {str(item["loc"][0]) for item in error.errors()}


def test_valid_settings_are_read_from_environment(environment):
    environment.setenv("SESSION_COOKIE_SECURE", "true")
    settings = Settings()
    assert settings.database_url == "sqlite+aiosqlite:///test.db"
    assert settings.session_cookie_secure is True


def test_all_missing_settings_are_reported_at_once(environment):
    environment.delenv("DATABASE_URL")
    environment.delenv("SESSION_COOKIE_SECURE")
    environment.delenv("FILES_DIR")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert missing_fields(error.value) == {"database_url", "session_cookie_secure", "files_dir"}


def test_blank_database_url_is_rejected(environment):
    environment.setenv("DATABASE_URL", "   ")
    with pytest.raises(ValidationError) as error:
        Settings()
    assert missing_fields(error.value) == {"database_url"}


@pytest.mark.parametrize("value", ["yes", "1", "True", ""])
def test_session_cookie_secure_accepts_only_true_or_false(environment, value):
    environment.setenv("SESSION_COOKIE_SECURE", value)
    with pytest.raises(ValidationError) as error:
        Settings()
    assert missing_fields(error.value) == {"session_cookie_secure"}


def test_files_dir_must_exist(environment, tmp_path):
    environment.setenv("FILES_DIR", str(tmp_path / "missing"))
    with pytest.raises(ValidationError) as error:
        Settings()
    assert missing_fields(error.value) == {"files_dir"}
