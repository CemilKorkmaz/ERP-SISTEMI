"""Ortak bağımlılıklar."""

from __future__ import annotations

from fastapi import Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db import get_session
from ..models import Furnace


async def get_furnace(
    code: str,
    session: AsyncSession = Depends(get_session),
) -> Furnace:
    """`/api/furnaces/{code}` — kod veya sayısal id kabul eder."""
    query = select(Furnace).options(selectinload(Furnace.factory))
    furnace = None
    if code.isdigit():
        furnace = await session.scalar(query.where(Furnace.id == int(code)))
    if furnace is None:
        furnace = await session.scalar(query.where(Furnace.code == code))
    if furnace is None:
        raise HTTPException(status_code=404, detail=f"Fırın bulunamadı: {code}")
    return furnace
