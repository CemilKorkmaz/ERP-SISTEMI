"""Test altyapısı: geçici SQLite veritabanı + ASGI test istemcisi.

Uygulamanın `lifespan`'ı çalıştırılmaz; böylece testlerde MQTT bağlantısı ve
demo seed devreye girmez. Bağımlılık enjeksiyonu ile `get_session` geçici
veritabanına yönlendirilir.
"""

from __future__ import annotations

import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
os.environ.setdefault("SEED_DEMO", "false")

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.db import get_session  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, Factory, Furnace, User  # noqa: E402
from app.security import hash_password  # noqa: E402


@pytest_asyncio.fixture
async def session_factory(tmp_path):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'test.db'}", future=True
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _override_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_session] = _override_session

    async with factory() as session:
        site = Factory(code="istanbul-1", name="Test Fabrika")
        session.add(site)
        await session.flush()
        session.add(
            Furnace(
                factory_id=site.id,
                code="ergitme-01",
                name="Ergitme Fırını 1",
                kind="melting",
                target_temperature=750.0,
            )
        )
        session.add(
            User(
                username="admin",
                full_name="Test Yönetici",
                role="admin",
                password_hash=hash_password("admin123"),
            )
        )
        session.add(
            User(
                username="operator",
                full_name="Test Operatör",
                role="operator",
                password_hash=hash_password("operator123"),
            )
        )
        await session.commit()

    yield factory

    app.dependency_overrides.clear()
    await engine.dispose()


@pytest_asyncio.fixture
async def client(session_factory):
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as http_client:
        yield http_client


async def login(client: AsyncClient, username: str = "admin", password: str = "admin123") -> str:
    response = await client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}
