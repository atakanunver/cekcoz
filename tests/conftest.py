import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from server import database as db
from server.config import get_settings


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("CEKCOZ_ENV_FILE", str(tmp_path / "yok.env"))  # gerçek .env okunmasın
    for k, v in {
        "CEKCOZ_FAKE": "1", "API_TOKEN": "", "MAX_UPLOAD_MB": "15", "JOB_TIMEOUT": "120",
        "MAX_WORKERS": "1", "DB_PATH": str(tmp_path / "data" / "t.db"),
        "OUTPUT_DIR": str(tmp_path / "out"), "TEMP_DIR": str(tmp_path / "tmp"), "LOG_DIR": str(tmp_path / "log"),
    }.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    db.init_db()
    yield monkeypatch
    get_settings.cache_clear()


@pytest.fixture
def client(env):
    from server.main import app
    with TestClient(app) as c:
        yield c


def png_bytes(size=(64, 48)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, "white").save(buf, "PNG")
    return buf.getvalue()


def post_img(client, data=None, **form):
    return client.post("/api/coz", files={"image": ("x.png", data or png_bytes(), "image/png")}, data=form)
