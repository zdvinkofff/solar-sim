from datetime import datetime
from decimal import Decimal
from typing import Dict, Any, Optional
import pandas as pd
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .weather import WeatherProvider
from .pv_engine import PVPhysicsEngine
from .fault_injector import FaultInjector
from .modbus_server import ModbusServerEmulator
from .modbus_poller import ModbusPoller
from .analytics import AnalyticsEngine
from .models import Telemetry, FaultEvent

class SimulationOrchestrator:
    def __init__(
        self,
        physics_engine: Optional[PVPhysicsEngine] = None,
        fault_injector: Optional[FaultInjector] = None,
        modbus_server: Optional[ModbusServerEmulator] = None,
        modbus_poller: Optional[ModbusPoller] = None,
    ):
        self.physics_engine = physics_engine or PVPhysicsEngine()
        self.fault_injector = fault_injector or FaultInjector(mode="none", factor=0.0)
        self.modbus_server = modbus_server or ModbusServerEmulator()
        self.modbus_poller = modbus_poller or ModbusPoller()
        self.total_yield_kwh = 0.0

    async def run_realtime_step(
        self,
        timestamp: datetime,
        db_session: AsyncSession,
        csv_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        weather = await WeatherProvider.get_weather_data(
            lat=settings.latitude,
            lon=settings.longitude,
            timestamp=timestamp,
            csv_path=csv_path,
        )
        ref = self.physics_engine.calculate_generation(timestamp, weather)
        faulty = self.fault_injector.apply(ref["dc_power"], ref["ac_power"])

        step_hours = settings.polling_step_sec / 3600.0
        self.total_yield_kwh += faulty["ac_power"] * step_hours
        status_code = 3 if faulty.get("comm_error") else (2 if self.fault_injector.mode != "none" else 1)

        telemetry_payload = {
            "ac_power": faulty["ac_power"],
            "dc_power": faulty["dc_power"],
            "dc_voltage": 600.0 if faulty["dc_power"] > 0 else 0.0,
            "dc_current": round(faulty["dc_power"] * 1000.0 / 600.0, 2) if faulty["dc_power"] > 0 else 0.0,
            "ac_voltage": 230.0,
            "grid_frequency": 50.0,
            "inverter_temp": round(ref["cell_temp"] + (15.0 if self.fault_injector.mode == "overheat" else 5.0), 2),
            "daily_yield": round(self.total_yield_kwh, 3),
            "total_yield": round(self.total_yield_kwh, 3),
            "status": status_code,
        }
        await self.modbus_server.update_registers_async(telemetry_payload)

        net_data = await self.modbus_poller.read_telemetry()
        pr = (net_data["ac_power"] / ref["ac_power"]) if ref["ac_power"] > 0 else 1.0

        record = Telemetry(
            timestamp=timestamp,
            ac_power=Decimal(str(round(net_data["ac_power"], 2))),
            dc_power=Decimal(str(round(net_data["dc_power"], 2))),
            voltage_ac=Decimal(str(round(net_data["ac_voltage"], 2))),
            voltage_dc=Decimal(str(round(net_data["dc_voltage"], 2))),
            current_ac=Decimal(str(round(net_data["ac_power"] * 1000.0 / 230.0, 2))),
            current_dc=Decimal(str(round(net_data["dc_current"], 2))),
            temperature=Decimal(str(round(net_data["inverter_temp"], 2))),
            energy_total=Decimal(str(round(net_data["total_yield"], 2))),
            pr_ratio=Decimal(str(round(pr, 4))),
        )
        db_session.add(record)

        if self.fault_injector.mode != "none":
            db_session.add(
                FaultEvent(
                    timestamp=timestamp,
                    fault_type=self.fault_injector.mode,
                    description=f"Fault active: {self.fault_injector.mode} (factor={self.fault_injector.factor})",
                    severity="WARNING" if status_code == 2 else "CRITICAL",
                )
            )
        await db_session.commit()

        return {
            "timestamp": timestamp.isoformat(),
            "weather_source": weather.get("source", "unknown"),
            "reference_ac_power": round(ref["ac_power"], 3),
            "actual_ac_power": net_data["ac_power"],
            "clipping_loss": round(ref["clipping_loss"], 3),
            "status": net_data["status"],
        }

    async def run_backtest(
        self,
        start_date: datetime,
        end_date: datetime,
        installed_dc_power: Optional[float] = None,
    ) -> Dict[str, Any]:
        dc_cap = installed_dc_power or settings.dc_power_kw
        s_ts = pd.Timestamp(start_date).tz_convert("UTC").tz_localize(None) if pd.Timestamp(start_date).tzinfo else pd.Timestamp(start_date); e_ts = pd.Timestamp(end_date).tz_convert("UTC").tz_localize(None) if pd.Timestamp(end_date).tzinfo else pd.Timestamp(end_date); times = pd.date_range(start=s_ts, end=e_ts, freq="h", tz="UTC")
        cs_df = self.physics_engine.loc.get_clearsky(times)
        weather_df = pd.DataFrame({
            "temp": 22.0,
            "wind_speed": 3.5,
            "ghi": cs_df["ghi"].values,
            "dni": cs_df["dni"].values,
            "dhi": cs_df["dhi"].values,
        })
        gen_df = self.physics_engine.calculate_generation(times, weather_df)

        actual_ac, actual_dc, statuses = [], [], []
        for _, row in gen_df.iterrows():
            faulty = self.fault_injector.apply(float(row["dc_power"]), float(row["ac_power"]))
            actual_dc.append(faulty["dc_power"])
            actual_ac.append(faulty["ac_power"])
            statuses.append(3 if faulty.get("comm_error") else (2 if self.fault_injector.mode != "none" else 1))

        sim_df = pd.DataFrame({
            "timestamp": gen_df["timestamp"],
            "poa_irradiance": gen_df["poa_irradiance"],
            "dc_power": actual_dc,
            "ac_power": actual_ac,
            "reference_ac_power": gen_df["ac_power"],
            "clipping_loss": gen_df["clipping_loss"],
            "status": statuses,
        })
        kpis = AnalyticsEngine.calculate_kpis(sim_df, dc_cap)
        return {"kpis": kpis, "records": sim_df.to_dict(orient="records")}
