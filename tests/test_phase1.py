import pytest
from sqlalchemy import select
from decimal import Decimal
from app.config import settings
from app.database import AsyncSessionLocal, engine
from app.models import Base, Telemetry, ModbusAuditLog

@pytest.fixture(scope="session", autouse=True)
async def setup_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

async def test_config_defaults():
    assert settings.station_name == "Voronezh"
    assert settings.modbus_write_enabled is False
    assert settings.dc_power_kw == 110.0
    assert settings.polling_step_sec == 5

async def test_db_persistence():
    async with AsyncSessionLocal() as session:
        telemetry = Telemetry(
            ac_power=Decimal("95.50"),
            dc_power=Decimal("105.00"),
            voltage_ac=Decimal("230.00"),
            voltage_dc=Decimal("600.00"),
            current_ac=Decimal("41.30"),
            current_dc=Decimal("175.00"),
            temperature=Decimal("25.50"),
            energy_total=Decimal("1200.45"),
            pr_ratio=Decimal("0.92")
        )
        session.add(telemetry)
        await session.commit()
        
        stmt = select(Telemetry).where(Telemetry.ac_power == Decimal("95.50"))
        result = await session.execute(stmt)
        record = result.scalar_one()
        assert record.id is not None
        assert record.ac_power == Decimal("95.50")

async def test_audit_log_insertion():
    async with AsyncSessionLocal() as session:
        audit = ModbusAuditLog(
            register_address=41002,
            old_value=Decimal("100.0"),
            new_value=Decimal("50.0"),
            status="BLOCKED",
            initiator="test_user"
        )
        session.add(audit)
        await session.commit()
        
        stmt = select(ModbusAuditLog).where(ModbusAuditLog.register_address == 41002)
        result = await session.execute(stmt)
        record = result.scalar_one()
        assert record.status == "BLOCKED"
        assert record.new_value == Decimal("50.0")
