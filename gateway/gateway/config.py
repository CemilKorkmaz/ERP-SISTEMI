"""Gateway yapılandırması (YAML + ortam değişkeni override)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, model_validator


class MqttConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 1883
    username: str | None = None
    password: str | None = None
    client_id: str | None = None
    topic_prefix: str = "erp/v1"
    qos: int = Field(default=1, ge=0, le=2)
    keepalive: int = 45
    tls: bool = False
    ca_cert: str | None = None
    insecure_skip_verify: bool = False


class CloudConfig(BaseModel):
    mqtt: MqttConfig = MqttConfig()
    publish_interval_s: float = 5.0
    batch_size: int = Field(default=120, ge=1, le=2000)
    status_interval_s: float = 30.0


class BufferConfig(BaseModel):
    path: str = "data/spool.sqlite3"
    max_samples: int = 500_000
    keep_sent_hours: int = 48


class PlcConfig(BaseModel):
    poll_interval_s: float = Field(default=2.0, ge=0.2)
    reconnect_delay_s: float = 5.0
    timeout_s: float = 5.0
    max_consecutive_errors: int = 10


class SimulatorConfig(BaseModel):
    preset: Literal["melting", "homogenizing"] = "melting"
    seed: int | None = None
    target_temperature: float | None = None
    ambient_temperature: float = 25.0
    heat_rate_c_per_min: float = 6.5
    cool_rate_c_per_min: float = 3.0
    hold_minutes: float = 25.0
    tap_minutes: float = 6.0
    idle_minutes: float = 3.0
    gas_flow_on_m3h: float = 12.5
    gas_flow_hold_m3h: float = 7.5
    # Test/benzetim hızlandırma: verilirse her okumada sabit zaman adımı kullanılır.
    fixed_step_seconds: float | None = None
    # Sayaç sürekliliği (gerçek PLC sayaçları sıfırlanmaz)
    initial_gas_m3: float | None = None


class RegisterConfig(BaseModel):
    address: int
    type: Literal["uint16", "int16", "uint32", "int32", "float32"] = "uint16"
    scale: float = 1.0
    offset: float = 0.0
    unit: str | None = None
    bool_from: str | None = None  # "nonzero" | None


class ModbusConfig(BaseModel):
    host: str
    port: int = 502
    unit: int = 1
    byte_order: Literal["big", "little"] = "big"
    registers: dict[str, RegisterConfig] = Field(default_factory=dict)


class OpcUaConfig(BaseModel):
    endpoint: str
    username: str | None = None
    password: str | None = None
    security: Literal["none", "basic256sha256"] = "none"
    nodes: dict[str, str] = Field(default_factory=dict)  # tag -> NodeId ("ns=2;s=...")
    units: dict[str, str] = Field(default_factory=dict)


class FurnaceConfig(BaseModel):
    code: str
    name: str = ""
    driver: Literal["simulator", "modbus", "opcua"] = "simulator"
    simulator: SimulatorConfig = SimulatorConfig()
    modbus: ModbusConfig | None = None
    opcua: OpcUaConfig | None = None

    @model_validator(mode="after")
    def _check_driver(self) -> FurnaceConfig:
        if self.driver == "modbus" and self.modbus is None:
            raise ValueError(f"{self.code}: driver=modbus için 'modbus' bloğu gerekli")
        if self.driver == "opcua" and self.opcua is None:
            raise ValueError(f"{self.code}: driver=opcua için 'opcua' bloğu gerekli")
        return self


class DemoConfig(BaseModel):
    """Sahada demo/saha testi için: periyodik ağ kesintisi simülasyonu."""

    outage_enabled: bool = False
    outage_every_s: float = 180.0
    outage_duration_s: float = 45.0


class GatewayConfig(BaseModel):
    id: str = "gw-fabrika-1"
    factory: str = "istanbul-1"
    name: str = "Fabrika Bilgisayarı"
    version: str = "1.0.0"
    log_level: str = "INFO"
    cloud: CloudConfig = CloudConfig()
    buffer: BufferConfig = BufferConfig()
    plc: PlcConfig = PlcConfig()
    furnaces: list[FurnaceConfig] = Field(default_factory=list)
    demo: DemoConfig = DemoConfig()
    status_file: str = "data/status.json"

    def resolve_paths(self, base_dir: Path) -> None:
        self.buffer.path = str((Path(self.buffer.path)).expanduser())
        if not Path(self.buffer.path).is_absolute():
            self.buffer.path = str(base_dir / self.buffer.path)
        if not Path(self.status_file).is_absolute():
            self.status_file = str(base_dir / self.status_file)


def load_config(path: str | Path) -> GatewayConfig:
    """YAML dosyasını okur; MQTT_* ve benzeri ortam değişkenleri üzerine yazar.

    Öncelik: ortam değişkeni > YAML > varsayılan.
    """
    config_path = Path(path)
    raw: dict[str, Any] = {}
    if config_path.exists():
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    config = GatewayConfig.model_validate(raw)

    env = os.environ
    if "GATEWAY_ID" in env:
        config.id = env["GATEWAY_ID"]
    if "FACTORY_CODE" in env:
        config.factory = env["FACTORY_CODE"]
    if "MQTT_HOST" in env:
        config.cloud.mqtt.host = env["MQTT_HOST"]
    if "MQTT_PORT" in env:
        config.cloud.mqtt.port = int(env["MQTT_PORT"])
    if "MQTT_USERNAME" in env:
        config.cloud.mqtt.username = env["MQTT_USERNAME"] or None
    if "MQTT_PASSWORD" in env:
        config.cloud.mqtt.password = env["MQTT_PASSWORD"] or None
    if env.get("MQTT_TLS"):
        config.cloud.mqtt.tls = env["MQTT_TLS"].lower() in {"1", "true", "yes"}
    if "MQTT_CA_CERT" in env:
        config.cloud.mqtt.ca_cert = env["MQTT_CA_CERT"] or None
    if "LOG_LEVEL" in env:
        config.log_level = env["LOG_LEVEL"]

    config.resolve_paths(config_path.parent if config_path.exists() else Path.cwd())
    return config
