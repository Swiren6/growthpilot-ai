"""Test fixtures. Tests run against a real PostgreSQL database
(TEST_DATABASE_URL), migrated with Alembic, and truncated between tests."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://growthpilot:growthpilot@127.0.0.1:5432/growthpilot_test"
)
os.environ["DATABASE_URL"] = TEST_DB
os.environ["LLM_PROVIDER"] = "mock"
os.environ["ENVIRONMENT"] = "test"
os.environ["RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ.pop("ANTHROPIC_API_KEY", None)
os.environ.pop("OPENAI_API_KEY", None)

from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from alembic import command  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import SessionLocal, engine  # noqa: E402

BACKEND = Path(__file__).resolve().parents[1]
DATA = BACKEND / "data"


@pytest.fixture(scope="session", autouse=True)
def migrated_db():
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables():
    tables = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    limiter.reset()
    yield


@pytest.fixture
def db():
    s = SessionLocal()
    yield s
    s.close()


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def seeded(db):
    from app.seed import seed

    seed(force=True)
    return db


@pytest.fixture
def csv_bytes() -> bytes:
    return (DATA / "synthetic_campaigns.csv").read_bytes()


def set_level(client: TestClient, level: int) -> None:
    r = client.put("/api/settings/autonomy", json={"level": level})
    assert r.status_code == 200, r.text
