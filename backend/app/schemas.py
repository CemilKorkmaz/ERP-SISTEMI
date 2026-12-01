"""Pydantic şemaları: API istekleri ve MQTT yükü (payload) doğrulaması."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


# --------------------------------------------------------------------------- #
# MQTT yükü
# --------------------------------------------------------------------------- #
class Measurement(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tag: str = Field(min_length=1, max_length=48)
    value: float | int | bool | str | None = None
    unit: str | None = Field(default=None, max_length=16)

    @field_validator("tag")
    @classmethod
    def _tag_format(cls, value: str) -> str:
        cleaned = value.strip().lower().replace(" ", "_").replace("-", "_")
        allowed = set("abcdefghijklmnopqrstuvwxyz0123456789_.")
        if not set(cleaned) <= allowed:
            raise ValueError(f"Geçersiz tag adı: {value!r}")
        return cleaned


class AlarmReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    code: str = Field(min_length=1, max_length=48)
    severity: Literal["info", "warning", "critical"] = "warning"
    message: str = Field(default="", max_length=255)
    active: bool = True


class TelemetrySampleIn(BaseModel):
    """Gateway'in tek bir örnek için gönderdiği yük (batch içinde de kullanılır)."""

    model_config = ConfigDict(extra="ignore")

    schema_version: int = Field(default=1, alias="schema")
    factory: str | None = None
    furnace: str = Field(min_length=1, max_length=64)
    gateway_id: str | None = None
    ts: datetime
    seq: int | None = None
    quality: Literal["good", "bad", "uncertain"] = "good"
    measurements: list[Measurement] = Field(default_factory=list)
    alarms: list[AlarmReport] = Field(default_factory=list)

    @field_validator("ts")
    @classmethod
    def _tz_required(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("ts alanı saat dilimi içermeli (ISO-8601, örn. 2026-12-01T10:00:00Z)")
        return value


class TelemetryBatchIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    schema_version: int = Field(default=1, alias="schema")
    gateway_id: str | None = None
    factory: str | None = None
    sent_at: datetime | None = None
    samples: list[TelemetrySampleIn] = Field(default_factory=list, max_length=2000)


class GatewayStatusIn(BaseModel):
    """`erp/v1/<fabrika>/gateway/<gateway_id>/status` — retained mesaj."""

    model_config = ConfigDict(extra="ignore")

    gateway_id: str | None = None
    name: str | None = None
    factory: str | None = None
    online: bool = True
    version: str | None = None
    ip_address: str | None = None
    plc_ok: bool = False
    buffered_samples: int = 0
    ts: datetime | None = None
    details: dict[str, Any] | None = None


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
class LoginIn(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    full_name: str
    role: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class UserCreateIn(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    full_name: str = ""
    role: Literal["admin", "manager", "operator"] = "operator"


class UserUpdateIn(BaseModel):
    full_name: str | None = None
    password: str | None = Field(default=None, min_length=6, max_length=128)
    role: Literal["admin", "manager", "operator"] | None = None
    is_active: bool | None = None


class FurnaceUpdateIn(BaseModel):
    """ERP tarafı ayarları. DİKKAT: bu hedef PLC'ye yazılmaz, sadece plandır."""

    name: str | None = Field(default=None, max_length=160)
    target_temperature: float | None = None
    kind: str | None = None
    is_active: bool | None = None
    notes: str | None = None


class AlarmAckIn(BaseModel):
    note: str | None = Field(default=None, max_length=255)
