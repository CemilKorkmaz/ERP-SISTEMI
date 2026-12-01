"""Alarm listesi ve onaylama."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db import get_session
from ..models import Alarm, AuditLog, Furnace, User, utcnow
from ..schemas import AlarmAckIn
from ..security import get_current_user, require_roles
from ..serializers import alarm_payload

router = APIRouter(prefix="/api/alarms", tags=["alarms"])


@router.get("")
async def list_alarms(
    open_only: bool = Query(default=True, alias="open"),
    limit: int = Query(default=100, ge=1, le=500),
    furnace: str | None = Query(default=None),
    _: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    query = select(Alarm).options(selectinload(Alarm.furnace)).order_by(Alarm.started_at.desc())
    if open_only:
        query = query.where(Alarm.ended_at.is_(None))
    if furnace:
        query = query.join(Furnace).where(Furnace.code == furnace)
    alarms = (await session.scalars(query.limit(limit))).all()
    return [alarm_payload(a, a.furnace) for a in alarms]


@router.post("/{alarm_id}/ack")
async def acknowledge(
    alarm_id: int,
    payload: AlarmAckIn | None = None,
    user: User = Depends(require_roles("admin", "manager", "operator")),
    session: AsyncSession = Depends(get_session),
) -> dict:
    alarm = await session.get(Alarm, alarm_id)
    if alarm is None:
        raise HTTPException(status_code=404, detail="Alarm bulunamadı")
    if alarm.acknowledged_at is None:
        alarm.acknowledged_at = utcnow()
        alarm.acknowledged_by = user.username
        session.add(
            AuditLog(
                username=user.username,
                action="ack_alarm",
                entity=f"alarm:{alarm.id}",
                detail=(payload.note if payload else None) or alarm.code,
            )
        )
        await session.commit()
    furnace = await session.get(Furnace, alarm.furnace_id)
    return alarm_payload(alarm, furnace)


@router.get("/summary")
async def alarm_summary(_: User = Depends(get_current_user)) -> dict:
    return {"note": "Fırın bazlı açık alarm sayıları /api/overview içinde döner."}
