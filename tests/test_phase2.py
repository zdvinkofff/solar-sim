from datetime import datetime
from unittest.mock import patch
import pandas as pd
from app.weather import WeatherProvider
from app.pv_engine import PVPhysicsEngine

async def test_weather_provider_fallback():
    with patch("httpx.AsyncClient.get") as mock_get:
        mock_get.side_effect = Exception("API Down")
        ts = datetime(2023, 6, 21, 10, 0, 0)
        data = await WeatherProvider.get_weather_data(
            lat=51.6720,
            lon=39.1843,
            timestamp=ts,
            csv_path=None,
        )
        assert data["source"] == "clearsky"
        assert data["ghi"] > 0

def test_pv_engine_physics():
    engine = PVPhysicsEngine()
    ts_noon = datetime(2023, 6, 21, 10, 0, 0)
    weather_noon = {"temp": 25.0, "wind_speed": 3.0, "ghi": 1050.0, "dni": 950.0, "dhi": 100.0}
    res_noon = engine.calculate_generation(ts_noon, weather_noon)
    assert res_noon["dc_power"] > 0
    assert res_noon["ac_power"] <= engine.ac_limit

    ts_night = datetime(2023, 12, 21, 0, 0, 0)
    weather_night = {"temp": -10.0, "wind_speed": 2.0, "ghi": 0.0, "dni": 0.0, "dhi": 0.0}
    res_night = engine.calculate_generation(ts_night, weather_night)
    assert res_night["dc_power"] == 0.0
    assert res_night["ac_power"] == 0.0

def test_pv_engine_dataframe_backtest():
    engine = PVPhysicsEngine()
    timestamps = pd.date_range("2023-06-21 08:00", periods=3, freq="h")
    weather_df = pd.DataFrame({
        "temp": [20.0, 22.0, 24.0],
        "wind_speed": [5.0, 5.0, 5.0],
        "ghi": [800.0, 900.0, 1000.0],
        "dni": [700.0, 800.0, 900.0],
        "dhi": [100.0, 100.0, 100.0],
    })
    res = engine.calculate_generation(timestamps, weather_df)
    assert isinstance(res, pd.DataFrame)
    assert len(res) == 3
    assert "ac_power" in res.columns
    assert "clipping_loss" in res.columns
