from pydantic_settings import BaseSettings
from typing import Literal

class Settings(BaseSettings):
    # Station Parameters
    station_name: str = "Voronezh"
    latitude: float = 51.6720
    longitude: float = 39.1843
    dc_power_kw: float = 110.0
    ac_power_kw: float = 100.0
    tilt_deg: float = 35.0
    azimuth_deg: float = 180.0

    # Modbus TCP Settings
    modbus_host: str = "127.0.0.1"
    modbus_port: int = 5020
    modbus_unit_id: int = 1
    
    # Security
    modbus_write_enabled: bool = False

    # Operation Mode
    time_mode: Literal["realtime", "backtest"] = "realtime"
    polling_step_sec: int = 5

    # Database
    # For production: postgresql+asyncpg://user:pass@host:5432/dbname
    # For local: sqlite+aiosqlite:///./solar_sim.db
    DATABASE_URL: str = "sqlite+aiosqlite:///./solar_sim.db"

    class Config:
        env_file = ".env"
        case_sensitive = True

settings = Settings()
