import pytest

from app.core.config import Settings, _yaml_overrides, set_settings
from app.db import migrate
from app.db.session import init_engine


@pytest.fixture
def data_dir(tmp_path):
    d = tmp_path / "data dir with spaces"
    d.mkdir()
    return d


@pytest.fixture
def settings(data_dir):
    s = Settings(**{**_yaml_overrides(), "data_dir": data_dir})  # local FFmpeg paths, temp data dir
    set_settings(s)
    return s


@pytest.fixture
def db(settings):
    migrate.upgrade(settings.db_path)
    return init_engine(settings.db_path)
