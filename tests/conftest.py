# Tests de l'API sur une base à part (shiftplanner_test), jamais sur la vraie base.
# La base de test reprend l'adresse et le mot de passe de DATABASE_URL (.env).
import asyncio
import os
import re
import selectors
import sys
from pathlib import Path

import pytest


def _test_database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        env = Path(__file__).resolve().parents[1] / ".env"
        match = re.search(r"^DATABASE_URL=(.+)$", env.read_text(encoding="utf-8"), re.M)
        url = match.group(1).strip()
    return re.sub(r"/[^/?]+(\?|$)", r"/shiftplanner_test\1", url, count=1) if "/shiftplanner_test" not in url else url


TEST_URL = _test_database_url()
os.environ["DATABASE_URL"] = TEST_URL  # avant d'importer l'app : le moteur prend cette adresse
os.environ["FIREBASE_CREDENTIALS"] = ""  # jamais de vraie notification pendant les tests
os.environ["CLOCK_WATCH"] = "off"  # les tests lancent la vérification eux-mêmes

from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

import app.models  # noqa: E402,F401
from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models.user import User  # noqa: E402

PASSWORD = "TestPass123"


@pytest.fixture(scope="session")
def event_loop_policy():
    # psycopg en mode async refuse la boucle Proactor de Windows
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


@pytest.fixture(scope="session", autouse=True)
async def database():
    admin_url = re.sub(r"/shiftplanner_test", "/postgres", TEST_URL)
    admin = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    async with admin.connect() as conn:
        exists = (await conn.execute(text("SELECT 1 FROM pg_database WHERE datname = 'shiftplanner_test'"))).scalar()
        if not exists:
            await conn.execute(text("CREATE DATABASE shiftplanner_test"))
    await admin.dispose()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield
    await engine.dispose()


@pytest.fixture(autouse=True)
async def clean_tables(database):
    yield
    names = ", ".join(t.name for t in reversed(Base.metadata.sorted_tables))
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {names} CASCADE"))


@pytest.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def db():
    async with AsyncSessionLocal() as session:
        yield session


async def make_user(employee_id: str, role: str = "employee", site_id=None, full_name: str | None = None, status: str = "active") -> User:
    async with AsyncSessionLocal() as session:
        user = User(
            full_name=full_name or f"Staff {employee_id}", employee_id=employee_id,
            email=f"{employee_id.lower()}@example.org", role=role, status=status,
            password_hash=hash_password(PASSWORD), site_id=site_id,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


async def token_for(client: AsyncClient, employee_id: str) -> dict:
    res = await client.post("/api/v1/login", json={"identifier": employee_id, "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}
