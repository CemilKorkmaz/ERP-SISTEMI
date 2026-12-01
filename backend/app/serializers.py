"""API yanıtlarını (JSON) tek yerden üretir.

Tüm zamanlar ISO-8601 UTC (`...Z`) olarak dışarı verilir. "Bayat veri"
kavramı burada hesaplanır: son ölçüm `stale_after_seconds`'tan eskiyse
arayüzde "gecikmeli" uyarısı gösterilir.
"""

from __future__ import annotations

from datetime import UTC, datetime

from .config import settings
from .models import Alarm, Factory, Furnace, FurnaceSnapshot, Gateway


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def age_seconds(dt: datetime | None) -> float | None:
    if dt is None:
        return None
    return round((datetime.now(UTC).replace(tzinfo=None) - dt).total_seconds(), 1)


def factory_brief(factory: Factory | None) -> dict | None:
    if factory is None:
        return None
    return {"id": factory.id, "code": factory.code, "name": factory.name}


def snapshot_payload(snapshot: FurnaceSnapshot | None) -> dict:
    if snapshot is None:
        return {
            "ts": None,
            "received_at": None,
            "age_seconds": None,
            "stale": True,
            "temperature": None,
            "target_temperature": None,
            "gas_flow": None,
            "gas_total_m3": None,
            "energy_kwh": None,
            "burner": None,
            "status": "unknown",
            "alarm_code": None,
            "quality": "unknown",
            "gateway_id": None,
        }
    age = age_seconds(snapshot.ts)
    return {
        "ts": iso(snapshot.ts),
        "received_at": iso(snapshot.received_at),
        "age_seconds": age,
        "stale": age is None or age > settings.stale_after_seconds,
        "temperature": snapshot.temperature,
        "target_temperature": snapshot.target_temperature,
        "gas_flow": snapshot.gas_flow,
        "gas_total_m3": snapshot.gas_total_m3,
        "energy_kwh": snapshot.energy_kwh,
        "burner": snapshot.burner,
        "status": snapshot.status,
        "alarm_code": snapshot.alarm_code,
        "quality": snapshot.quality,
        "gateway_id": snapshot.gateway_id,
    }


def furnace_payload(
    furnace: Furnace,
    snapshot: FurnaceSnapshot | None,
    *,
    factory: Factory | None = None,
    open_alarm_count: int = 0,
    today: dict | None = None,
) -> dict:
    return {
        "id": furnace.id,
        "code": furnace.code,
        "name": furnace.name,
        "kind": furnace.kind,
        "unit": furnace.unit,
        "is_active": furnace.is_active,
        "plan_target_temperature": furnace.target_temperature,
        "notes": furnace.notes,
        "factory": factory_brief(factory or furnace.factory),
        "live": snapshot_payload(snapshot),
        "open_alarm_count": open_alarm_count,
        "today": today or {},
    }


def alarm_payload(alarm: Alarm, furnace: Furnace | None = None) -> dict:
    return {
        "id": alarm.id,
        "code": alarm.code,
        "severity": alarm.severity,
        "message": alarm.message,
        "started_at": iso(alarm.started_at),
        "ended_at": iso(alarm.ended_at),
        "is_open": alarm.ended_at is None,
        "acknowledged_at": iso(alarm.acknowledged_at),
        "acknowledged_by": alarm.acknowledged_by,
        "furnace": (
            {"id": furnace.id, "code": furnace.code, "name": furnace.name}
            if furnace is not None
            else None
        ),
    }


def gateway_payload(gateway: Gateway) -> dict:
    age = age_seconds(gateway.last_seen)
    return {
        "id": gateway.id,
        "gateway_id": gateway.gateway_id,
        "name": gateway.name,
        "version": gateway.version,
        "ip_address": gateway.ip_address,
        "online": bool(gateway.online) and age is not None and age < 120,
        "plc_ok": gateway.plc_ok,
        "buffered_samples": gateway.buffered_samples,
        "last_seen": iso(gateway.last_seen),
        "age_seconds": age,
        "factory": factory_brief(gateway.factory) if gateway.factory else None,
    }
