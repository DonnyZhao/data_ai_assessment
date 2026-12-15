"""Settings, first match wins: the environment, then .env.local, then the defaults.

An invalid value stops the service before anything runs (A13). Messages never repeat a value.
"""
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env.local"
PREFIX = "GOVSQL_"
SOURCES = ("saved", "provider")
WAREHOUSES = ("duckdb", "snowflake")
# Read from the environment only, never from a file in this repository.
SNOWFLAKE_NAMES = ("SNOWFLAKE_ACCOUNT", "SNOWFLAKE_USER_SVC", "SNOWFLAKE_ROLE", "SNOWFLAKE_WAREHOUSE",
                   "SNOWFLAKE_DATABASE", "SNOWFLAKE_PRIVATE_KEY_PATH")
LINE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    state_dir: Path
    row_limit: int = 100
    approval_ttl_seconds: int = 3600
    timeout_seconds: int = 5
    memory_limit_mb: int = 256
    sql_source: str = "saved"
    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str = field(default="", repr=False)
    llm_timeout_seconds: int = 20
    review_base_url: str = ""
    review_model: str = ""
    review_api_key: str = field(default="", repr=False)
    review_timeout_seconds: int = 20
    warehouse: str = "duckdb"  # where the marts are read: the local file, or Snowflake (phase 6)

    @property
    def dialect(self) -> str:
        return "snowflake" if self.warehouse == "snowflake" else "duckdb"

    @property
    def dialect_name(self) -> str:
        return "Snowflake" if self.warehouse == "snowflake" else "DuckDB"

    @property
    def review_enabled(self) -> bool:
        """A second model reviews the SQL the first one wrote, when both settings are present."""
        return bool(self.review_base_url and self.review_model)

    @property
    def build_db(self) -> Path:
        return self.state_dir / "build.duckdb"

    @property
    def serving_db(self) -> Path:
        return self.state_dir / "serving.duckdb"

    @property
    def bundle(self) -> Path:
        return self.state_dir / "bundle.json"

    @property
    def records_db(self) -> Path:
        return self.state_dir / "records.sqlite"

    @property
    def log_file(self) -> Path:
        return self.state_dir / "service.log"


def read_env_file(path: Path) -> dict[str, str]:
    """Only GOVSQL_ names are kept. A key in a file other users can read is refused."""
    if not path.is_file():
        return {}
    values: dict[str, str] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = LINE.match(line)
        if not match:
            raise ConfigError(f"{path.name} line {number} is not NAME=value")
        name, value = match.group(1), match.group(2).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if name.startswith(PREFIX):
            values[name] = value
    if (values.get(f"{PREFIX}LLM_API_KEY") or values.get(f"{PREFIX}REVIEW_API_KEY")) and path.stat().st_mode & 0o077:
        raise ConfigError(f"{path.name} holds a key and other users can read it: run chmod 600 {path.name}")
    return values


def load_settings(env: Mapping[str, str] | None = None, env_file: Path | None = None) -> Settings:
    env = os.environ if env is None else env
    merged = {**read_env_file(ENV_FILE if env_file is None else env_file),
              **{k: v for k, v in env.items() if k.startswith(PREFIX)}}

    def number(name: str, default: int, low: int, high: int) -> int:
        raw = merged.get(name, str(default))
        if not raw.isdigit() or not low <= int(raw) <= high:
            raise ConfigError(f"{name} must be a whole number from {low} to {high}")
        return int(raw)

    source = merged.get("GOVSQL_SQL_SOURCE", "saved")
    if source not in SOURCES:
        raise ConfigError(f"GOVSQL_SQL_SOURCE must be one of {', '.join(SOURCES)}")
    base_url = merged.get("GOVSQL_LLM_BASE_URL", "")
    model = merged.get("GOVSQL_LLM_MODEL", "")
    if source == "provider":
        if not base_url.startswith(("http://", "https://")):
            raise ConfigError("GOVSQL_LLM_BASE_URL must be an http or https address when the source is provider")
        if not model:
            raise ConfigError("GOVSQL_LLM_MODEL is required when the source is provider")

    review_url = merged.get("GOVSQL_REVIEW_BASE_URL", "")
    review_model = merged.get("GOVSQL_REVIEW_MODEL", "")
    if review_url or review_model:
        if not review_url.startswith(("http://", "https://")):
            raise ConfigError("GOVSQL_REVIEW_BASE_URL must be an http or https address when a reviewer is set")
        if not review_model:
            raise ConfigError("GOVSQL_REVIEW_MODEL is required when a reviewer is set")

    warehouse = merged.get("GOVSQL_WAREHOUSE", "duckdb")
    if warehouse not in WAREHOUSES:
        raise ConfigError(f"GOVSQL_WAREHOUSE must be one of {', '.join(WAREHOUSES)}")
    if warehouse == "snowflake":
        missing = [name for name in SNOWFLAKE_NAMES if not env.get(name)]
        if missing:
            raise ConfigError(f"GOVSQL_WAREHOUSE=snowflake needs these variables: {', '.join(missing)}")

    return Settings(
        state_dir=Path(merged.get("GOVSQL_STATE_DIR") or ROOT / "var").resolve(),
        row_limit=number("GOVSQL_ROW_LIMIT", 100, 1, 1000),
        approval_ttl_seconds=number("GOVSQL_APPROVAL_TTL_SECONDS", 3600, 1, 86400),
        timeout_seconds=number("GOVSQL_TIMEOUT_SECONDS", 5, 1, 60),
        memory_limit_mb=number("GOVSQL_MEMORY_LIMIT_MB", 256, 64, 4096),
        sql_source=source,
        llm_base_url=base_url,
        llm_model=model,
        llm_api_key=merged.get("GOVSQL_LLM_API_KEY", ""),
        llm_timeout_seconds=number("GOVSQL_LLM_TIMEOUT_SECONDS", 20, 1, 120),
        review_base_url=review_url,
        review_model=review_model,
        review_api_key=merged.get("GOVSQL_REVIEW_API_KEY", ""),
        review_timeout_seconds=number("GOVSQL_REVIEW_TIMEOUT_SECONDS", 20, 1, 120),
        warehouse=warehouse,
    )
