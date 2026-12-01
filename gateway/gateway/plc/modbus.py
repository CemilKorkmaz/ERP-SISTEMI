"""Modbus TCP sürücüsü (pymodbus 3.x).

PLC register haritası YAML'de tanımlanır:

    registers:
      temperature:      { address: 100, type: uint16, scale: 0.1, unit: "°C" }
      target_temperature: { address: 101, type: uint16, scale: 0.1, unit: "°C" }
      burner:           { address: 110, type: uint16, bool_from: nonzero }
      gas_flow:         { address: 120, type: uint32, scale: 0.01, unit: "m³/h" }

Bu modül yalnızca **okuma** yapar; yazma fonksiyonu bilinçli olarak yoktur.
"""

from __future__ import annotations

import contextlib
import struct
from datetime import UTC, datetime
from typing import Any

from ..config import ModbusConfig, RegisterConfig
from ..models import Measurement, Reading
from .base import PlcAdapter, PlcError

_WORD_COUNT = {"uint16": 1, "int16": 1, "uint32": 2, "int32": 2, "float32": 2}


class ModbusPlc(PlcAdapter):
    def __init__(self, code: str, config: ModbusConfig, timeout: float = 5.0) -> None:
        self.code = code
        self.config = config
        self.timeout = timeout
        self.connected = False
        self._client: Any = None

    async def connect(self) -> None:
        try:
            from pymodbus.client import AsyncModbusTcpClient
        except ImportError as exc:  # pragma: no cover - opsiyonel bağımlılık
            raise PlcError(
                "pymodbus kurulu değil. `pip install pymodbus` veya gateway[plc] kurun."
            ) from exc

        client = AsyncModbusTcpClient(
            host=self.config.host, port=self.config.port, timeout=self.timeout
        )
        connected = await client.connect()
        if not connected:
            raise PlcError(f"Modbus bağlantısı kurulamadı: {self.config.host}:{self.config.port}")
        self._client = client
        self.connected = True

    async def close(self) -> None:
        if self._client is not None:
            with contextlib.suppress(Exception):  # pragma: no cover
                self._client.close()
        self._client = None
        self.connected = False

    async def describe(self) -> dict:
        return {
            "driver": "modbus",
            "host": self.config.host,
            "port": self.config.port,
            "unit": self.config.unit,
            "tags": sorted(self.config.registers),
        }

    async def _read_registers(self, address: int, count: int) -> list[int]:
        assert self._client is not None
        # pymodbus 3.7+ `device_id`, eskiler `slave` kullanır.
        for kwargs in ({"device_id": self.config.unit}, {"slave": self.config.unit}):
            try:
                response = await self._client.read_holding_registers(
                    address=address, count=count, **kwargs
                )
            except TypeError:
                continue
            except Exception as exc:
                raise PlcError(f"Modbus okuma hatası (adres {address}): {exc}") from exc
            if response is None or response.isError():
                raise PlcError(f"Modbus yanıt hatası (adres {address}): {response}")
            registers = getattr(response, "registers", None)
            if not registers:
                raise PlcError(f"Modbus boş yanıt (adres {address})")
            return list(registers)
        raise PlcError("pymodbus sürümü desteklenmiyor (device_id/slave parametresi yok)")

    def _decode(self, register: RegisterConfig, words: list[int]) -> float | bool:
        raw = b""
        for word in words:
            raw += struct.pack(">H", word & 0xFFFF)
        if self.config.byte_order == "little" and len(words) > 1:
            raw = b"".join(reversed([raw[i : i + 2] for i in range(0, len(raw), 2)]))
        kind = register.type
        if kind == "uint16":
            value: float = float(words[0])
        elif kind == "int16":
            value = float(struct.unpack(">h", raw)[0])
        elif kind == "uint32":
            value = float(struct.unpack(">I", raw)[0])
        elif kind == "int32":
            value = float(struct.unpack(">i", raw)[0])
        else:
            value = float(struct.unpack(">f", raw)[0])
        if register.bool_from == "nonzero":
            return value != 0
        return value * register.scale + register.offset

    async def read(self) -> Reading:
        if not self.connected or self._client is None:
            raise PlcError("Modbus bağlı değil")

        measurements: list[Measurement] = []
        for tag, register in self.config.registers.items():
            words = await self._read_registers(register.address, _WORD_COUNT[register.type])
            value = self._decode(register, words)
            measurements.append(Measurement(tag, value, register.unit))
        return Reading(ts=datetime.now(UTC), measurements=measurements, quality="good")
