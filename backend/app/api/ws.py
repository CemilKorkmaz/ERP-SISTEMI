"""Canlı veri WebSocket ucu: `/ws/live?token=<jwt>`."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..db import SessionLocal
from ..models import Alarm, Furnace, FurnaceSnapshot, User
from ..realtime import hub
from ..security import decode_token
from ..serializers import alarm_payload, furnace_payload

log = logging.getLogger(__name__)
router = APIRouter()


async def _initial_payload() -> dict:
    async with SessionLocal() as session:
        furnaces = (
            await session.scalars(
                select(Furnace)
                .options(selectinload(Furnace.factory))
                .order_by(Furnace.sort_order)
            )
        ).all()
        snapshots = {
            s.furnace_id: s
            for s in (await session.scalars(select(FurnaceSnapshot))).all()
        }
        open_alarms = (
            await session.scalars(
                select(Alarm).where(Alarm.ended_at.is_(None)).order_by(Alarm.started_at.desc())
            )
        ).all()
        return {
            "type": "snapshot",
            "furnaces": [
                furnace_payload(f, snapshots.get(f.id), factory=f.factory) for f in furnaces
            ],
            "alarms": [alarm_payload(a) for a in open_alarms],
        }


@router.websocket("/ws/live")
async def live_feed(ws: WebSocket, token: str | None = Query(default=None)) -> None:
    if not token:
        await ws.close(code=4401)
        return
    try:
        claims = decode_token(token)
    except Exception:
        await ws.close(code=4401)
        return

    async with SessionLocal() as session:
        user = await session.scalar(select(User).where(User.username == claims.get("sub")))
        if user is None or not user.is_active:
            await ws.close(code=4401)
            return

    await hub.connect(ws)
    try:
        await ws.send_text(json.dumps(await _initial_payload(), ensure_ascii=False))
        while True:
            raw = await ws.receive_text()
            if raw.strip() in {"ping", '{"type":"ping"}'}:
                await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    except asyncio.CancelledError:  # sunucu kapanıyor
        raise
    except Exception:  # bozuk bağlantı
        log.debug("WebSocket hatası", exc_info=True)
    finally:
        await hub.disconnect(ws)
