"""MQTT abonesi (bulut tarafı).

Topic şeması (`MQTT_TOPIC_PREFIX=erp/v1`):

    erp/v1/<fabrika>/<firin>/telemetry          # tekil örnek veya batch
    erp/v1/<fabrika>/gateway/<gateway_id>/status # retained, LWT ile "offline"

QoS 1 kullanılır (en az bir kez teslim). Tekrarlar `ingest` katmanında
(furnace, ts, tag) benzersizliğiyle ayıklanır.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import ssl
from datetime import UTC, datetime

import aiomqtt
import pydantic

from .config import settings
from .db import SessionLocal
from .ingest import ingest_gateway_status, ingest_sample
from .realtime import hub
from .schemas import GatewayStatusIn, TelemetryBatchIn, TelemetrySampleIn

log = logging.getLogger(__name__)

_telemetry_re = re.compile(
    rf"^{re.escape(settings.mqtt_topic_prefix)}/(?P<factory>[^/]+)/(?P<furnace>[^/]+)/telemetry$"
)
_status_re = re.compile(
    rf"^{re.escape(settings.mqtt_topic_prefix)}/(?P<factory>[^/]+)/gateway/(?P<gateway>[^/]+)/status$"
)


class MqttIngestor:
    """Arka planda çalışan, kopunca kendini yeniden bağlayan MQTT tüketicisi."""

    def __init__(self) -> None:
        self.connected = False
        self.last_error: str | None = None
        self.last_message_at: datetime | None = None
        self.messages_total = 0
        self.samples_total = 0
        self._task: asyncio.Task | None = None

    # -- yaşam döngüsü ------------------------------------------------------
    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="mqtt-ingestor")

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self.connected = False

    # -- bağlantı döngüsü ---------------------------------------------------
    async def _run(self) -> None:
        backoff = 1.0
        topic = f"{settings.mqtt_topic_prefix}/#"
        while True:
            tls_context = ssl.create_default_context() if settings.mqtt_tls else None
            if tls_context and settings.mqtt_ca_cert:
                tls_context.load_verify_locations(settings.mqtt_ca_cert)
            try:
                async with aiomqtt.Client(
                    hostname=settings.mqtt_host,
                    port=settings.mqtt_port,
                    username=settings.mqtt_username or None,
                    password=settings.mqtt_password or None,
                    identifier=f"{settings.mqtt_client_id}-{settings.env}",
                    tls_context=tls_context,
                    keepalive=30,
                ) as client:
                    self.connected = True
                    self.last_error = None
                    backoff = 1.0
                    await client.subscribe(topic, qos=1)
                    log.info(
                        "MQTT bağlandı: %s:%s (abone: %s)",
                        settings.mqtt_host,
                        settings.mqtt_port,
                        topic,
                    )
                    async for message in client.messages:
                        payload = message.payload
                        if isinstance(payload, (bytes, bytearray)):
                            raw = bytes(payload).decode("utf-8", errors="replace")
                        else:
                            raw = str(payload)
                        try:
                            await self._dispatch(str(message.topic), raw)
                        except Exception:  # tek mesaj hatası tüketiciyi durdurmasın
                            log.exception("MQTT mesajı işlenemedi: %s", message.topic)
            except asyncio.CancelledError:
                raise
            except aiomqtt.MqttError as exc:
                self.connected = False
                self.last_error = str(exc)
                log.warning("MQTT bağlantı hatası: %s (%.1fs sonra tekrar)", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)
            except Exception as exc:  # beklenmeyen
                self.connected = False
                self.last_error = str(exc)
                log.exception("MQTT döngüsünde beklenmeyen hata")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)

    # -- mesaj işleme -------------------------------------------------------
    async def _dispatch(self, topic: str, raw: str) -> None:
        self.last_message_at = datetime.now(UTC)
        self.messages_total += 1

        status_match = _status_re.match(topic)
        if status_match:
            await self._handle_status(status_match, raw)

        telemetry_match = _telemetry_re.match(topic)
        if telemetry_match:
            await self._handle_telemetry(telemetry_match, raw)

    async def _handle_status(self, match: re.Match[str], raw: str) -> None:
        try:
            data = json.loads(raw)
            status = GatewayStatusIn.model_validate(data)
        except (json.JSONDecodeError, pydantic.ValidationError) as exc:
            log.warning("Geçersiz gateway durum mesajı: %s", exc)
            return

        async with SessionLocal() as session:
            payload = await ingest_gateway_status(session, status, match.group("gateway"))
            await session.commit()
        if payload:
            await hub.broadcast({"type": "gateway", "gateway": payload})

    async def _handle_telemetry(self, match: re.Match[str], raw: str) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            log.warning("Telemetri JSON değil: %s", match.group("furnace"))
            return

        factory_hint = match.group("factory")
        try:
            if isinstance(data, list):
                batch = TelemetryBatchIn.model_validate({"samples": data})
            elif isinstance(data, dict) and "samples" in data:
                batch = TelemetryBatchIn.model_validate(data)
            else:
                single = TelemetrySampleIn.model_validate(data)
                batch = TelemetryBatchIn(
                    gateway_id=single.gateway_id,
                    factory=single.factory,
                    samples=[single],
                )
        except pydantic.ValidationError as exc:
            log.warning("Geçersiz telemetri (%s): %s", match.group("furnace"), exc.errors()[:2])
            return

        outcomes = []
        async with SessionLocal() as session:
            for sample in batch.samples:
                outcome = await ingest_sample(
                    session,
                    sample,
                    factory_hint=batch.factory or factory_hint,
                    gateway_hint=batch.gateway_id,
                )
                self.samples_total += outcome.samples_written
                outcomes.append(outcome)
            await session.commit()

        # Yayınlar commit sonrası yapılır: istemci DB'de olmayan veri görmez.
        # Batch (özellikle offline telafisi) sırasında her örneği ayrı ayrı yayınlamak
        # ekranları boğar; fırın başına yalnızca en son anlık değer gönderilir.
        latest: dict[str, dict] = {}
        for outcome in outcomes:
            if outcome.furnace_code and outcome.ws_messages:
                latest[outcome.furnace_code] = outcome.ws_messages[-1]

        for message in latest.values():
            await hub.broadcast(message)

        for outcome in outcomes:
            if outcome.alarms_opened:
                await hub.broadcast(
                    {
                        "type": "alarm_opened",
                        "furnace": {"id": outcome.furnace_id, "code": outcome.furnace_code},
                        "alarms": outcome.alarms_opened,
                    }
                )
            if outcome.alarms_closed:
                await hub.broadcast(
                    {
                        "type": "alarm_closed",
                        "furnace": {"id": outcome.furnace_id, "code": outcome.furnace_code},
                        "alarms": outcome.alarms_closed,
                    }
                )


ingestor = MqttIngestor()
