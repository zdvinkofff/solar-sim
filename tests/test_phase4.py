import asyncio
from datetime import datetime, timezone
from unittest.mock import patch
from sqlalchemy import select
from app.orchestrator import SimulationOrchestrator
from app.fault_injector import FaultInjector
from app.modbus_server import ModbusServerEmulator
from app.modbus_poller import ModbusPoller
from app.database import AsyncSessionLocal
from app.models import Telemetry, FaultEvent

async def test_backtest_month_kpis():
    orch = SimulationOrchestrator()
    start = datetime(2023, 6, 1, 0, 0, tzinfo=timezone.utc)
    end = datetime(2023, 6, 30, 23, 0, tzinfo=timezone.utc)
    res = await orch.run_backtest(start, end)
    kpis = res["kpis"]
    assert kpis["total_actual_yield_kwh"] > 0
    assert kpis["performance_ratio_pct"] > 90.0
    assert kpis["specific_yield_kwh_kwp"] > 0
    assert kpis["capacity_factor_pct"] > 0
    assert kpis["co2_avoided_kg"] > 0
    assert "2023-06" in kpis["monthly_stats"]

async def test_realtime_closed_loop_with_fault_and_db():
    port = 15026
    emulator = ModbusServerEmulator(host="127.0.0.1", port=port)
    poller = ModbusPoller(host="127.0.0.1", port=port, unit_id=1)
    fault = FaultInjector(mode="shading", factor=0.4)
    orch = SimulationOrchestrator(
        fault_injector=fault,
        modbus_server=emulator,
        modbus_poller=poller,
    )

    server_task = asyncio.create_task(emulator.start())
    await asyncio.sleep(0.3)
    try:
        with patch("httpx.AsyncClient.get", side_effect=Exception("Offline")):
            ts = datetime(2023, 6, 21, 10, 0, tzinfo=timezone.utc)
            async with AsyncSessionLocal() as session:
                step_res = await orch.run_realtime_step(ts, session)
                assert step_res["weather_source"] == "clearsky"
                assert step_res["reference_ac_power"] > 0
                assert step_res["actual_ac_power"] < step_res["reference_ac_power"]

                t_rows = (await session.execute(select(Telemetry))).scalars().all()
                f_rows = (await session.execute(select(FaultEvent))).scalars().all()
                assert len(t_rows) >= 1
                assert any(f.fault_type == "shading" for f in f_rows)
    finally:
        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass
