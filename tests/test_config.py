"""Settings: defaults, the private .env.local, and A13 (an invalid setting stops the service)."""
from pathlib import Path

import pytest

from governed_sql.config import ConfigError, load_settings


def write(path: Path, text: str, mode: int = 0o600) -> Path:
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)
    return path


def test_defaults_need_nothing(tmp_path: Path) -> None:
    settings = load_settings({}, tmp_path / "missing")
    assert settings.row_limit == 100 and settings.sql_source == "saved" and settings.llm_api_key == ""


@pytest.mark.parametrize(("name", "value"), [
    ("GOVSQL_ROW_LIMIT", "0"), ("GOVSQL_ROW_LIMIT", "many"), ("GOVSQL_TIMEOUT_SECONDS", "999"),
    ("GOVSQL_APPROVAL_TTL_SECONDS", "-5"), ("GOVSQL_SQL_SOURCE", "magic"),
])
def test_an_invalid_value_stops_the_service(tmp_path: Path, name: str, value: str) -> None:
    with pytest.raises(ConfigError, match=name):
        load_settings({name: value}, tmp_path / "missing")


def test_values_come_from_the_file_and_the_environment_wins(tmp_path: Path) -> None:
    file = write(tmp_path / ".env.local", "# private\nGOVSQL_ROW_LIMIT=50\nexport GOVSQL_TIMEOUT_SECONDS='9'\n")
    assert load_settings({}, file).row_limit == 50
    assert load_settings({}, file).timeout_seconds == 9
    assert load_settings({"GOVSQL_ROW_LIMIT": "70"}, file).row_limit == 70


def test_only_govsql_names_are_read(tmp_path: Path) -> None:
    file = write(tmp_path / ".env.local", "LLM_MODE=paid\nGOVSQL_ROW_LIMIT=5\n")
    assert load_settings({}, file).row_limit == 5


def test_a_bad_line_stops_the_service_without_repeating_it(tmp_path: Path) -> None:
    file = write(tmp_path / ".env.local", "GOVSQL_LLM_API_KEY sk-secret-value\n")
    with pytest.raises(ConfigError, match="line 1") as error:
        load_settings({}, file)
    assert "sk-secret-value" not in str(error.value)


def test_a_provider_needs_an_endpoint_and_a_model(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="GOVSQL_LLM_BASE_URL"):
        load_settings({"GOVSQL_SQL_SOURCE": "provider"}, tmp_path / "missing")
    with pytest.raises(ConfigError, match="GOVSQL_LLM_MODEL"):
        load_settings({"GOVSQL_SQL_SOURCE": "provider", "GOVSQL_LLM_BASE_URL": "http://localhost:11434/v1"},
                      tmp_path / "missing")
    with pytest.raises(ConfigError, match="GOVSQL_LLM_BASE_URL"):
        load_settings({"GOVSQL_SQL_SOURCE": "provider", "GOVSQL_LLM_BASE_URL": "file:///etc", "GOVSQL_LLM_MODEL": "m"},
                      tmp_path / "missing")


def test_the_key_never_appears_in_a_printout(tmp_path: Path) -> None:
    file = write(tmp_path / ".env.local", "GOVSQL_LLM_API_KEY=sk-secret-value\n")
    settings = load_settings({}, file)
    assert settings.llm_api_key == "sk-secret-value"
    assert "sk-secret-value" not in repr(settings)


def test_a_key_in_a_readable_file_is_refused(tmp_path: Path) -> None:
    file = write(tmp_path / ".env.local", "GOVSQL_LLM_API_KEY=sk-secret-value\n", mode=0o644)
    with pytest.raises(ConfigError, match="chmod 600") as error:
        load_settings({}, file)
    assert "sk-secret-value" not in str(error.value)
    write(file, "GOVSQL_ROW_LIMIT=5\n", mode=0o644)  # no key, so permissions do not matter
    assert load_settings({}, file).row_limit == 5
