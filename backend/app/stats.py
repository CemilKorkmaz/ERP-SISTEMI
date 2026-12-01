"""Özet istatistikler: günlük tüketim, saatlik seriler, downsample.

Sayaç tag'leri (gaz/enerji) kümülatiftir ve PLC/gateway yeniden başladığında
sıfırlanabilir. Bu yüzden tüketim "son - ilk" yerine **pozitif artışların
toplamı** olarak hesaplanır; sayaç sıfırlanması veriyi bozmaz.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import TelemetrySample, utcnow

LOCAL_TZ = ZoneInfo("Europe/Istanbul")
COUNTER_TAGS = ("gas_total_m3", "energy_kwh")


def local_day_start(now: datetime | None = None) -> datetime:
    """Yerel günün 00:00'ını naive UTC olarak döndürür."""
    moment = (now or utcnow()).replace(tzinfo=UTC).astimezone(LOCAL_TZ)
    midnight = datetime.combine(moment.date(), time.min, tzinfo=LOCAL_TZ)
    return midnight.astimezone(UTC).replace(tzinfo=None)


def counter_increase(points: Sequence[tuple[datetime, float]]) -> float:
    """Sıralı sayaç okumalarından pozitif artış toplamı (sayaç sıfırlanmasına dayanıklı)."""
    total = 0.0
    previous: float | None = None
    for _, value in points:
        if previous is not None and value >= previous:
            total += value - previous
        previous = value
    return round(total, 3)


async def today_stats(session: AsyncSession, furnace_ids: Iterable[int]) -> dict[int, dict]:
    """Bugünün gaz/enerji tüketimi ve sıcaklık özeti."""
    ids = list(furnace_ids)
    if not ids:
        return {}
    start = local_day_start()
    rows = (
        await session.execute(
            select(
                TelemetrySample.furnace_id,
                TelemetrySample.tag,
                TelemetrySample.ts,
                TelemetrySample.value,
            )
            .where(
                TelemetrySample.furnace_id.in_(ids),
                TelemetrySample.ts >= start,
                TelemetrySample.tag.in_((*COUNTER_TAGS, "temperature")),
            )
            .order_by(TelemetrySample.ts)
        )
    ).all()

    counters: dict[tuple[int, str], list[tuple[datetime, float]]] = defaultdict(list)
    temps: dict[int, list[float]] = defaultdict(list)
    for furnace_id, tag, ts, value in rows:
        if tag in COUNTER_TAGS:
            counters[(furnace_id, tag)].append((ts, value))
        else:
            temps[furnace_id].append(value)

    result: dict[int, dict] = {}
    for furnace_id in ids:
        temperature = temps.get(furnace_id, [])
        result[furnace_id] = {
            "gas_m3": counter_increase(counters.get((furnace_id, "gas_total_m3"), [])),
            "energy_kwh": counter_increase(counters.get((furnace_id, "energy_kwh"), [])),
            "avg_temperature": (
                round(sum(temperature) / len(temperature), 1) if temperature else None
            ),
            "min_temperature": round(min(temperature), 1) if temperature else None,
            "max_temperature": round(max(temperature), 1) if temperature else None,
            "samples": len(temperature),
        }
    return result


def choose_bucket(span_seconds: float, target_points: int = 240) -> int:
    """Grafik için uygun örnekleme aralığını (saniye) seçer."""
    if span_seconds <= 0:
        return 5
    raw = span_seconds / max(target_points, 1)
    for candidate in (5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 21600, 86400):
        if raw <= candidate:
            return candidate
    return 86400


def downsample(
    points: Sequence[tuple[datetime, float]], bucket_seconds: int
) -> list[dict]:
    """Ortalama tabanlı kova indirgeme (veritabanından bağımsız, taşınabilir)."""
    if not points:
        return []
    buckets: dict[int, list[float]] = {}
    for ts, value in points:
        epoch = int(ts.replace(tzinfo=UTC).timestamp())
        key = epoch - (epoch % bucket_seconds)
        buckets.setdefault(key, []).append(value)

    series: list[dict] = []
    for key in sorted(buckets):
        values = buckets[key]
        series.append(
            {
                "ts": datetime.fromtimestamp(key, tz=UTC)
                .isoformat(timespec="seconds")
                .replace("+00:00", "Z"),
                "avg": round(sum(values) / len(values), 2),
                "min": round(min(values), 2),
                "max": round(max(values), 2),
                "count": len(values),
            }
        )
    return series
