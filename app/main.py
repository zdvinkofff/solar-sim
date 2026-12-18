import asyncio
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, Request, UploadFile, File
from fastapi.responses import HTMLResponse, Response, JSONResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .database import engine, get_db
from .models import Base, Telemetry, FaultEvent, ModbusAuditLog
from .orchestrator import SimulationOrchestrator
from .reports import ReportGenerator

orchestrator = SimulationOrchestrator()
last_kpis: dict = {}

@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    server_task = asyncio.create_task(orchestrator.modbus_server.start())
    await asyncio.sleep(0.2)
    try:
        yield
    finally:
        server_task.cancel()
        try:
            await server_task
        except asyncio.CancelledError:
            pass

app = FastAPI(title="SolarSim Digital Twin & SCADA", lifespan=lifespan)
templates = Jinja2Templates(directory="app/templates")

class StepRequest(BaseModel):
    timestamp: Optional[datetime] = None
    csv_path: Optional[str] = None

class BacktestRequest(BaseModel):
    start_date: datetime
    end_date: datetime
    installed_dc_power: Optional[float] = None

class FaultUpdate(BaseModel):
    mode: str
    factor: float = 0.3

class ModbusWriteRequest(BaseModel):
    address: int
    value: int
    initiator: str = "api_operator"

@app.get("/", response_class=HTMLResponse)
async def get_dashboard(request: Request):
    return templates.TemplateResponse(request, "dashboard.html")

@app.get("/api/status")
async def get_status():
    return {
        "station": settings.station_name,
        "latitude": settings.latitude,
        "longitude": settings.longitude,
        "dc_power_kw": settings.dc_power_kw,
        "ac_power_kw": settings.ac_power_kw,
        "modbus_port": settings.modbus_port,
        "modbus_write_enabled": settings.modbus_write_enabled,
        "active_fault": {
            "mode": orchestrator.fault_injector.mode,
            "factor": orchestrator.fault_injector.factor,
        },
    }

@app.post("/api/simulation/step")
async def run_step(body: Optional[StepRequest] = None, db: AsyncSession = Depends(get_db)):
    ts = (body.timestamp if body and body.timestamp else datetime.now(timezone.utc))
    csv_path = body.csv_path if body else None
    result = await orchestrator.run_realtime_step(ts, db, csv_path=csv_path)
    return {"status": "ok", "telemetry": result}

@app.post("/api/simulation/backtest")
async def run_backtest(body: BacktestRequest):
    global last_kpis
    res = await orchestrator.run_backtest(
        start_date=body.start_date,
        end_date=body.end_date,
        installed_dc_power=body.installed_dc_power,
    )
    last_kpis = res["kpis"]
    recs = res["records"]
    total_hours = len(recs)
    series = []
    if total_hours <= 168:
        for r in recs[::max(1, total_hours // 48)]:
            ts = str(r["timestamp"])[:16].replace("T", " ")
            series.append({"label": ts[-5:] if total_hours <= 48 else ts[5:10], "act": round(float(r["ac_power"]), 2), "ref": round(float(r["reference_ac_power"]), 2)})
    elif total_hours <= 2160:
        import pandas as pd
        df_s = pd.DataFrame(recs)
        df_s["day"] = pd.to_datetime(df_s["timestamp"]).dt.strftime("%m-%d")
        grp = df_s.groupby("day", sort=False).agg(act=("ac_power", "mean"), ref=("reference_ac_power", "mean"))
        for idx, row in grp.iterrows():
            series.append({"label": str(idx), "act": round(float(row["act"]), 2), "ref": round(float(row["ref"]), 2)})
    else:
        import pandas as pd
        df_s = pd.DataFrame(recs)
        df_s["ym"] = pd.to_datetime(df_s["timestamp"]).dt.strftime("%Y-%m")
        grp = df_s.groupby("ym", sort=False).agg(act=("ac_power", "sum"), ref=("reference_ac_power", "sum"))
        for idx, row in grp.iterrows():
            series.append({"label": str(idx), "act": round(float(row["act"]) / 1000.0, 2), "ref": round(float(row["ref"]) / 1000.0, 2)})
    return {**res["kpis"], "series": series, "unit": "МВт·ч/мес" if total_hours > 2160 else "кВт"}

@app.post("/api/faults")
async def update_faults(data: FaultUpdate):
    orchestrator.fault_injector.mode = data.mode
    orchestrator.fault_injector.factor = data.factor
    return {"status": "updated", "mode": data.mode, "factor": data.factor}

@app.post("/api/modbus/write")
async def write_modbus(data: ModbusWriteRequest, db: AsyncSession = Depends(get_db)):
    try:
        res = await orchestrator.modbus_poller.write_control_register(
            address=data.address,
            value=data.value,
            initiator=data.initiator,
            db_session=db,
        )
        return {"status": res, "address": data.address, "value": data.value}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

@app.get("/api/reports/{fmt}")
async def get_report(fmt: str, db: AsyncSession = Depends(get_db)):
    t_rows = (await db.execute(select(Telemetry).limit(1000))).scalars().all()
    f_rows = (await db.execute(select(FaultEvent).limit(500))).scalars().all()
    a_rows = (await db.execute(select(ModbusAuditLog).limit(500))).scalars().all()

    records = [
        {"timestamp": str(r.timestamp), "ac_power": float(r.ac_power or 0), "dc_power": float(r.dc_power or 0), "pr_ratio": float(r.pr_ratio or 0)}
        for r in t_rows
    ]
    faults = [
        {"timestamp": str(f.timestamp), "fault_type": f.fault_type, "severity": f.severity, "description": f.description}
        for f in f_rows
    ]
    audits = [
        {"timestamp": str(a.timestamp), "register": a.register_address, "new_value": float(a.new_value or 0), "status": a.status, "initiator": a.initiator}
        for a in a_rows
    ]
    kpis = last_kpis or {"total_actual_yield_kwh": 0.0, "performance_ratio_pct": 0.0, "monthly_stats": {}}
    station_cfg = settings.model_dump(exclude={"DATABASE_URL"})

    if fmt == "csv":
        return Response(
            content=ReportGenerator.export_csv(records),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=solar_report.csv"},
        )
    if fmt == "xlsx":
        return Response(
            content=ReportGenerator.export_excel(kpis, records, faults, audits),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=solar_report.xlsx"},
        )
    if fmt == "json":
        return JSONResponse(content=json.loads(ReportGenerator.export_json(kpis, station_cfg)))
    if fmt == "html":
        return HTMLResponse(content=ReportGenerator.export_html_report(kpis, station_cfg))

    raise HTTPException(status_code=404, detail="Unsupported report format")

@app.get("/api/telemetry/history")
async def get_telemetry_history(limit: int = 16, db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(Telemetry).order_by(Telemetry.id.desc()).limit(limit))).scalars().all()
    rows.reverse()
    out = []
    for r in rows:
        act = float(r.ac_power or 0)
        pr = float(r.pr_ratio or 1)
        ref = round(act / pr, 3) if pr > 0 else act
        ts_label = r.timestamp.strftime("%H:%M") if r.timestamp else "--:--"
        out.append({"label": ts_label, "act": act, "ref": ref})
    return out


class StationConfigUpdate(BaseModel):
    station_name: str
    latitude: float
    longitude: float
    dc_power_kw: float
    ac_power_kw: float
    tilt_deg: float
    azimuth_deg: float

@app.post("/api/station/config")
async def update_station_config(cfg: StationConfigUpdate):
    settings.station_name = cfg.station_name
    settings.latitude = cfg.latitude
    settings.longitude = cfg.longitude
    settings.dc_power_kw = cfg.dc_power_kw
    settings.ac_power_kw = cfg.ac_power_kw
    settings.tilt_deg = cfg.tilt_deg
    settings.azimuth_deg = cfg.azimuth_deg
    from .pv_engine import PVPhysicsEngine
    orchestrator.physics_engine = PVPhysicsEngine()
    return {"status": "updated", "station": settings.station_name}

@app.post("/api/weather/upload-csv")
async def upload_weather_csv(file: UploadFile = File(...)):
    import os
    os.makedirs("data", exist_ok=True)
    dest = os.path.join("data", "uploaded_weather.csv")
    content = await file.read()
    with open(dest, "wb") as out:
        out.write(content)
    return {"status": "uploaded", "csv_path": dest, "bytes": len(content)}
