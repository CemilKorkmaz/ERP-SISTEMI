"""MQTT'den gelen telemetrinin veritabanına işlenmesi.

Akış: gateway -> MQTT (QoS1) -> bu modül -> PostgreSQL/SQLite -> WebSocket -> ERP.

Tasarım kuralları
-----------------
* Idempotent: (furnace, ts, tag) tekrar yazılmaz; QoS1 tekrar teslimatı sorun olmaz.
* Anlık değerler `furnace_snapshots`'a, geçmiş `telemetry_samples`'a yazılır.
* Durum/brülör değişimleri `furnace_events`'e, alarmlar `alarms`'a işlenir.
* Bu katman **hiçbir zaman** PLC'ye geri yazmaz (salt-okunur güvenlik ilkesi).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from .models import (
    Alarm,
    Factory,
    Furnace,
    FurnaceEvent,
    FurnaceSnapshot,
    Gateway,
    TelemetrySample,
    utcnow,
)
from .schemas import GatewayStatusIn, TelemetrySampleIn
from .serializers import gateway_payload, iso, snapshot_payload

log = logging.getLogger(__name__)

# Doğrudan snapshot alanına yazılan sayısal tag'ler
SNAPSHOT_NUMERIC = {
    "temperature",
    "target_temperature",
    "gas_flow",
    "gas_total_m3",
    "energy_kwh",
}

# Sayısal olup geçmişe yazılacak tag'ler (bilinmeyenler de kabul edilir).
STATE_TAGS = {"burner", "status", "door", "mode", "alarm_code"}
MAX_ABS_VALUE = 1e9


@dataclass
class IngestOutcome:
    samples_written: int = 0
    duplicates: int = 0
    furnace_id: int | None = None
    furnace_code: str | None = None
    snapshot: dict | None = None
    events: list[dict] = field(default_factory=list)
    alarms_opened: list[dict] = field(default_factory=list)
    alarms_closed: list[dict] = field(default_factory=list)
    ws_messages: list[dict] = field(default_factory=list)


def _as_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or abs(number) > MAX_ABS_VALUE:
        return None
    return number


def _as_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "on", "açık", "acik", "open", "running"}:
            return True
        if lowered in {"false", "0", "off", "kapalı", "kapali", "closed", "stopped"}:
            return False
    return None


async def get_or_create_furnace(
    session: AsyncSession, furnace_code: str, factory_code: str | None
) -> Furnace:
    """Kayıtlı olmayan fırın gelirse otomatik kaydeder (saha devreye alma kolaylığı)."""
    furnace = await session.scalar(select(Furnace).where(Furnace.code == furnace_code))
    if furnace is not None:
        return furnace

    factory: Factory | None = None
    if factory_code:
        factory = await session.scalar(select(Factory).where(Factory.code == factory_code))
    if factory is None:
        factory = await session.scalar(select(Factory).order_by(Factory.id).limit(1))
    if factory is None:
        factory = Factory(code=factory_code or "default", name="Varsayılan Fabrika")
        session.add(factory)
        await session.flush()

    furnace = Furnace(
        factory_id=factory.id,
        code=furnace_code,
        name=furnace_code,
        kind="other",
        is_active=True,
        notes="MQTT üzerinden otomatik kaydedildi; adı ve tipi ayarlanmalı.",
    )
    session.add(furnace)
    await session.flush()
    log.warning("Yeni fırın otomatik kaydedildi: %s (%s)", furnace_code, factory.code)
    return furnace


async def _apply_alarms(
    session: AsyncSession,
    furnace: Furnace,
    reported: list,
    ts: datetime,
    outcome: IngestOutcome,
) -> str | None:
    """Gateway'in bildirdiği *aktif* alarm listesi ile DB'yi senkronlar."""
    open_alarms = {
        alarm.code: alarm
        for alarm in (
            await session.scalars(
                select(Alarm).where(
                    Alarm.furnace_id == furnace.id, Alarm.ended_at.is_(None)
                )
            )
        ).all()
    }
    active_codes: set[str] = set()
    highest: tuple[int, str] | None = None
    severity_rank = {"info": 1, "warning": 2, "critical": 3}

    for report in reported:
        if not report.active:
            continue
        active_codes.add(report.code)
        rank = severity_rank.get(report.severity, 1)
        if highest is None or rank > highest[0]:
            highest = (rank, report.code)

        existing = open_alarms.get(report.code)
        if existing is None:
            alarm = Alarm(
                furnace_id=furnace.id,
                code=report.code,
                severity=report.severity,
                message=report.message or report.code,
                started_at=ts,
            )
            session.add(alarm)
            await session.flush()
            outcome.alarms_opened.append(
                {
                    "id": alarm.id,
                    "code": alarm.code,
                    "severity": alarm.severity,
                    "message": alarm.message,
                    "started_at": iso(alarm.started_at),
                }
            )
            session.add(
                FurnaceEvent(
                    furnace_id=furnace.id,
                    ts=ts,
                    kind="alarm_open",
                    detail=alarm.message,
                    value=alarm.code,
                )
            )
            log.info("Alarm açıldı: %s / %s", furnace.code, alarm.code)
        elif existing.severity != report.severity or (
            report.message and existing.message != report.message
        ):
            existing.severity = report.severity
            existing.message = report.message or existing.message

    # Artık bildirilmeyen alarmları kapat
    for code, alarm in open_alarms.items():
        if code not in active_codes:
            alarm.ended_at = ts
            outcome.alarms_closed.append({"id": alarm.id, "code": code})
            session.add(
                FurnaceEvent(
                    furnace_id=furnace.id,
                    ts=ts,
                    kind="alarm_close",
                    detail=alarm.message,
                    value=code,
                )
            )

    return highest[1] if highest else None


async def ingest_sample(
    session: AsyncSession,
    sample: TelemetrySampleIn,
    *,
    factory_hint: str | None = None,
    gateway_hint: str | None = None,
) -> IngestOutcome:
    """Tek bir telemetri örneğini işler (transaction'ı çağıran commit eder)."""
    outcome = IngestOutcome()
    factory_code = sample.factory or factory_hint
    furnace = await get_or_create_furnace(session, sample.furnace, factory_code)
    outcome.furnace_id = furnace.id
    outcome.furnace_code = furnace.code

    ts = sample.ts.astimezone(UTC).replace(tzinfo=None)
    received_at = utcnow()
    gateway_id = sample.gateway_id or gateway_hint

    snapshot = await session.get(FurnaceSnapshot, furnace.id)
    if snapshot is None:
        snapshot = FurnaceSnapshot(furnace_id=furnace.id)
        session.add(snapshot)
    previous_status = snapshot.status
    previous_burner = snapshot.burner
    previous_alarm = snapshot.alarm_code

    numeric: dict[str, float] = {}
    for measurement in sample.measurements:
        tag = measurement.tag
        number = _as_float(measurement.value)
        if tag in STATE_TAGS:
            continue
        if number is None:
            continue
        numeric[tag] = number

    # Aynı ts+tag daha önce yazıldıysa atlanır (QoS1 tekrar teslimatı)
    if numeric:
        existing_tags = set(
            (
                await session.scalars(
                    select(TelemetrySample.tag).where(
                        TelemetrySample.furnace_id == furnace.id,
                        TelemetrySample.ts == ts,
                        TelemetrySample.tag.in_(list(numeric)),
                    )
                )
            ).all()
        )
        for tag, value in numeric.items():
            if tag in existing_tags:
                outcome.duplicates += 1
                continue
            unit = next(
                (m.unit for m in sample.measurements if m.tag == tag and m.unit),
                "°C" if "temperature" in tag else None,
            )
            session.add(
                TelemetrySample(
                    furnace_id=furnace.id,
                    ts=ts,
                    tag=tag,
                    value=value,
                    unit=unit,
                    quality=sample.quality,
                    gateway_id=gateway_id,
                    seq=sample.seq,
                    received_at=received_at,
                )
            )
            outcome.samples_written += 1

    # --- Anlık durum -------------------------------------------------------
    for tag, value in numeric.items():
        if tag in SNAPSHOT_NUMERIC:
            setattr(snapshot, tag, value)

    state_values: dict[str, object] = {}
    for measurement in sample.measurements:
        if measurement.tag in STATE_TAGS:
            state_values[measurement.tag] = measurement.value

    if "burner" in state_values:
        burner = _as_bool(state_values["burner"])
        if burner is not None:
            snapshot.burner = burner
    if "status" in state_values and state_values["status"] is not None:
        status_text = str(state_values["status"]).strip()[:32].lower()
        if status_text:
            snapshot.status = status_text

    # Yeni örnek daha eskiyse anlık görüntüyü geriye sarma
    if snapshot.ts is None or ts >= snapshot.ts:
        snapshot.ts = ts
        snapshot.received_at = received_at
        snapshot.gateway_id = gateway_id
        snapshot.quality = sample.quality
        snapshot.seq = sample.seq
        snapshot.sample_count = (snapshot.sample_count or 0) + 1
        snapshot.alarm_code = await _apply_alarms(
            session, furnace, sample.alarms, ts, outcome
        )
    else:
        # Geçmişten gelen (offline tampon) örnek: sadece alarmları işle
        await _apply_alarms(session, furnace, sample.alarms, ts, outcome)

    if previous_status != snapshot.status and snapshot.status:
        session.add(
            FurnaceEvent(
                furnace_id=furnace.id,
                ts=ts,
                kind="status_change",
                detail="Fırın durumu değişti",
                value=snapshot.status,
            )
        )
        outcome.events.append({"kind": "status_change", "value": snapshot.status})
    if previous_burner != snapshot.burner and snapshot.burner is not None:
        session.add(
            FurnaceEvent(
                furnace_id=furnace.id,
                ts=ts,
                kind="burner_change",
                detail="Brülör durumu değişti",
                value="on" if snapshot.burner else "off",
            )
        )
        outcome.events.append(
            {"kind": "burner_change", "value": "on" if snapshot.burner else "off"}
        )

    snapshot_dict = snapshot_payload(snapshot)
    outcome.snapshot = snapshot_dict

    outcome.ws_messages.append(
        {
            "type": "telemetry",
            "furnace": {
                "id": furnace.id,
                "code": furnace.code,
                "name": furnace.name,
                "kind": furnace.kind,
                "live": snapshot_dict,
                "plan_target_temperature": furnace.target_temperature,
                "open_alarm_count": None,
                "alarm_code_changed": previous_alarm != snapshot.alarm_code,
            },
            "samples_written": outcome.samples_written,
        }
    )
    return outcome


async def ingest_gateway_status(
    session: AsyncSession, status: GatewayStatusIn, topic_gateway_id: str
) -> dict | None:
    """Gateway canlılık/durum mesajını işler."""
    gateway_code = status.gateway_id or topic_gateway_id
    factory: Factory | None = None
    if status.factory:
        factory = await session.scalar(select(Factory).where(Factory.code == status.factory))

    gateway = await session.scalar(
        select(Gateway)
        .options(selectinload(Gateway.factory))
        .where(Gateway.gateway_id == gateway_code)
    )
    if gateway is None:
        gateway = Gateway(gateway_id=gateway_code, name=status.name or gateway_code)
        gateway.factory = factory  # ilişkiyi nesne olarak ata: async lazy-load yapılmasın
        session.add(gateway)
        await session.flush()
    elif factory is not None:
        gateway.factory = factory
    gateway.online = status.online
    gateway.version = status.version or gateway.version
    gateway.ip_address = status.ip_address or gateway.ip_address
    gateway.plc_ok = status.plc_ok
    gateway.buffered_samples = max(0, int(status.buffered_samples or 0))
    gateway.last_seen = utcnow()
    if status.name:
        gateway.name = status.name
    if status.details:
        import json

        gateway.meta = json.dumps(status.details, ensure_ascii=False)[:4000]
    return gateway_payload(gateway)
