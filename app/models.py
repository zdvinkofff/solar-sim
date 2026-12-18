from sqlalchemy import Column, Integer, String, Float, DateTime, Numeric, Text
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import func
from decimal import Decimal
from datetime import datetime

class Base(DeclarativeBase):
    pass

class Telemetry(Base):
    __tablename__ = "telemetry"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    ac_power = Column(Numeric(10, 2))
    dc_power = Column(Numeric(10, 2))
    voltage_ac = Column(Numeric(10, 2))
    voltage_dc = Column(Numeric(10, 2))
    current_ac = Column(Numeric(10, 2))
    current_dc = Column(Numeric(10, 2))
    temperature = Column(Numeric(10, 2))
    energy_total = Column(Numeric(10, 2))
    pr_ratio = Column(Numeric(10, 2))

class FaultEvent(Base):
    __tablename__ = "fault_events"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    fault_type = Column(String(50))
    description = Column(Text)
    severity = Column(String(20))

class ModbusAuditLog(Base):
    __tablename__ = "modbus_audit_log"

    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    register_address = Column(Integer)
    old_value = Column(Numeric(10, 2))
    new_value = Column(Numeric(10, 2))
    status = Column(String(20))  # "ALLOWED" or "BLOCKED"
    initiator = Column(String(50))
