import os
import tempfile
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.db import Base, get_db
from app.main import create_app
import app.models  # noqa: F401


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="test",
        app_base_url="http://localhost:5173",
        database_url=os.environ.get("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:"),
        cookie_secure=False,
        login_rate_limit_max_attempts=5,
        login_rate_limit_window_seconds=300,
        upload_dir=str(tmp_path / "uploads"),
        enable_background_worker=False,
    )


@pytest.fixture()
def db_session_factory(test_settings: Settings) -> Generator[sessionmaker[Session], None, None]:
    if test_settings.database_url.startswith("sqlite"):
        engine = create_engine(
            test_settings.database_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
        engine = create_engine(test_settings.database_url, pool_pre_ping=True)

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, class_=Session)
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture()
def make_client(
    test_settings: Settings, db_session_factory: sessionmaker[Session]
) -> Generator[callable, None, None]:
    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        db = db_session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.state.settings_override = test_settings

    clients: list[TestClient] = []

    def _factory() -> TestClient:
        client = TestClient(app)
        clients.append(client)
        return client

    yield _factory

    for client in clients:
        client.close()
