from datetime import datetime
from typing import Union, Dict, Any
import pandas as pd
import numpy as np
from pvlib.location import Location
from pvlib import irradiance, temperature, pvsystem
from .config import settings

class PVPhysicsEngine:
    def __init__(self):
        self.loc = Location(settings.latitude, settings.longitude, tz="UTC")
        self.tilt = settings.tilt_deg
        self.azimuth = settings.azimuth_deg
        self.dc_capacity_kw = settings.dc_power_kw
        self.ac_limit = settings.ac_power_kw
        self.efficiency = 0.98
        self.gamma_pdc = -0.0035

    def calculate_generation(
        self,
        timestamps: Union[datetime, pd.Series, pd.DatetimeIndex],
        weather_data: Union[Dict[str, float], pd.DataFrame],
    ) -> Union[Dict[str, Any], pd.DataFrame]:
        is_single = isinstance(timestamps, datetime)
        if is_single:
            ts = pd.Timestamp(timestamps)
            if ts.tzinfo is None:
                ts = ts.tz_localize("UTC")
            times = pd.DatetimeIndex([ts])
            w_df = pd.DataFrame([weather_data], index=times)
        else:
            times = pd.DatetimeIndex(timestamps)
            if times.tzinfo is None:
                times = times.tz_localize("UTC")
            w_df = weather_data.copy()
            w_df.index = times

        solpos = self.loc.get_solarposition(times)
        poa = irradiance.get_total_irradiance(
            surface_tilt=self.tilt,
            surface_azimuth=self.azimuth,
            solar_zenith=solpos["apparent_zenith"],
            solar_azimuth=solpos["azimuth"],
            dni=w_df["dni"],
            ghi=w_df["ghi"],
            dhi=w_df["dhi"],
        )
        poa_global = poa["poa_global"].fillna(0.0).clip(lower=0.0)

        temp_cell = temperature.sapm_cell(
            poa_global=poa_global,
            temp_air=w_df["temp"],
            wind_speed=w_df["wind_speed"],
            a=-3.56,
            b=-0.075,
            deltaT=3,
        )

        dc_power = pvsystem.pvwatts_dc(
            effective_irradiance=poa_global,
            temp_cell=temp_cell,
            pdc0=self.dc_capacity_kw,
            gamma_pdc=self.gamma_pdc,
        ).fillna(0.0).clip(lower=0.0)

        # Zero out night generation when sun is below horizon
        dc_power = dc_power.where(solpos["apparent_elevation"] > 0, 0.0)

        raw_ac = dc_power * self.efficiency
        ac_power = raw_ac.clip(upper=self.ac_limit)
        clipping_loss = (raw_ac - ac_power).clip(lower=0.0)

        if is_single:
            return {
                "timestamp": timestamps,
                "poa_irradiance": float(poa_global.iloc[0]),
                "cell_temp": float(temp_cell.iloc[0]),
                "dc_power": float(dc_power.iloc[0]),
                "ac_power": float(ac_power.iloc[0]),
                "clipping_loss": float(clipping_loss.iloc[0]),
            }

        return pd.DataFrame({
            "timestamp": times,
            "poa_irradiance": poa_global.values,
            "cell_temp": temp_cell.values,
            "dc_power": dc_power.values,
            "ac_power": ac_power.values,
            "clipping_loss": clipping_loss.values,
        })
