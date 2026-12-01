"""Günlük tüketim ve sıcaklık raporları.

Prototipte hesaplama Python tarafında yapılır (PostgreSQL/SQLite taşınabilirliği).
Üretimde TimescaleDB continuous aggregate veya saatlik rollup tablosu önerilir
(bkz. docs/ARCHITECTURE.md). Sayaç sıfırlanmalarına karşı tüketim, ardışık
okumalar arasındaki **pozitif farkların** toplamıdır.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_session
from ..models import Furnace, TelemetrySample, User, utcnow
from ..security import get_current_user
from ..stats import COUNTER_TAGS, LOCAL_TZ, local_day_start

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/daily")
async def daily_report(
    days: int = Query(default=7, ge=1, le=60),
    _: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict:
    start = local_day_start() - timedelta(days=days - 1)
    furnaces = (await session.scalars(select(Furnace).order_by(Furnace.id))).all()

    rows = (
        await session.execute(
            select(
                TelemetrySample.furnace_id,
                TelemetrySample.tag,
                TelemetrySample.ts,
                TelemetrySample.value,
            )
            .where(
                TelemetrySample.ts >= start,
                TelemetrySample.tag.in_((*COUNTER_TAGS, "temperature", "gas_flow")),
            )
            .order_by(TelemetrySample.ts)
        )
    ).all()

    # (gün, furnace, tag) -> sıralı değerler
    counters: dict[tuple[str, int, str], list[float]] = defaultdict(list)
    temperatures: dict[tuple[str, int], list[float]] = defaultdict(list)
    flows: dict[tuple[str, int], list[float]] = defaultdict(list)

    for furnace_id, tag, ts, value in rows:
        local_date = ts.replace(tzinfo=UTC).astimezone(LOCAL_TZ).date().isoformat()
        if tag in COUNTER_TAGS:
            counters[(local_date, furnace_id, tag)].append(value)
        elif tag == "temperature":
            temperatures[(local_date, furnace_id)].append(value)
        else:
            flows[(local_date, furnace_id)].append(value)

    def _increase(values: list[float]) -> float | None:
        if not values:
            return None
        total = 0.0
        for previous, current in zip(values, values[1:], strict=False):
            if current >= previous:
                total += current - previous
        return round(total, 2)

    today_local = utcnow().replace(tzinfo=UTC).astimezone(LOCAL_TZ).date()
    day_list = [today_local - timedelta(days=i) for i in range(days - 1, -1, -1)]

    out_days = []
    for day in day_list:
        iso_day = day.isoformat()
        furnace_rows = []
        for furnace in furnaces:
            temps = temperatures.get((iso_day, furnace.id), [])
            flow = flows.get((iso_day, furnace.id), [])
            furnace_rows.append(
                {
                    "code": furnace.code,
                    "name": furnace.name,
                    "gas_m3": _increase(counters.get((iso_day, furnace.id, "gas_total_m3"), [])),
                    "energy_kwh": _increase(counters.get((iso_day, furnace.id, "energy_kwh"), [])),
                    "avg_temperature": round(sum(temps) / len(temps), 1) if temps else None,
                    "max_temperature": round(max(temps), 1) if temps else None,
                    "avg_gas_flow": round(sum(flow) / len(flow), 2) if flow else None,
                }
            )
        out_days.append({"date": iso_day, "furnaces": furnace_rows})

    totals = {
        "gas_m3": round(
            sum(row["gas_m3"] or 0 for day in out_days for row in day["furnaces"]), 2
        ),
        "energy_kwh": round(
            sum(row["energy_kwh"] or 0 for day in out_days for row in day["furnaces"]), 2
        ),
        "avg_temperature": round(
            sum(
                row["avg_temperature"]
                for day in out_days
                for row in day["furnaces"]
                if row["avg_temperature"] is not None
            )
            / max(
                1,
                sum(
                    1
                    for day in out_days
                    for row in day["furnaces"]
                    if row["avg_temperature"] is not None
                ),
            ),
            1,
        ),
    }
    return {
        "from": day_list[0].isoformat(),
        "to": day_list[-1].isoformat(),
        "furnace_count": len(furnaces),
        "totals": totals,
        "days": out_days,
    }
