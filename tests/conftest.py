import shutil
from pathlib import Path

import pytest

from governed_sql.config import ROOT, Settings
from governed_sql.pipeline import build


@pytest.fixture(scope="session")
def built(tmp_path_factory: pytest.TempPathFactory) -> Settings:
    settings = Settings(state_dir=tmp_path_factory.mktemp("state"))
    build(settings)
    return settings


@pytest.fixture
def settings(built: Settings, tmp_path: Path) -> Settings:
    """A private copy of the loaded state, so each test has its own records."""
    for path in (built.serving_db, built.bundle):
        shutil.copy(path, tmp_path / path.name)
    return Settings(state_dir=tmp_path)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A copy of the dbt project that a test may break."""
    return Path(shutil.copytree(ROOT / "dbt", tmp_path / "dbt", ignore=shutil.ignore_patterns("target", "logs")))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """A test that rebuilds a changed copy of the dbt project is slow; `./verify.sh fast` skips these."""
    for item in items:
        if "project" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.slow)
