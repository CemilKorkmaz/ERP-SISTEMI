"""Gateway içi veri taşıyıcıları."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


def utc_iso(moment: datetime | None = None) -> str:
    moment = moment or datetime.now(UTC)
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


@dataclass(slots=True)
class Measurement:
    tag: str
    value: Any
    unit: str | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"tag": self.tag, "value": self.value}
        if self.unit:
            payload["unit"] = self.unit
        return payload


@dataclass(slots=True)
class ActiveAlarm:
    code: str
    severity: str = "warning"
    message: str = ""
    active: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "active": self.active,
        }


@dataclass(slots=True)
class Reading:
    """Bir PLC okuma çevriminin sonucu."""

    ts: datetime
    measurements: list[Measurement] = field(default_factory=list)
    alarms: list[ActiveAlarm] = field(default_factory=list)
    quality: str = "good"

    def payload(self, *, furnace: str, gateway_id: str, seq: int) -> dict[str, Any]:
        return {
            "schema": 1,
            "furnace": furnace,
            "gateway_id": gateway_id,
            "ts": utc_iso(self.ts),
            "seq": seq,
            "quality": self.quality,
            "measurements": [m.to_dict() for m in self.measurements],
            "alarms": [a.to_dict() for a in self.alarms],
        }
