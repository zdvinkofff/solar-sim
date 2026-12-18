import logging
from decimal import Decimal
from typing import Dict, Any, Optional
from pymodbus.client import AsyncModbusTcpClient
from sqlalchemy.ext.asyncio import AsyncSession
from .config import settings
from .models import ModbusAuditLog
from .modbus_server import registers_to_float

logger = logging.getLogger(__name__)

class ModbusPoller:
    def __init__(self, host: Optional[str] = None, port: Optional[int] = None, unit_id: Optional[int] = None):
        self.host = host or settings.modbus_host
        self.port = port or settings.modbus_port
        self.unit_id = unit_id or settings.modbus_unit_id

    async def read_telemetry(self) -> Dict[str, Any]:
        client = AsyncModbusTcpClient(self.host, port=self.port, timeout=3.0)
        try:
            connected = await client.connect()
            if not connected:
                raise ConnectionError(f"Failed to connect to Modbus TCP {self.host}:{self.port}")
            response = await client.read_input_registers(address=0, count=19, device_id=self.unit_id)
            if response.isError():
                raise RuntimeError(f"Modbus read error: {response}")
            raw = response.registers
            return {
                "ac_power": round(registers_to_float(raw[0:2]), 3),
                "dc_power": round(registers_to_float(raw[2:4]), 3),
                "dc_voltage": round(registers_to_float(raw[4:6]), 3),
                "dc_current": round(registers_to_float(raw[6:8]), 3),
                "ac_voltage": round(registers_to_float(raw[8:10]), 3),
                "grid_frequency": round(registers_to_float(raw[10:12]), 3),
                "inverter_temp": round(registers_to_float(raw[12:14]), 3),
                "daily_yield": round(registers_to_float(raw[14:16]), 3),
                "total_yield": round(registers_to_float(raw[16:18]), 3),
                "status": int(raw[18]),
            }
        finally:
            client.close()

    async def write_control_register(
        self,
        address: int,
        value: int,
        initiator: str,
        db_session: AsyncSession,
    ) -> str:
        # Map logical 41001/41002 to 0-based offset 100/101
        if address not in (41001, 41002):
            raise ValueError(f"Write forbidden for non-control register {address}")
        offset = 100 if address == 41001 else 101

        if not settings.modbus_write_enabled:
            audit = ModbusAuditLog(
                register_address=address,
                old_value=None,
                new_value=Decimal(str(value)),
                status="BLOCKED",
                initiator=initiator,
            )
            db_session.add(audit)
            await db_session.commit()
            raise PermissionError(f"Safe Write Guard: write to {address} BLOCKED (MODBUS_WRITE_ENABLED=false)")

        if address == 41001 and value not in (0, 1):
            raise ValueError("Register 41001 (Start/Stop) accepts only 0 or 1")
        if address == 41002 and not (0 <= value <= 100):
            raise ValueError("Register 41002 (Curtailment) accepts only 0..100")

        client = AsyncModbusTcpClient(self.host, port=self.port, timeout=3.0)
        try:
            connected = await client.connect()
            if not connected:
                raise ConnectionError(f"Failed to connect to Modbus TCP {self.host}:{self.port}")
            cur = await client.read_holding_registers(address=offset, count=1, device_id=self.unit_id)
            old_val = Decimal(str(cur.registers[0])) if not cur.isError() else None

            res = await client.write_register(address=offset, value=int(value), device_id=self.unit_id)
            if res.isError():
                raise RuntimeError(f"Modbus write failed: {res}")

            audit = ModbusAuditLog(
                register_address=address,
                old_value=old_val,
                new_value=Decimal(str(value)),
                status="ALLOWED",
                initiator=initiator,
            )
            db_session.add(audit)
            await db_session.commit()
            return "ALLOWED"
        finally:
            client.close()
