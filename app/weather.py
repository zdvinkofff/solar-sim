import logging
from datetime import datetime
from typing import Dict, Optional
import httpx
import pandas as pd
from pvlib.location import Location

logger = logging.getLogger(__name__)

class WeatherProvider:
    @staticmethod
    async def get_weather_data(
        lat: float,
        lon: float,
        timestamp: datetime,
        csv_path: Optional[str] = None,
    ) -> Dict[str, float]:
        ts_utc = pd.Timestamp(timestamp)
        if ts_utc.tzinfo is None:
            ts_utc = ts_utc.tz_localize("UTC")

        # Tier 2: Local CSV (if explicitly passed)
        if csv_path:
            try:
                df = pd.read_csv(csv_path)
                row = df[df["timestamp"] == timestamp.isoformat()]
                if not row.empty:
                    return {
                        "temp": float(row["temp"].iloc[0]),
                        "wind_speed": float(row["wind_speed"].iloc[0]),
                        "ghi": float(row["ghi"].iloc[0]),
                        "dni": float(row["dni"].iloc[0]),
                        "dhi": float(row["dhi"].iloc[0]),
                        "source": "csv",
                    }
            except Exception as e:
                logger.warning(f"Tier 2 (CSV) failed: {e}")

        # Tier 1: Open-Meteo API (match exact UTC hour if in forecast window)
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                url = "https://open-meteo.com"
                params = {
                    "latitude": lat,
                    "longitude": lon,
                    "hourly": ["temperature_2m", "wind_speed_10m", "shortwave_radiation", "direct_normal_irradiance", "diffuse_radiation"],
                    "timezone": "UTC",
                }
                response = await client.get(url, params=params)
                response.raise_for_status()
                hourly = response.json()["hourly"]
                target_iso = ts_utc.strftime("%Y-%m-%dT%H:00")
                if target_iso in hourly["time"]:
                    idx = hourly["time"].index(target_iso)
                    return {
                        "temp": float(hourly["temperature_2m"][idx]),
                        "wind_speed": float(hourly["wind_speed_10m"][idx]),
                        "ghi": float(hourly["shortwave_radiation"][idx] or 0.0),
                        "dni": float(hourly["direct_normal_irradiance"][idx] or 0.0),
                        "dhi": float(hourly["diffuse_radiation"][idx] or 0.0),
                        "source": "open-meteo",
                    }
        except Exception as e:
            logger.warning(f"Tier 1 (API) unavailable: {e}. Falling back to pvlib Clearsky.")

        # Tier 3: pvlib Clearsky (exact solar physics for requested timestamp)
        loc = Location(lat, lon, tz="UTC")
        times = pd.DatetimeIndex([ts_utc])
        df_cs = loc.get_clearsky(times)
        return {
            "temp": 22.0,
            "wind_speed": 3.0,
            "ghi": float(df_cs["ghi"].iloc[0]),
            "dni": float(df_cs["dni"].iloc[0]),
            "dhi": float(df_cs["dhi"].iloc[0]),
            "source": "clearsky",
        }
