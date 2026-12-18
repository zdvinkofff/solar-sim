from httpx import AsyncClient, ASGITransport
from app.main import app
from app.config import settings

async def test_dashboard_and_status():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_html = await ac.get("/")
        assert r_html.status_code == 200
        assert "SolarSim" in r_html.text

        r_status = await ac.get("/api/status")
        assert r_status.status_code == 200
        assert r_status.json()["station"] == "Voronezh"

async def test_backtest_and_reports():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_bt = await ac.post(
            "/api/simulation/backtest",
            json={
                "start_date": "2023-06-01T00:00:00Z",
                "end_date": "2023-06-03T23:00:00Z",
                "installed_dc_power": 110.0,
            },
        )
        assert r_bt.status_code == 200
        assert "performance_ratio_pct" in r_bt.json()

        for fmt in ("csv", "xlsx", "json", "html"):
            r_rep = await ac.get(f"/api/reports/{fmt}")
            assert r_rep.status_code == 200

async def test_modbus_write_guard_api():
    settings.modbus_write_enabled = False
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_forbidden = await ac.post(
            "/api/modbus/write",
            json={"address": 41002, "value": 50, "initiator": "api_test"},
        )
        assert r_forbidden.status_code == 403
