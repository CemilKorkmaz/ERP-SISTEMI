"""İlk kurulum ve demo verisi.

Gerçek sahada `SEED_DEMO=false` yapın; yalnızca yönetici hesabı oluşturulur.
Demo modunda son 12 saatlik gerçekçi bir sıcaklık/tüketim geçmişi üretilir ki
grafikler ilk açılışta boş görünmesin.
"""

from __future__ import annotations

import logging
import math
import random
from datetime import timedelta

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .db import SessionLocal
from .models import (
    Alarm,
    Factory,
    Furnace,
    FurnaceSnapshot,
    Gateway,
    ProductionCycle,
    TelemetrySample,
    User,
    utcnow,
)
from .security import hash_password

log = logging.getLogger(__name__)

DEMO_USERS = [
    ("admin", "admin123", "Sistem Yöneticisi", "admin"),
    ("mudur", "mudur123", "Üretim Müdürü", "manager"),
    ("operator", "operator123", "Fırın Operatörü", "operator"),
]

DEMO_FACTORY = {"code": "istanbul-1", "name": "İstanbul Merkez Fabrika", "location": "İstanbul"}

DEMO_FURNACES = [
    {"code": "ergitme-01", "name": "Ergitme Fırını 1", "kind": "melting", "target": 750.0, "order": 1},
    {"code": "ergitme-02", "name": "Ergitme Fırını 2", "kind": "melting", "target": 720.0, "order": 2},
    {"code": "homojen-01", "name": "Homojenleştirme Fırını 1", "kind": "homogenizing", "target": 560.0, "order": 3},
]


async def seed_demo_data() -> None:
    async with SessionLocal() as session:
        await _seed_users(session)
        if not settings.seed_demo:
            await session.commit()
            return

        factories = await session.scalar(select(func.count(Factory.id)))
        if not factories:
            await _seed_factory_and_furnaces(session)
        await session.commit()

        samples = await session.scalar(select(func.count(TelemetrySample.id)))
        if not samples:
            await _seed_history(session)
            await session.commit()
            log.info("Demo geçmiş verisi oluşturuldu")


async def _seed_users(session: AsyncSession) -> None:
    existing = await session.scalar(select(func.count(User.id)))
    if existing:
        return
    for username, password, full_name, role in DEMO_USERS:
        session.add(
            User(
                username=username,
                full_name=full_name,
                role=role,
                password_hash=hash_password(password),
            )
        )
    log.info("Demo kullanıcıları oluşturuldu (admin/admin123)")


async def _seed_factory_and_furnaces(session: AsyncSession) -> None:
    factory = Factory(**DEMO_FACTORY)
    session.add(factory)
    await session.flush()
    for item in DEMO_FURNACES:
        session.add(
            Furnace(
                factory_id=factory.id,
                code=item["code"],
                name=item["name"],
                kind=item["kind"],
                target_temperature=item["target"],
                sort_order=item["order"],
                notes="Demo fırını",
            )
        )
    session.add(
        Gateway(
            gateway_id="gw-istanbul-1",
            factory_id=factory.id,
            name="Fabrika Bilgisayarı (Gateway)",
            version="1.0.0",
            online=False,
        )
    )
    await session.flush()
    log.info("Demo fabrika ve fırınları oluşturuldu")


def _temperature_curve(kind: str, target: float, minute: float, rng: random.Random) -> float:
    """Zaman içinde gerçekçi bir fırın sıcaklığı üretir (dakika cinsinden)."""
    if kind == "melting":
        cycle, ramp, hold = 180.0, 70.0, 120.0
    else:
        cycle, ramp, hold = 240.0, 90.0, 160.0
    position = minute % cycle
    base = target - (120 if kind == "melting" else 60)
    if position < ramp:
        value = base + (target - base) * (position / ramp)
    elif position < hold:
        value = target + 4 * math.sin(position / 9.0)
    else:
        value = target - 40 * ((position - hold) / max(cycle - hold, 1)) + 3 * math.cos(
            position / 7.0
        )
    return round(value + rng.uniform(-1.2, 1.2), 1)


async def _seed_history(session: AsyncSession) -> None:
    """Son 12 saat için 1 dakikalık örnek verisi üretir."""
    furnaces = (await session.scalars(select(Furnace).order_by(Furnace.id))).all()
    {f.id: f for f in (await session.scalars(select(Factory))).all()}
    now = utcnow().replace(second=0, microsecond=0)
    start = now - timedelta(hours=12)
    total_minutes = int((now - start).total_seconds() // 60)

    for furnace in furnaces:
        rng = random.Random(hash(furnace.code) % 10_000)
        target = furnace.target_temperature or 750.0
        gas_total = rng.uniform(1200, 2400)
        energy_total = gas_total * 9.7
        rows: list[dict] = []
        last_temp = target
        last_status = "heating"

        for index in range(total_minutes):
            ts = start + timedelta(minutes=index)
            minute = index + (hash(furnace.code) % 40)
            temp = _temperature_curve(furnace.kind, target, minute, rng)
            heating = temp < target - 3
            status = "heating" if heating else ("holding" if furnace.kind == "melting" else "soaking")
            flow = round((11.5 if heating else 7.2) + rng.uniform(-0.8, 0.8), 1)
            gas_total += flow / 60
            energy_total += flow * 9.7 / 60

            for tag, value, unit in (
                ("temperature", temp, "°C"),
                ("target_temperature", target, "°C"),
                ("gas_flow", flow, "m³/h"),
                ("gas_total_m3", round(gas_total, 2), "m³"),
                ("energy_kwh", round(energy_total, 2), "kWh"),
            ):
                rows.append(
                    {
                        "furnace_id": furnace.id,
                        "ts": ts,
                        "tag": tag,
                        "value": value,
                        "unit": unit,
                        "quality": "good",
                        "gateway_id": "gw-istanbul-1",
                        "seq": index,
                        "received_at": ts,
                    }
                )
            last_temp, last_status = temp, status

        for chunk in range(0, len(rows), 500):
            await session.execute(insert(TelemetrySample), rows[chunk : chunk + 500])

        session.add(
            FurnaceSnapshot(
                furnace_id=furnace.id,
                ts=start + timedelta(minutes=total_minutes - 1),
                received_at=now,
                gateway_id="gw-istanbul-1",
                temperature=last_temp,
                target_temperature=target,
                gas_flow=11.0,
                gas_total_m3=round(gas_total, 2),
                energy_kwh=round(energy_total, 2),
                burner=last_status == "heating",
                status=last_status,
                quality="good",
                sample_count=total_minutes,
            )
        )

        # Geçmiş üretim çevrimleri
        for cycle_index in range(3):
            cycle_start = now - timedelta(hours=3 * (cycle_index + 1))
            session.add(
                ProductionCycle(
                    furnace_id=furnace.id,
                    cycle_no=cycle_index + 1,
                    started_at=cycle_start,
                    ended_at=cycle_start + timedelta(hours=2, minutes=30),
                    charge_kg=round(rng.uniform(1800, 2600), 0),
                    product="Alüminyum alaşım" if furnace.kind == "melting" else "Homojenleştirme",
                    status="completed",
                )
            )

    # Kapanmış birkaç alarm örneği
    first = furnaces[0]
    session.add_all(
        [
            Alarm(
                furnace_id=first.id,
                code="OVER_TEMPERATURE",
                severity="critical",
                message="Fırın sıcaklığı hedefin 15 °C üzerine çıktı",
                started_at=now - timedelta(hours=5, minutes=20),
                ended_at=now - timedelta(hours=5, minutes=6),
                acknowledged_at=now - timedelta(hours=5, minutes=10),
                acknowledged_by="mudur",
            ),
            Alarm(
                furnace_id=first.id,
                code="DOOR_OPEN",
                severity="warning",
                message="Fırın kapağı 4 dakikadan uzun süre açık kaldı",
                started_at=now - timedelta(hours=2, minutes=15),
                ended_at=now - timedelta(hours=2, minutes=8),
            ),
        ]
    )
    log.info("%d fırın için demo geçmişi yazıldı", len(furnaces))
