"""Veritabanı motoru, oturum yönetimi ve şema kurulumu."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import settings
from .models import Base

log = logging.getLogger(__name__)


def _prepare_sqlite_path() -> None:
    if not settings.is_sqlite:
        return
    raw = settings.database_url.split("///", 1)[-1]
    if raw and raw != ":memory:":
        Path(raw).expanduser().parent.mkdir(parents=True, exist_ok=True)


_prepare_sqlite_path()

engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_pre_ping=True,
    # SQLite için check_same_thread benzeri bir kısıt yok; async sürücü hallediyor.
)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def init_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    log.info("Veritabanı şeması hazır (%s)", settings.database_url.split("@")[-1])


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI bağımlılığı: istek başına oturum."""
    async with SessionLocal() as session:
        yield session
