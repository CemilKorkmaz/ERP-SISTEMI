"""Bulut bağlantısı: MQTT yayıncısı + tampon boşaltma + canlılık bildirimi.

* QoS 1 ile yayın yapar (en az bir kez). Backend tekrarları (furnace, ts, tag)
  benzersizliğiyle ayıklar -> veri çiftlenmez.
* MQTT koptuğunda tampon dolar; bağlantı gelince eskiden yeniye boşaltılır.
* `will` (LWT) mesajı sayesinde gateway çökerse bulut bunu anında "offline" görür.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import ssl
from datetime import UTC, datetime

import aiomqtt

from .config import GatewayConfig
from .models import utc_iso
from .spool import Spool

log = logging.getLogger("gateway.cloud")


class CloudLink:
    def __init__(self, config: GatewayConfig, spool: Spool) -> None:
        self.config = config
        self.spool = spool
        self.connected = False
        self.published_total = 0
        self.failed_total = 0
        self.last_publish_at: datetime | None = None
        self.last_error: str | None = None
        self.simulated_offline = False
        self.plc_ok = False
        self.plc_details: dict = {}
        self._client: aiomqtt.Client | None = None
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._last_status: datetime | None = None
        self._last_purge = datetime.now(UTC)

    # -- topic yardımcıları -------------------------------------------------
    @property
    def status_topic(self) -> str:
        return f"{self.config.cloud.mqtt.topic_prefix}/{self.config.factory}/gateway/{self.config.id}/status"

    def telemetry_topic(self, furnace_code: str) -> str:
        return f"{self.config.cloud.mqtt.topic_prefix}/{self.config.factory}/{furnace_code}/telemetry"

    # -- yaşam döngüsü ------------------------------------------------------
    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run(), name="cloud-link")

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self.connected = False

    def wake(self) -> None:
        self._wake.set()

    def set_health(self, plc_ok: bool, details: dict | None = None) -> None:
        self.plc_ok = plc_ok
        if details is not None:
            self.plc_details = details

    # -- bağlantı döngüsü ---------------------------------------------------
    def _tls_context(self) -> ssl.SSLContext | None:
        mqtt = self.config.cloud.mqtt
        if not mqtt.tls:
            return None
        context = ssl.create_default_context(cafile=mqtt.ca_cert) if mqtt.ca_cert else ssl.create_default_context()
        if mqtt.insecure_skip_verify:
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        return context

    async def _run(self) -> None:
        backoff = 1.0
        mqtt = self.config.cloud.mqtt
        while True:
            will_payload = json.dumps(
                {
                    "gateway_id": self.config.id,
                    "online": False,
                    "version": self.config.version,
                    "ts": utc_iso(),
                    "reason": "connection_lost",
                }
            )
            try:
                async with aiomqtt.Client(
                    hostname=mqtt.host,
                    port=mqtt.port,
                    username=mqtt.username or None,
                    password=mqtt.password or None,
                    identifier=mqtt.client_id or self.config.id,
                    keepalive=mqtt.keepalive,
                    tls_context=self._tls_context(),
                    will=aiomqtt.Will(
                        topic=self.status_topic,
                        payload=will_payload,
                        qos=1,
                        retain=True,
                    ),
                ) as client:
                    self._client = client
                    self.connected = True
                    self.last_error = None
                    backoff = 1.0
                    log.info("Bulut MQTT bağlantısı kuruldu: %s:%s", mqtt.host, mqtt.port)
                    await self.publish_status(online=True)
                    await self._serve(client)
            except asyncio.CancelledError:
                raise
            except aiomqtt.MqttError as exc:
                self.connected = False
                self._client = None
                self.last_error = str(exc)
                log.warning("MQTT koptu: %s (%.0fs sonra tekrar)", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)
            except Exception as exc:  # pragma: no cover - beklenmeyen
                self.connected = False
                self._client = None
                self.last_error = str(exc)
                log.exception("MQTT döngüsünde hata")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60)

    async def _serve(self, client: aiomqtt.Client) -> None:
        """Bağlıyken: tamponu boşalt, canlılık yayınla, temizlik yap."""
        interval = self.config.cloud.publish_interval_s
        while True:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=interval)
            self._wake.clear()

            if self.due_for_status():
                await self.publish_status(online=True)
            await self._drain()

            now = datetime.now(UTC)
            if (now - self._last_purge).total_seconds() > 3600:
                removed = self.spool.purge()
                if removed:
                    log.debug("Tampondan %d eski kayıt temizlendi", removed)
                self._last_purge = now

    def due_for_status(self) -> bool:
        if self._last_status is None:
            return True
        return (
            datetime.now(UTC) - self._last_status
        ).total_seconds() >= self.config.cloud.status_interval_s

    # -- yayın --------------------------------------------------------------
    async def _drain(self) -> None:
        if self.simulated_offline or not self.connected or self._client is None:
            return
        batch_size = self.config.cloud.batch_size
        for furnace in self.config.furnaces:
            while True:
                batch = self.spool.pending(furnace.code, batch_size)
                if not batch:
                    break
                ids = [row[0] for row in batch]
                payload = {
                    "schema": 1,
                    "gateway_id": self.config.id,
                    "factory": self.config.factory,
                    "sent_at": utc_iso(),
                    "samples": [row[1] for row in batch],
                }
                try:
                    await self._client.publish(
                        self.telemetry_topic(furnace.code),
                        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                        qos=self.config.cloud.mqtt.qos,
                        retain=False,
                    )
                except Exception as exc:
                    self.spool.bump_attempts(ids)
                    self.failed_total += 1
                    self.last_error = str(exc)
                    log.warning("Telemetri yayınlanamadı (%s): %s", furnace.code, exc)
                    raise aiomqtt.MqttError(str(exc)) from exc
                self.spool.mark_sent(ids)
                self.published_total += len(ids)
                self.last_publish_at = datetime.now(UTC)
                if len(batch) < batch_size:
                    break

    async def publish_status(self, online: bool = True) -> None:
        if not self.connected or self._client is None:
            return
        payload = {
            "gateway_id": self.config.id,
            "name": self.config.name,
            "factory": self.config.factory,
            "online": online,
            "version": self.config.version,
            "plc_ok": self.plc_ok,
            "buffered_samples": self.spool.pending_count(),
            "ts": utc_iso(),
            "details": {
                "furnaces": [f.code for f in self.config.furnaces],
                "published_total": self.published_total,
                **(self.plc_details or {}),
            },
        }
        try:
            await self._client.publish(
                self.status_topic,
                json.dumps(payload, ensure_ascii=False),
                qos=1,
                retain=True,
            )
            self._last_status = datetime.now(UTC)
        except Exception as exc:
            log.warning("Durum mesajı yayınlanamadı: %s", exc)
            raise
