"""Gateway ajanı: fırın başına PLC okuma döngüsü + tampon + bulut yayını."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import signal
from datetime import UTC, datetime
from pathlib import Path

from .cloud import CloudLink
from .config import FurnaceConfig, GatewayConfig
from .models import utc_iso
from .plc import PlcAdapter, build_adapter
from .spool import Spool

log = logging.getLogger("gateway.agent")


class FurnaceRunner:
    """Tek bir fırın için PLC okuma döngüsü."""

    def __init__(
        self,
        furnace: FurnaceConfig,
        adapter: PlcAdapter,
        spool: Spool,
        link: CloudLink,
        config: GatewayConfig,
    ) -> None:
        self.furnace = furnace
        self.adapter = adapter
        self.spool = spool
        self.link = link
        self.config = config
        self.seq = 0
        self.last_read_at: datetime | None = None
        self.last_error: str | None = None
        self.reads = 0
        self.errors = 0

    @property
    def connected(self) -> bool:
        return bool(getattr(self.adapter, "connected", False))

    async def run(self, stop: asyncio.Event) -> None:
        interval = self.config.plc.poll_interval_s
        reconnect = self.config.plc.reconnect_delay_s
        while not stop.is_set():
            if not self.connected:
                try:
                    await self.adapter.connect()
                    self.last_error = None
                    self.errors = 0
                    log.info("[%s] PLC bağlantısı kuruldu", self.furnace.code)
                except Exception as exc:
                    self.last_error = str(exc)
                    log.warning("[%s] PLC bağlantı hatası: %s", self.furnace.code, exc)
                    await self._sleep(stop, reconnect)
                    continue

            started = asyncio.get_running_loop().time()
            try:
                reading = await self.adapter.read()
                self.seq += 1
                payload = reading.payload(
                    furnace=self.furnace.code,
                    gateway_id=self.config.id,
                    seq=self.seq,
                )
                self.spool.add(self.furnace.code, payload)
                self.link.wake()
                self.last_read_at = datetime.now(UTC)
                self.last_error = None
                self.errors = 0
                self.reads += 1
            except Exception as exc:
                self.errors += 1
                self.last_error = str(exc)
                log.error("[%s] Okuma hatası (%d): %s", self.furnace.code, self.errors, exc)
                with contextlib.suppress(Exception):
                    await self.adapter.close()
                if self.errors >= self.config.plc.max_consecutive_errors:
                    log.warning(
                        "[%s] %d ardışık hata; bağlantı yenilenecek",
                        self.furnace.code,
                        self.errors,
                    )
                    self.errors = 0
                await self._sleep(stop, reconnect)
                continue

            elapsed = asyncio.get_running_loop().time() - started
            await self._sleep(stop, max(0.0, interval - elapsed))

    async def _sleep(self, stop: asyncio.Event, seconds: float) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=seconds)

    def status(self) -> dict:
        return {
            "code": self.furnace.code,
            "name": self.furnace.name or self.furnace.code,
            "driver": self.furnace.driver,
            "connected": self.connected,
            "last_read_at": utc_iso(self.last_read_at) if self.last_read_at else None,
            "last_error": self.last_error,
            "reads": self.reads,
            "pending": self.spool.pending_count(self.furnace.code),
        }


class GatewayAgent:
    def __init__(self, config: GatewayConfig) -> None:
        self.config = config
        self.stop = asyncio.Event()
        self.spool = Spool(
            config.buffer.path,
            max_samples=config.buffer.max_samples,
            keep_sent_hours=config.buffer.keep_sent_hours,
        )
        self.link = CloudLink(config, self.spool)
        self.runners: list[FurnaceRunner] = []
        for furnace in config.furnaces:
            adapter = build_adapter(furnace, timeout=config.plc.timeout_s)
            self.runners.append(
                FurnaceRunner(furnace, adapter, self.spool, self.link, config)
            )

    # -- çalıştırma ---------------------------------------------------------
    async def run(self) -> None:
        if not self.runners:
            raise RuntimeError("Yapılandırmada hiç fırın yok (furnaces: ...)")

        log.info(
            "Gateway başlıyor: %s (fabrika=%s, fırın=%d, MQTT=%s:%s)",
            self.config.id,
            self.config.factory,
            len(self.runners),
            self.config.cloud.mqtt.host,
            self.config.cloud.mqtt.port,
        )
        self.link.start()
        tasks = [
            asyncio.create_task(runner.run(self.stop), name=f"plc-{runner.furnace.code}")
            for runner in self.runners
        ]
        tasks.append(asyncio.create_task(self._health_loop(), name="health"))
        if self.config.demo.outage_enabled:
            tasks.append(asyncio.create_task(self._outage_loop(), name="outage-demo"))

        try:
            await self.stop.wait()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            for runner in self.runners:
                with contextlib.suppress(Exception):
                    await runner.adapter.close()
            await self.link.stop()
            self._write_status(final=True)
            self.spool.close()
            log.info("Gateway durduruldu")

    def request_stop(self, reason: str = "signal") -> None:
        if not self.stop.is_set():
            log.info("Kapatma isteği alındı: %s", reason)
            self.stop.set()

    def _install_signal_handlers(self) -> None:
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, self.request_stop, sig.name)
            except NotImplementedError:  # Windows
                signal.signal(sig, lambda *_: self.request_stop("signal"))

    # -- yardımcı döngüler --------------------------------------------------
    async def _health_loop(self) -> None:
        # Yerel durum dosyası sık, MQTT durum mesajı `status_interval_s` aralığıyla yazılır.
        interval = min(self.config.cloud.status_interval_s, 5.0)
        while not self.stop.is_set():
            all_ok = all(runner.connected for runner in self.runners)
            self.link.set_health(
                all_ok,
                {
                    "furnaces": {r.furnace.code: r.status() for r in self.runners},
                    "spool": self.spool.stats(),
                },
            )
            if self.link.connected and self.link.due_for_status():
                try:
                    await self.link.publish_status(online=True)
                except Exception as exc:
                    log.debug("Durum yayını başarısız: %s", exc)
            self._write_status()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.stop.wait(), timeout=interval)

    async def _outage_loop(self) -> None:
        """Demo: internet kesintisi + tampon + telafi senaryosunu gösterir."""
        demo = self.config.demo
        log.warning(
            "Demo ağ kesintisi aktif: her %.0fs'de %.0fs yayın durur (tampon testi)",
            demo.outage_every_s,
            demo.outage_duration_s,
        )
        while not self.stop.is_set():
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=demo.outage_every_s)
                return
            except TimeoutError:
                pass
            self.link.simulated_offline = True
            log.warning("Demo: bağlantı kesildi, veriler yerel tampona yazılıyor")
            try:
                await asyncio.wait_for(self.stop.wait(), timeout=demo.outage_duration_s)
                self.link.simulated_offline = False
                return
            except TimeoutError:
                pass
            self.link.simulated_offline = False
            self.link.wake()
            log.info(
                "Demo: bağlantı geri geldi, tampon boşaltılıyor (bekleyen: %d)",
                self.spool.pending_count(),
            )

    def _write_status(self, final: bool = False) -> None:
        payload = {
            "gateway_id": self.config.id,
            "factory": self.config.factory,
            "name": self.config.name,
            "version": self.config.version,
            "timestamp": utc_iso(),
            "running": not final,
            "mqtt_connected": self.link.connected,
            "simulated_offline": self.link.simulated_offline,
            "published_total": self.link.published_total,
            "failed_total": self.link.failed_total,
            "last_publish_at": utc_iso(self.link.last_publish_at)
            if self.link.last_publish_at
            else None,
            "last_error": self.link.last_error,
            "spool_pending": self.spool.pending_count(),
            "furnaces": [runner.status() for runner in self.runners],
        }
        path = Path(self.config.status_file)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:  # durum dosyası yazılamazsa ajan durmasın
            log.warning("Durum dosyası yazılamadı: %s", exc)


async def run_agent(config: GatewayConfig) -> None:
    agent = GatewayAgent(config)
    agent._install_signal_handlers()
    await agent.run()
