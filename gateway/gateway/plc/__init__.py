"""PLC sürücü fabrikası."""

from __future__ import annotations

from ..config import FurnaceConfig
from .base import PlcAdapter, PlcError
from .modbus import ModbusPlc
from .opcua import OpcUaPlc
from .simulator import SimulatorPlc

__all__ = ["ModbusPlc", "OpcUaPlc", "PlcAdapter", "PlcError", "SimulatorPlc", "build_adapter"]


def build_adapter(furnace: FurnaceConfig, timeout: float = 5.0) -> PlcAdapter:
    if furnace.driver == "simulator":
        return SimulatorPlc(furnace.code, furnace.simulator)
    if furnace.driver == "modbus":
        assert furnace.modbus is not None
        return ModbusPlc(furnace.code, furnace.modbus, timeout)
    if furnace.driver == "opcua":
        assert furnace.opcua is not None
        return OpcUaPlc(furnace.code, furnace.opcua, timeout)
    raise PlcError(f"Bilinmeyen sürücü: {furnace.driver}")
