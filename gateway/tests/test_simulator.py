"""Sanal fırın modeli testleri."""

from __future__ import annotations

import asyncio

import pytest

from gateway.config import SimulatorConfig
from gateway.plc.simulator import SimulatorPlc


def test_ilk_okuma_tum_etiketleri_icerir():
    plc = SimulatorPlc("ergitme-01", SimulatorConfig(preset="melting", seed=1, target_temperature=750))

    async def scenario():
        await plc.connect()
        return await plc.read()

    reading = asyncio.run(scenario())
    tags = {m.tag for m in reading.measurements}
    assert {"temperature", "target_temperature", "burner", "status", "gas_flow"} <= tags
    temperatures = {m.tag: m.value for m in reading.measurements}
    assert 0 < temperatures["temperature"] < 1200
    assert temperatures["status"] in {"heating", "holding", "tapping", "idle"}


@pytest.mark.asyncio
async def test_hedef_sicakliga_yaklasir():
    cfg = SimulatorConfig(
        preset="melting",
        seed=7,
        target_temperature=750,
        fixed_step_seconds=30,  # hızlandırılmış test zamanı
        hold_minutes=30,
        tap_minutes=5,
        idle_minutes=1,
    )
    plc = SimulatorPlc("ergitme-01", cfg)
    await plc.connect()
    values = []
    for _ in range(120):
        reading = await plc.read()
        values.append({m.tag: m.value for m in reading.measurements}["temperature"])
        await asyncio.sleep(0)
    assert max(values) > values[0] + 20
    assert max(values) <= 800


@pytest.mark.asyncio
async def test_gaz_sayaci_artar():
    plc = SimulatorPlc("ergitme-01", SimulatorConfig(preset="melting", seed=3))
    await plc.connect()
    first = {m.tag: m.value for m in (await plc.read()).measurements}["gas_total_m3"]
    for _ in range(5):
        await plc.read()
    last = {m.tag: m.value for m in (await plc.read()).measurements}["gas_total_m3"]
    assert last >= first
