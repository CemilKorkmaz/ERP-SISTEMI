"""OPC UA sürücüsü (asyncua).

Önerilen protokol: OPC UA sunucusu olan PLC'lerde şifreli, sertifikalı ve
standart bir veri modeli sunar. Sadece **okuma** yapılır.

    opcua:
      endpoint: "opc.tcp://10.0.0.11:4840"
      security: basic256sha256
      nodes:
        temperature: "ns=2;s=Channel1.Device1.Temperature"
        burner: "ns=2;s=Channel1.Device1.Burner"
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from typing import Any

from ..config import OpcUaConfig
from ..models import Measurement, Reading
from .base import PlcAdapter, PlcError


class OpcUaPlc(PlcAdapter):
    def __init__(self, code: str, config: OpcUaConfig, timeout: float = 5.0) -> None:
        self.code = code
        self.config = config
        self.timeout = timeout
        self.connected = False
        self._client: Any = None

    async def connect(self) -> None:
        try:
            from asyncua import Client
        except ImportError as exc:  # pragma: no cover - opsiyonel bağımlılık
            raise PlcError(
                "asyncua kurulu değil. `pip install asyncua` veya gateway[plc] kurun."
            ) from exc

        client = Client(url=self.config.endpoint, timeout=self.timeout)
        if self.config.security == "basic256sha256":
            try:  # pragma: no cover - sertifika gerektirir
                await client.set_security_string(
                    "Basic256Sha256,SignAndEncrypt,cert.pem,key.pem"
                )
            except Exception as exc:
                raise PlcError(f"OPC UA güvenlik ayarı başarısız: {exc}") from exc
        if self.config.username:
            client.set_user(self.config.username)
            client.set_password(self.config.password or "")

        try:
            await client.connect()
        except Exception as exc:
            raise PlcError(f"OPC UA bağlantısı kurulamadı ({self.config.endpoint}): {exc}") from exc
        self._client = client
        self.connected = True

    async def close(self) -> None:
        if self._client is not None:
            with contextlib.suppress(Exception):  # pragma: no cover
                await self._client.disconnect()
        self._client = None
        self.connected = False

    async def describe(self) -> dict:
        return {
            "driver": "opcua",
            "endpoint": self.config.endpoint,
            "tags": sorted(self.config.nodes),
        }

    async def read(self) -> Reading:
        if not self.connected or self._client is None:
            raise PlcError("OPC UA bağlı değil")

        measurements: list[Measurement] = []
        try:
            for tag, node_id in self.config.nodes.items():
                node = self._client.get_node(node_id)
                value = await node.read_value()
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    value = float(value)
                measurements.append(
                    Measurement(tag, value, self.config.units.get(tag))
                )
        except Exception as exc:
            raise PlcError(f"OPC UA okuma hatası: {exc}") from exc
        return Reading(ts=datetime.now(UTC), measurements=measurements, quality="good")
