"""Settings from the environment. An invalid value stops the service before anything runs (A13)."""
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    state_dir: Path
    row_limit: int = 100
    approval_ttl_seconds: int = 3600
    timeout_seconds: int = 5
    memory_limit_mb: int = 256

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


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    env = os.environ if env is None else env

    def number(name: str, default: int, low: int, high: int) -> int:
        raw = env.get(name, str(default))
        if not raw.isdigit() or not low <= int(raw) <= high:
            raise ConfigError(f"{name} must be a whole number from {low} to {high}, not {raw!r}")
        return int(raw)

    return Settings(
        state_dir=Path(env.get("GOVSQL_STATE_DIR") or ROOT / "var").resolve(),
        row_limit=number("GOVSQL_ROW_LIMIT", 100, 1, 1000),
        approval_ttl_seconds=number("GOVSQL_APPROVAL_TTL_SECONDS", 3600, 1, 86400),
        timeout_seconds=number("GOVSQL_TIMEOUT_SECONDS", 5, 1, 60),
        memory_limit_mb=number("GOVSQL_MEMORY_LIMIT_MB", 256, 64, 4096),
    )
