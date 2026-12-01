"""Sanal fırın (PLC simülatörü).

Gerçek PLC olmadan uçtan uca test için fiziksel olarak makul bir ısıl model
üretir: ısınma -> hedefte tutma -> tahliye -> bekleme döngüsü. Brülör, gaz
sayacı, enerji sayacı, durum ve alarmlar gerçek bir PLC gibi davranır.

Sahada bu sürücü yerine `modbus` veya `opcua` kullanılır; mesaj formatı aynıdır.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime

from ..config import SimulatorConfig
from ..models import ActiveAlarm, Measurement, Reading
from .base import PlcAdapter

PRESET_TARGETS = {"melting": 750.0, "homogenizing": 560.0}


class SimulatorPlc(PlcAdapter):
    def __init__(self, code: str, config: SimulatorConfig) -> None:
        self.code = code
        self.config = config
        self.connected = False
        self.quality = "good"
        self._rng = random.Random(config.seed)
        self._target = config.target_temperature or PRESET_TARGETS[config.preset]
        # Fırın çalışır durumda başlar (ilk ekranda gerçekçi değerler görünsün)
        self._phase = "heating"
        self._remaining = 90 * 60
        self._temp = max(config.ambient_temperature + 50, self._target - 60.0)
        self._burner = True
        self._gas_total = (
            config.initial_gas_m3
            if config.initial_gas_m3 is not None
            else self._rng.uniform(400, 900)
        )
        self._energy_total = self._gas_total * 9.7
        self._cycle_time = 0.0
        self._cycle_no = 0
        self._last: datetime | None = None
        self._fault_until = 0.0
        self._fault_cooldown = 0.0
        self._flow = 0.0

    # -- yaşam döngüsü ------------------------------------------------------
    async def connect(self) -> None:
        self.connected = True
        self._last = datetime.now(UTC)

    async def close(self) -> None:
        self.connected = False

    async def describe(self) -> dict:
        return {
            "driver": "simulator",
            "preset": self.config.preset,
            "target_temperature": self._target,
        }

    # -- model --------------------------------------------------------------
    def _step(self, dt: float) -> None:
        cfg = self.config
        self._cycle_time += dt
        self._remaining -= dt

        if self._phase == "idle":
            self._burner = False
            self._temp = max(cfg.ambient_temperature + 60, self._temp - cfg.cool_rate_c_per_min * dt / 60)
            if self._remaining <= 0:
                self._start_cycle()
        elif self._phase == "heating":
            near = max(self._target - self._temp, 0.0)
            self._burner = near > 0.8
            if self._burner:
                # Hedefe yaklaştıkça ısıtma yavaşlar (gerçek fırın davranışı)
                ramp = cfg.heat_rate_c_per_min * min(1.0, 0.25 + near / 40.0)
                self._temp += ramp * dt / 60
            else:
                self._temp -= cfg.cool_rate_c_per_min * 0.15 * dt / 60
            if self._temp >= self._target - 0.5:
                self._phase = "holding"
                self._remaining = cfg.hold_minutes * 60
        elif self._phase == "holding":
            self._burner = self._temp < self._target - 2.0
            drift = cfg.heat_rate_c_per_min * 0.45 if self._burner else -cfg.cool_rate_c_per_min * 0.35
            self._temp += drift * dt / 60
            if self._remaining <= 0:
                self._phase = "tapping"
                self._remaining = cfg.tap_minutes * 60
        else:  # tapping
            self._burner = False
            self._temp -= cfg.cool_rate_c_per_min * 1.2 * dt / 60
            if self._remaining <= 0:
                self._phase = "idle"
                self._remaining = cfg.idle_minutes * 60

        # Küçük ölçüm gürültüsü
        noise = self._rng.uniform(-0.6, 0.6)
        self._temp = max(cfg.ambient_temperature, self._temp + noise * (dt / 2 if dt > 0 else 0))

        flow = 0.0
        if self._burner:
            flow = (
                cfg.gas_flow_on_m3h
                if self._phase == "heating"
                else cfg.gas_flow_hold_m3h
            ) + self._rng.uniform(-0.6, 0.6)
        flow = max(flow, 0.0)
        self._flow = flow
        self._gas_total += flow * dt / 3600
        self._energy_total += flow * 9.7 * dt / 3600

        # Nadir sensör arızası: kalite "bad" ve alarm
        self._fault_cooldown = max(0.0, self._fault_cooldown - dt)
        if self._fault_cooldown <= 0 and self._rng.random() < 0.0008:
            self._fault_until = self._cycle_time + 20
            self._fault_cooldown = 3600
        self.quality = "bad" if self._cycle_time < self._fault_until else "good"

    def _start_cycle(self) -> None:
        self._cycle_no += 1
        self._phase = "heating"
        self._remaining = 90 * 60
        self._cycle_time = 0.0

    async def read(self) -> Reading:
        if not self.connected:
            raise RuntimeError("Simülatör bağlı değil")
        now = datetime.now(UTC)
        dt = 0.0 if self._last is None else (now - self._last).total_seconds()
        dt = min(max(dt, 0.0), 30.0)
        if self.config.fixed_step_seconds:
            dt = self.config.fixed_step_seconds
        self._last = now
        self._step(dt)

        status = {
            "heating": "heating",
            "holding": "holding",
            "tapping": "tapping",
            "idle": "idle",
        }[self._phase]

        alarms: list[ActiveAlarm] = []
        if self._temp > self._target + 15:
            alarms.append(
                ActiveAlarm(
                    code="OVER_TEMPERATURE",
                    severity="critical",
                    message=(
                        f"Fırın sıcaklığı hedefin {self._temp - self._target:.0f} °C üzerinde"
                    ),
                )
            )
        if self._phase == "tapping" and self._remaining < self.config.tap_minutes * 30:
            alarms.append(
                ActiveAlarm(
                    code="DOOR_OPEN",
                    severity="warning",
                    message="Tahliye kapağı açık",
                )
            )
        if self.quality == "bad":
            alarms.append(
                ActiveAlarm(
                    code="SENSOR_FAULT",
                    severity="warning",
                    message="Sıcaklık sensörü sinyali geçersiz",
                )
            )

        measurements = [
            Measurement("temperature", round(self._temp, 1), "°C"),
            Measurement("target_temperature", round(self._target, 1), "°C"),
            Measurement("burner", self._burner),
            Measurement("status", status),
            Measurement("gas_flow", round(self._flow, 1), "m³/h"),
            Measurement("gas_total_m3", round(self._gas_total, 2), "m³"),
            Measurement("energy_kwh", round(self._energy_total, 2), "kWh"),
            Measurement("cycle_time_s", round(self._cycle_time, 0), "s"),
            Measurement("setpoint_deviation", round(self._temp - self._target, 1), "°C"),
        ]
        return Reading(
            ts=now,
            measurements=measurements,
            alarms=alarms,
            quality=self.quality,
        )


def build_simulator(code: str, config: SimulatorConfig) -> PlcAdapter:
    return SimulatorPlc(code, config)
