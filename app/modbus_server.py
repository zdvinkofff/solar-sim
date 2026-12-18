import struct
import logging
from typing import Dict, Any, Optional
from pymodbus.simulator import SimData, SimDevice, DataType
from pymodbus.server import ModbusTcpServer
from pymodbus.client import AsyncModbusTcpClient
from .config import settings

logger = logging.getLogger(__name__)

def float_to_registers(value: float) -> list[int]:
    packed = struct.pack(">f", float(value))
    high, low = struct.unpack(">HH", packed)
    return [high, low]

def registers_to_float(regs: list[int]) -> float:
    packed = struct.pack(">HH", int(regs[0]) & 0xFFFF, int(regs[1]) & 0xFFFF)
    return float(struct.unpack(">f", packed)[0])

class ModbusServerEmulator:
    def __init__(self, host: str = "0.0.0.0", port: int | None = None):
        self.host = host
        self.port = port or settings.modbus_port
        self.ir_sim = SimData(0, values=[0] * 50, datatype=DataType.REGISTERS)
        self.hr_sim = SimData(100, values=[1, 100], datatype=DataType.REGISTERS)
        self.device = SimDevice(
            id=settings.modbus_unit_id,
            simdata=(
                [SimData(0, values=[False], datatype=DataType.BITS)],
                [SimData(0, values=[False], datatype=DataType.BITS)],
                [self.hr_sim],
                [self.ir_sim],
            ),
        )
        self.server: Optional[ModbusTcpServer] = None

    def _build_ir_registers(self, telemetry: Dict[str, Any]) -> list[int]:
        regs: list[int] = []
        regs.extend(float_to_registers(telemetry.get("ac_power", 0.0)))
        regs.extend(float_to_registers(telemetry.get("dc_power", 0.0)))
        regs.extend(float_to_registers(telemetry.get("dc_voltage", 600.0)))
        regs.extend(float_to_registers(telemetry.get("dc_current", 0.0)))
        regs.extend(float_to_registers(telemetry.get("ac_voltage", 230.0)))
        regs.extend(float_to_registers(telemetry.get("grid_frequency", 50.0)))
        regs.extend(float_to_registers(telemetry.get("inverter_temp", 25.0)))
        regs.extend(float_to_registers(telemetry.get("daily_yield", 0.0)))
        regs.extend(float_to_registers(telemetry.get("total_yield", 0.0)))
        regs.append(int(telemetry.get("status", 1)))
        return [int(v) for v in regs]

    def update_registers(self, telemetry: Dict[str, Any]) -> None:
        regs = self._build_ir_registers(telemetry)
        for i, val in enumerate(regs):
            self.ir_sim.values[i] = val

    async def update_registers_async(self, telemetry: Dict[str, Any]) -> None:
        regs = self._build_ir_registers(telemetry)
        for i, val in enumerate(regs):
            self.ir_sim.values[i] = val
        if self.server is not None and hasattr(self.server, "context"):
            await self.server.context.async_setValues(
                device_id=settings.modbus_unit_id,
                func_code=4,
                address=0,
                values=regs,
            )

    async def get_control_state_async(self) -> Dict[str, int]:
        client = AsyncModbusTcpClient("127.0.0.1", port=self.port, timeout=2.0)
        try:
            if await client.connect():
                res = await client.read_holding_registers(address=100, count=2, device_id=settings.modbus_unit_id)
                if not res.isError():
                    return {"start_stop": int(res.registers[0]), "curtailment_pct": int(res.registers[1])}
        finally:
            client.close()
        return {"start_stop": int(self.hr_sim.values[0]), "curtailment_pct": int(self.hr_sim.values[1])}

    async def start(self) -> None:
        self.server = ModbusTcpServer(context=[self.device], address=(self.host, self.port))
        await self.server.serve_forever()
