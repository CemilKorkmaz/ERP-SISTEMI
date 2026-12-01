"""PLC sürücü arayüzü.

Yeni bir protokol eklemek için bu sınıfı uygulayıp `plc/__init__.py` içindeki
`build_adapter` fonksiyonuna kaydetmek yeterlidir.
"""

from __future__ import annotations

from typing import Protocol

from ..models import Reading


class PlcError(RuntimeError):
    """PLC iletişim hatası (agent yeniden bağlanmayı dener)."""


class PlcAdapter(Protocol):
    code: str
    connected: bool

    async def connect(self) -> None: ...

    async def read(self) -> Reading: ...

    async def close(self) -> None: ...

    async def describe(self) -> dict: ...
