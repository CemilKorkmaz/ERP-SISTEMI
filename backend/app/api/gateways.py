"""Saha gateway'lerinin durumu."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db import get_session
from ..models import Gateway, User
from ..security import get_current_user
from ..serializers import gateway_payload

router = APIRouter(prefix="/api/gateways", tags=["gateways"])


@router.get("")
async def list_gateways(
    _: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    gateways = (
        await session.scalars(
            select(Gateway).options(selectinload(Gateway.factory)).order_by(Gateway.gateway_id)
        )
    ).all()
    return [gateway_payload(g) for g in gateways]
