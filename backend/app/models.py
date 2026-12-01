"""SQLAlchemy modelleri.

Tasarım notları
---------------
* Zaman damgaları **naive UTC** olarak saklanır (SQLite/PostgreSQL uyumu için).
  Dışarıya ISO-8601 `...Z` biçiminde verilir (bkz. `app.serializers`).
* Ham ölçümler `telemetry_samples` tablosunda (furnace, ts, tag) bazında tutulur.
  Aynı (furnace, ts, tag) üçlüsü tekrar gelirse yazılmaz -> MQTT QoS1'in
  "at-least-once" teslimatı idempotent hale gelir.
* Ekranların hızlı açılması için son değerler `furnace_snapshots` tablosunda
  ayrıca tutulur (her fırın için tek satır).
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    """Saat dilimi bilgisi olmayan UTC zaman (DB'de tek biçim)."""
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


# --------------------------------------------------------------------------- #
# Organizasyon
# --------------------------------------------------------------------------- #
class Factory(Base, TimestampMixin):
    """Fabrika / saha."""

    __tablename__ = "factories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    location: Mapped[str | None] = mapped_column(String(160))
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Istanbul")

    furnaces: Mapped[list[Furnace]] = relationship(back_populates="factory")


class Furnace(Base, TimestampMixin):
    """Fırın / makine. `code` MQTT topic'lerinde kullanılır, global benzersizdir."""

    __tablename__ = "furnaces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    factory_id: Mapped[int] = mapped_column(ForeignKey("factories.id"), index=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    # melting | homogenizing | tempering | other
    kind: Mapped[str] = mapped_column(String(32), default="other")
    target_temperature: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(16), default="°C")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    # ERP tarafındaki plan hedefi otomatik mı gelsin? (PLC'ye yazım YOK)
    notes: Mapped[str | None] = mapped_column(Text)

    factory: Mapped[Factory] = relationship(back_populates="furnaces")
    snapshot: Mapped[FurnaceSnapshot | None] = relationship(back_populates="furnace")


class Gateway(Base, TimestampMixin):
    """Fabrika bilgisayarında çalışan veri toplama ajanı."""

    __tablename__ = "gateways"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gateway_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    factory_id: Mapped[int | None] = mapped_column(ForeignKey("factories.id"))
    name: Mapped[str] = mapped_column(String(160), default="")
    version: Mapped[str] = mapped_column(String(32), default="")
    ip_address: Mapped[str | None] = mapped_column(String(64))
    online: Mapped[bool] = mapped_column(Boolean, default=False)
    plc_ok: Mapped[bool] = mapped_column(Boolean, default=False)
    buffered_samples: Mapped[int] = mapped_column(Integer, default=0)
    last_seen: Mapped[datetime | None] = mapped_column(DateTime)
    meta: Mapped[str | None] = mapped_column(Text)  # JSON

    factory: Mapped[Factory | None] = relationship()


class User(Base, TimestampMixin):
    """ERP kullanıcısı (işçi / müdür / yönetici)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="operator")  # admin|manager|operator
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login: Mapped[datetime | None] = mapped_column(DateTime)


# --------------------------------------------------------------------------- #
# Telemetri
# --------------------------------------------------------------------------- #
class TelemetrySample(Base):
    """Tek bir ölçüm noktası (sayısal). Uzun format: esnek tag isimleri."""

    __tablename__ = "telemetry_samples"
    __table_args__ = (
        UniqueConstraint("furnace_id", "ts", "tag", name="uq_sample_furnace_ts_tag"),
        Index("ix_sample_furnace_tag_ts", "furnace_id", "tag", "ts"),
        Index("ix_sample_ts", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    furnace_id: Mapped[int] = mapped_column(ForeignKey("furnaces.id"), index=True)
    ts: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    tag: Mapped[str] = mapped_column(String(48), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str | None] = mapped_column(String(16))
    quality: Mapped[str] = mapped_column(String(16), default="good")
    gateway_id: Mapped[str | None] = mapped_column(String(64))
    seq: Mapped[int | None] = mapped_column(Integer)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FurnaceSnapshot(Base):
    """Fırının son bilinen durumu (ekranların ilk yüklemesi için)."""

    __tablename__ = "furnace_snapshots"

    furnace_id: Mapped[int] = mapped_column(ForeignKey("furnaces.id"), primary_key=True)
    ts: Mapped[datetime | None] = mapped_column(DateTime)
    received_at: Mapped[datetime | None] = mapped_column(DateTime)
    gateway_id: Mapped[str | None] = mapped_column(String(64))
    temperature: Mapped[float | None] = mapped_column(Float)
    target_temperature: Mapped[float | None] = mapped_column(Float)
    gas_flow: Mapped[float | None] = mapped_column(Float)
    gas_total_m3: Mapped[float | None] = mapped_column(Float)
    energy_kwh: Mapped[float | None] = mapped_column(Float)
    burner: Mapped[bool | None] = mapped_column(Boolean)
    status: Mapped[str | None] = mapped_column(String(32))
    alarm_code: Mapped[str | None] = mapped_column(String(48))
    quality: Mapped[str] = mapped_column(String(16), default="good")
    seq: Mapped[int | None] = mapped_column(Integer)
    sample_count: Mapped[int] = mapped_column(Integer, default=0)

    furnace: Mapped[Furnace] = relationship(back_populates="snapshot")


class FurnaceEvent(Base):
    """Durum değişimleri: brülör açıldı/kapandı, ısınmaya geçti, hedef değişti..."""

    __tablename__ = "furnace_events"
    __table_args__ = (Index("ix_event_furnace_ts", "furnace_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    furnace_id: Mapped[int] = mapped_column(ForeignKey("furnaces.id"))
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    kind: Mapped[str] = mapped_column(String(32))
    detail: Mapped[str] = mapped_column(String(255), default="")
    value: Mapped[str | None] = mapped_column(String(64))
    actor: Mapped[str | None] = mapped_column(String(64))


class Alarm(Base):
    """Fırın alarmı. `ended_at` boşsa alarm hâlâ açıktır."""

    __tablename__ = "alarms"
    __table_args__ = (Index("ix_alarm_furnace_open", "furnace_id", "ended_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    furnace_id: Mapped[int] = mapped_column(ForeignKey("furnaces.id"))
    code: Mapped[str] = mapped_column(String(48))
    severity: Mapped[str] = mapped_column(String(16), default="warning")  # info|warning|critical
    message: Mapped[str] = mapped_column(String(255), default="")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)
    acknowledged_by: Mapped[str | None] = mapped_column(String(64))
    notified: Mapped[bool] = mapped_column(Boolean, default=False)

    furnace: Mapped[Furnace] = relationship()


class ProductionCycle(Base):
    """Üretim çevrimi (şarj -> ergitme -> tutma -> tahliye)."""

    __tablename__ = "production_cycles"
    __table_args__ = (Index("ix_cycle_furnace_start", "furnace_id", "started_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    furnace_id: Mapped[int] = mapped_column(ForeignKey("furnaces.id"))
    cycle_no: Mapped[int] = mapped_column(Integer, default=1)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)
    charge_kg: Mapped[float | None] = mapped_column(Float)
    product: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(24), default="running")


class AuditLog(Base):
    """Kullanıcı işlemleri (hedef değişikliği, alarm onayı, kullanıcı ekleme...)."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(48))
    entity: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(Text)
