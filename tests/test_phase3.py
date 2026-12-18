import asyncio
import pytest
from sqlalchemy import select
from app.modbus_server import ModbusServerEmulator
from app.modbus_poller import ModbusPoller
from app.database import AsyncSessionLocal
from app.models import ModbusAuditLog
from app.config import settings

async def test_modbus_end_to_end_and_safe_write_guard():
    port = 15025
    emulator = ModbusServerEmulator(host="127.0.0.1", port=port)
    emulator.update_registers({
        "ac_power": 84.5,
        "dc_power": 88.2,
        "dc_voltage": 610.0,
        "dc_current": 144.6,
        "ac_voltage": 230.5,
        "grid_frequency": 50.01,
        "inverter_temp": 42.3,
        "daily_yield": 312.4,
        "total_yield": 15420.8,
        "status": 1,
    })

    server_task = asyncio.create_task(emulator.start())
    await asyncio.sleep(0.3)

    poller = ModbusPoller(host="127.0.0.1", port=port, unit_id=1)
    try:
        # 1. Read telemetry over real TCP/IP Modbus
        data = await poller.read_telemetry()
        assert abs(data["ac_power"] - 84.5) < 0.01
        assert abs(data["dc_power"] - 88.2) < 0.01
        assert abs(data["inverter_temp"] - 42.3) < 0.01
        assert data["status"] == 1

        # 2. Safe Write Guard: BLOCKED by default
        settings.modbus_write_enabled = False
        async with AsyncSessionLocal() as session:
            with pytest.raises(PermissionError):
                await poller.write_control_register(41002, 50, "operator_1", session)

            stmt = select(ModbusAuditLog).where(
                ModbusAuditLog.register_address == 41002,
                ModbusAuditLog.status == "BLOCKED",
            )
            res = await session.execute(stmt)
            assert res.scalars().first() is not None

        # 3. Safe Write Guard: ALLOWED when enabled
        settings.modbus_write_enabled = True
        async with AsyncSessionLocal() as session:
            status = await poller.write_control_register(41002, 65, "operator_1", session)
            assert status == "ALLOWED"
            assert (await emulator.get_control_state_async())["curtailment_pct"] == 65
    finally:
        settings.modbus_write_enabled = False
        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass
