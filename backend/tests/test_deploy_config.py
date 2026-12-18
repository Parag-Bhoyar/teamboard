from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app


def test_settings_normalizes_managed_postgres_urls_and_render_origin():
    s1 = Settings(database_url="postgres://user:pass@pg.internal:5432/teamboard")
    assert s1.database_url == "postgresql+psycopg://user:pass@pg.internal:5432/teamboard"

    s2 = Settings(database_url="postgresql://user:pass@pg.internal:5432/teamboard")
    assert s2.database_url == "postgresql+psycopg://user:pass@pg.internal:5432/teamboard"

    s3 = Settings(render_external_url="https://teamboard-demo.onrender.com/")
    assert s3.app_base_url == "https://teamboard-demo.onrender.com"

    s4 = Settings(railway_public_domain="teamboard-prod.up.railway.app")
    assert s4.app_base_url == "https://teamboard-prod.up.railway.app"


def test_create_app_serves_spa_when_static_dir_configured(tmp_path, monkeypatch):
    assets = tmp_path / "assets"
    assets.mkdir()
    (tmp_path / "index.html").write_text("<html><body>TeamBoard SPA</body></html>", encoding="utf-8")
    (assets / "main.js").write_text("console.log('ok');", encoding="utf-8")

    monkeypatch.setenv("STATIC_DIR", str(tmp_path))
    monkeypatch.setenv("ENABLE_BACKGROUND_WORKER", "false")
    get_settings.cache_clear()
    try:
        spa_app = create_app()
        client = TestClient(spa_app)

        assert client.get("/").text == "<html><body>TeamBoard SPA</body></html>"
        assert client.get("/c/123/projects/456/board").text == "<html><body>TeamBoard SPA</body></html>"
        assert client.get("/assets/main.js").text == "console.log('ok');"
        assert client.get("/api/health").json() == {"status": "ok"}
        assert client.get("/api/does-not-exist").status_code == 404
    finally:
        get_settings.cache_clear()
