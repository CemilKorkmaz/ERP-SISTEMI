"""Fırın listesi, canlı özet, detay, grafik ve ayarlar."""

from __future__ import annotations

import re
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..config import settings
from ..db import get_session
from ..models import (
    Alarm,
    AuditLog,
    Factory,
    Furnace,
    FurnaceEvent,
    FurnaceSnapshot,
    Gateway,
    ProductionCycle,
    TelemetrySample,
    User,
    utcnow,
)
from ..schemas import FurnaceUpdateIn
from ..security import get_current_user, require_roles
from ..serializers import alarm_payload, furnace_payload, gateway_payload, iso, snapshot_payload
from ..stats import choose_bucket, downsample, local_day_start, today_stats
from .deps import get_furnace

router = APIRouter(prefix="/api", tags=["furnaces"])

TAG_RE = re.compile(r"^[a-z0-9_.]{1,48}$")
RUNNING_STATES = {"heating", "holding", "running", "melting", "soaking"}


async def _furnace_bundle(
    session: AsyncSession, furnace: Furnace, snapshot: FurnaceSnapshot | None
) -> dict:
    alarms = (
        await session.scalars(
            select(Alarm)
            .where(Alarm.furnace_id == furnace.id, Alarm.ended_at.is_(None))
            .order_by(Alarm.started_at.desc())
            .limit(10)
        )
    ).all()
    today = (await today_stats(session, [furnace.id])).get(furnace.id, {})
    return furnace_payload(
        furnace,
        snapshot,
        factory=furnace.factory,
        open_alarm_count=len(alarms),
        today=today,
    ) | {"active_alarms": [alarm_payload(a, furnace) for a in alarms]}


@router.get("/overview")
async def overview(
    _: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Ana ekran: KPI'lar + tüm fırınların anlık durumu."""
    furnaces = (
        await session.scalars(
            select(Furnace)
            .options(selectinload(Furnace.factory))
            .order_by(Furnace.sort_order, Furnace.id)
        )
    ).all()
    snapshots = {
        snap.furnace_id: snap for snap in (await session.scalars(select(FurnaceSnapshot))).all()
    }
    alarm_counts = dict(
        (
            await session.execute(
                select(Alarm.furnace_id, func.count(Alarm.id))
                .where(Alarm.ended_at.is_(None))
                .group_by(Alarm.furnace_id)
            )
        ).all()
    )
    today = await today_stats(session, [f.id for f in furnaces])
    gateways = (await session.scalars(select(Gateway).options(selectinload(Gateway.factory)))).all()

    items = [
        furnace_payload(
            furnace,
            snapshots.get(furnace.id),
            factory=furnace.factory,
            open_alarm_count=int(alarm_counts.get(furnace.id, 0)),
            today=today.get(furnace.id, {}),
        )
        for furnace in furnaces
    ]

    live_temps = [
        item["live"]["temperature"]
        for item in items
        if item["live"]["temperature"] is not None and not item["live"]["stale"]
    ]
    running = sum(
        1
        for item in items
        if not item["live"]["stale"] and item["live"]["status"] in RUNNING_STATES
    )
    kpis = {
        "furnace_total": len(items),
        "running": running,
        "stale": sum(1 for item in items if item["live"]["stale"]),
        "open_alarms": sum(int(item["open_alarm_count"]) for item in items),
        "avg_temperature": round(sum(live_temps) / len(live_temps), 1) if live_temps else None,
        "today_gas_m3": round(sum(i["today"].get("gas_m3") or 0 for i in items), 1),
        "today_energy_kwh": round(sum(i["today"].get("energy_kwh") or 0 for i in items), 1),
        "gateways_online": sum(1 for g in gateways if g.online),
        "gateways_total": len(gateways),
    }

    return {
        "generated_at": iso(utcnow()),
        "stale_after_seconds": settings.stale_after_seconds,
        "kpis": kpis,
        "factories": [
            {"id": f.id, "code": f.code, "name": f.name, "location": f.location}
            for f in (await session.scalars(select(Factory).order_by(Factory.id))).all()
        ],
        "furnaces": items,
        "gateways": [gateway_payload(g) for g in gateways],
    }


@router.get("/furnaces")
async def list_furnaces(
    _: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    furnaces = (
        await session.scalars(
            select(Furnace)
            .options(selectinload(Furnace.factory))
            .order_by(Furnace.sort_order, Furnace.id)
        )
    ).all()
    snapshots = {
        snap.furnace_id: snap for snap in (await session.scalars(select(FurnaceSnapshot))).all()
    }
    today = await today_stats(session, [f.id for f in furnaces])
    return [
        furnace_payload(
            f,
            snapshots.get(f.id),
            factory=f.factory,
            today=today.get(f.id, {}),
        )
        for f in furnaces
    ]


@router.get("/furnaces/{code}")
async def furnace_detail(
    code: str,
    _: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    furnace: Furnace = Depends(get_furnace),
) -> dict:
    snapshot = await session.get(FurnaceSnapshot, furnace.id)
    bundle = await _furnace_bundle(session, furnace, snapshot)

    alarms = (
        await session.scalars(
            select(Alarm)
            .where(Alarm.furnace_id == furnace.id)
            .order_by(Alarm.started_at.desc())
            .limit(20)
        )
    ).all()
    events = (
        await session.scalars(
            select(FurnaceEvent)
            .where(FurnaceEvent.furnace_id == furnace.id)
            .order_by(FurnaceEvent.ts.desc())
            .limit(30)
        )
    ).all()
    cycles = (
        await session.scalars(
            select(ProductionCycle)
            .where(ProductionCycle.furnace_id == furnace.id)
            .order_by(ProductionCycle.started_at.desc())
            .limit(15)
        )
    ).all()
    gateway = None
    if snapshot and snapshot.gateway_id:
        gateway_row = await session.scalar(
            select(Gateway)
            .options(selectinload(Gateway.factory))
            .where(Gateway.gateway_id == snapshot.gateway_id)
        )
        if gateway_row is not None:
            gateway = gateway_payload(gateway_row)
        else:
            # Henüz gateway durum mesajı gelmediyse en azından kimliği göster
            gateway = {
                "gateway_id": snapshot.gateway_id,
                "name": snapshot.gateway_id,
                "online": False,
                "plc_ok": False,
                "version": "",
                "buffered_samples": 0,
                "last_seen": None,
                "age_seconds": None,
                "ip_address": None,
                "factory": None,
            }

    return bundle | {
        "alarms": [alarm_payload(a, furnace) for a in alarms],
        "events": [
            {
                "id": e.id,
                "ts": iso(e.ts),
                "kind": e.kind,
                "value": e.value,
                "detail": e.detail,
                "actor": e.actor,
            }
            for e in events
        ],
        "cycles": [
            {
                "id": c.id,
                "cycle_no": c.cycle_no,
                "started_at": iso(c.started_at),
                "ended_at": iso(c.ended_at),
                "charge_kg": c.charge_kg,
                "product": c.product,
                "status": c.status,
                "duration_minutes": round(
                    ((c.ended_at or utcnow()) - c.started_at).total_seconds() / 60, 1
                ),
            }
            for c in cycles
        ],
        "gateway": gateway,
        "snapshot": snapshot_payload(snapshot),
    }


@router.get("/furnaces/{code}/series")
async def furnace_series(
    code: str,
    metric: str = Query(default="temperature"),
    minutes: int | None = Query(default=60, ge=1, le=129_600),
    hours: int | None = Query(default=None, ge=1, le=2160),
    points: int = Query(default=240, ge=20, le=2000),
    _: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    furnace: Furnace = Depends(get_furnace),
) -> dict:
    if not TAG_RE.match(metric):
        raise HTTPException(status_code=400, detail="Geçersiz metrik adı")

    span = timedelta(hours=hours) if hours else timedelta(minutes=minutes or 60)
    to_ts = utcnow()
    from_ts = to_ts - span
    rows = (
        await session.execute(
            select(TelemetrySample.ts, TelemetrySample.value)
            .where(
                TelemetrySample.furnace_id == furnace.id,
                TelemetrySample.tag == metric,
                TelemetrySample.ts >= from_ts,
            )
            .order_by(TelemetrySample.ts)
        )
    ).all()

    bucket = choose_bucket(span.total_seconds(), points)
    series = downsample([(ts, value) for ts, value in rows], bucket)
    unit = await session.scalar(
        select(TelemetrySample.unit)
        .where(TelemetrySample.furnace_id == furnace.id, TelemetrySample.tag == metric)
        .limit(1)
    )
    return {
        "furnace": {"id": furnace.id, "code": furnace.code, "name": furnace.name},
        "metric": metric,
        "unit": unit,
        "from": iso(from_ts),
        "to": iso(to_ts),
        "bucket_seconds": bucket,
        "raw_points": len(rows),
        "series": series,
    }


@router.patch("/furnaces/{code}")
async def update_furnace(
    code: str,
    payload: FurnaceUpdateIn,
    user: User = Depends(require_roles("admin", "manager")),
    session: AsyncSession = Depends(get_session),
    furnace: Furnace = Depends(get_furnace),
) -> dict:
    """ERP tarafı plan ayarları. PLC'ye yazım yapılmaz (salt-okunur ilke)."""
    changes: dict[str, object] = {}
    if payload.name is not None:
        furnace.name = payload.name
        changes["name"] = payload.name
    if payload.kind is not None:
        furnace.kind = payload.kind
        changes["kind"] = payload.kind
    if payload.notes is not None:
        furnace.notes = payload.notes
    if payload.is_active is not None:
        furnace.is_active = payload.is_active
        changes["is_active"] = payload.is_active
    if payload.target_temperature is not None:
        furnace.target_temperature = payload.target_temperature
        changes["target_temperature"] = payload.target_temperature
        session.add(
            FurnaceEvent(
                furnace_id=furnace.id,
                kind="plan_target_change",
                detail=f"Plan hedefi {payload.target_temperature} °C olarak güncellendi",
                value=str(payload.target_temperature),
                actor=user.username,
            )
        )
    session.add(
        AuditLog(
            username=user.username,
            action="update_furnace",
            entity=f"furnace:{furnace.code}",
            detail=str(changes),
        )
    )
    await session.commit()
    snapshot = await session.get(FurnaceSnapshot, furnace.id)
    return await _furnace_bundle(session, furnace, snapshot)


@router.get("/furnaces/{code}/events")
async def furnace_events(
    code: str,
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
    furnace: Furnace = Depends(get_furnace),
) -> list[dict]:
    events = (
        await session.scalars(
            select(FurnaceEvent)
            .where(FurnaceEvent.furnace_id == furnace.id)
            .order_by(FurnaceEvent.ts.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "id": e.id,
            "ts": iso(e.ts),
            "kind": e.kind,
            "value": e.value,
            "detail": e.detail,
            "actor": e.actor,
        }
        for e in events
    ]


@router.get("/furnaces/{code}/cycles")
async def furnace_cycles(
    code: str,
    _: User = Depends(require_roles("admin", "manager", "operator")),
    session: AsyncSession = Depends(get_session),
    furnace: Furnace = Depends(get_furnace),
) -> list[dict]:
    cycles = (
        await session.scalars(
            select(ProductionCycle)
            .where(ProductionCycle.furnace_id == furnace.id)
            .order_by(ProductionCycle.started_at.desc())
            .limit(50)
        )
    ).all()
    return [
        {
            "id": c.id,
            "cycle_no": c.cycle_no,
            "started_at": iso(c.started_at),
            "ended_at": iso(c.ended_at),
            "charge_kg": c.charge_kg,
            "product": c.product,
            "status": c.status,
            "duration_minutes": round(
                ((c.ended_at or utcnow()) - c.started_at).total_seconds() / 60, 1
            ),
        }
        for c in cycles
    ]


@router.get("/meta")
async def meta(_: User = Depends(get_current_user)) -> dict:
    """Arayüzün kullanacağı sabitler."""
    return {
        "stale_after_seconds": settings.stale_after_seconds,
        "day_start": iso(local_day_start()),
        "kind_labels": {
            "melting": "Ergitme",
            "homogenizing": "Homojenleştirme",
            "tempering": "Temperleme",
            "other": "Diğer",
        },
        "status_labels": {
            "heating": "Isınıyor",
            "holding": "Sıcaklıkta bekliyor",
            "melting": "Ergitmede",
            "soaking": "Homojenleşiyor",
            "idle": "Beklemede",
            "stopped": "Durdu",
            "fault": "Arıza",
            "maintenance": "Bakımda",
            "unknown": "Bilinmiyor",
        },
        "roles": {"admin": "Yönetici", "manager": "Müdür", "operator": "Operatör"},
    }
