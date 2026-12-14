from fastapi.testclient import TestClient
from app.main import app
from app.database import init_db


def test_health_endpoint(tmp_path, monkeypatch):
    db_file = tmp_path / "test_t3.db"
    monkeypatch.setenv("TASK3_DB_PATH", str(db_file))
    from app.config import get_settings
    get_settings.cache_clear()
    init_db(str(db_file))

    with TestClient(app) as client:
        resp = client.get("/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["service"] == "task3-meeting-to-scope"
        assert data["ai_mode"] in ("mock", "live")
