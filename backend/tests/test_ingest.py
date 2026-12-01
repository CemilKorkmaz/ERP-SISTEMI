"""Telemetri işleme (ingest) davranışı: idempotency, snapshot, olay ve alarmlar."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.ingest import ingest_sample
from app.models import Alarm, Furnace, FurnaceSnapshot, TelemetrySample
from app.schemas import AlarmReport, Measurement, TelemetrySampleIn


def make_sample(
    *,
    furnace: str = "ergitme-01",
    ts: datetime | None = None,
    temperature: float = 742.5,
    burner: bool = True,
    status: str = "heating",
    alarms: list[AlarmReport] | None = None,
) -> TelemetrySampleIn:
    return TelemetrySampleIn(
        furnace=furnace,
        factory="istanbul-1",
        gateway_id="gw-test",
        ts=ts or datetime.now(timezone.utc),
        seq=1,
        quality="good",
        measurements=[
            Measurement(tag="temperature", value=temperature, unit="°C"),
            Measurement(tag="target_temperature", value=750.0, unit="°C"),
            Measurement(tag="gas_flow", value=12.5, unit="m³/h"),
            Measurement(tag="gas_total_m3", value=1200.5, unit="m³"),
            Measurement(tag="energy_kwh", value=11644.85, unit="kWh"),
            Measurement(tag="burner", value=burner),
            Measurement(tag="status", value=status),
        ],
        alarms=alarms or [],
    )


async def test_ornek_yazilir_ve_snapshot_guncellenir(session_factory):
    async with session_factory() as session:
        outcome = await ingest_sample(session, make_sample())
        await session.commit()

        assert outcome.samples_written == 5  # burner ve status sayısal değil
        assert outcome.furnace_code == "ergitme-01"

        snapshot = await session.get(FurnaceSnapshot, outcome.furnace_id)
        assert snapshot is not None
        assert snapshot.temperature == 742.5
        assert snapshot.burner is True
        assert snapshot.status == "heating"


async def test_ayni_zaman_damgasi_tekrar_yazilmaz_qos1(session_factory):
    async with session_factory() as session:
        ts = datetime.now(timezone.utc)
        first = await ingest_sample(session, make_sample(ts=ts))
        await session.commit()
        second = await ingest_sample(session, make_sample(ts=ts))
        await session.commit()

        assert first.samples_written == 5
        assert second.samples_written == 0
        assert second.duplicates == 5

        total = await session.scalar(select(func.count(TelemetrySample.id)))
        assert total == 5


async def test_bilinmeyen_firin_otomatik_kaydedilir(session_factory):
    async with session_factory() as session:
        outcome = await ingest_sample(session, make_sample(furnace="yeni-firin-99"))
        await session.commit()
        created = await session.scalar(select(Furnace).where(Furnace.code == "yeni-firin-99"))
        assert created is not None
        assert created.id == outcome.furnace_id


async def test_alarm_acilir_ve_kapanir(session_factory):
    async with session_factory() as session:
        opened = await ingest_sample(
            session,
            make_sample(
                alarms=[AlarmReport(code="OVER_TEMPERATURE", severity="critical", message="Aşırı sıcaklık")]
            ),
        )
        await session.commit()
        assert opened.alarms_opened
        alarm = await session.scalar(select(Alarm).where(Alarm.code == "OVER_TEMPERATURE"))
        assert alarm is not None
        assert alarm.ended_at is None

        # Bir sonraki örnekte alarm bildirilmiyor -> kapanmalı
        closed = await ingest_sample(session, make_sample(ts=datetime.now(timezone.utc) + timedelta(seconds=2)))
        await session.commit()
        assert closed.alarms_closed
        await session.refresh(alarm)
        assert alarm.ended_at is not None


async def test_durum_degisimi_olay_olarak_kaydedilir(session_factory):
    async with session_factory() as session:
        ts = datetime.now(timezone.utc)
        await ingest_sample(session, make_sample(ts=ts, status="heating"))
        await session.commit()
        outcome = await ingest_sample(
            session, make_sample(ts=ts + timedelta(seconds=2), status="holding")
        )
        await session.commit()
        assert {"kind": "status_change", "value": "holding"} in outcome.events


async def test_gateway_durum_mesaji_kaydedilir(session_factory):
    """Durum mesajı gateway satırını oluşturur/günceller; ilişki lazy-load etmeden döner."""
    from app.ingest import ingest_gateway_status
    from app.schemas import GatewayStatusIn

    async with session_factory() as session:
        payload = await ingest_gateway_status(
            session,
            GatewayStatusIn(
                gateway_id="gw-test",
                name="Test Gateway",
                factory="istanbul-1",
                online=True,
                version="1.2.3",
                plc_ok=True,
                buffered_samples=7,
            ),
            topic_gateway_id="gw-test",
        )
        await session.commit()

        assert payload is not None
        assert payload["gateway_id"] == "gw-test"
        assert payload["buffered_samples"] == 7
        assert payload["factory"]["code"] == "istanbul-1"
        assert payload["online"] is True

        # Aynı gateway tekrar gelirse yeni satır oluşmamalı
        await ingest_gateway_status(
            session,
            GatewayStatusIn(gateway_id="gw-test", online=False, buffered_samples=0),
            topic_gateway_id="gw-test",
        )
        await session.commit()
        from sqlalchemy import func as sqlfunc

        from app.models import Gateway

        count = await session.scalar(sqlfunc.count(Gateway.id))
        assert count == 1
