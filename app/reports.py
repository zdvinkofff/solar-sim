import io
import json
from typing import Dict, Any, List
import pandas as pd

class ReportGenerator:
    @staticmethod
    def export_csv(records: List[Dict[str, Any]]) -> str:
        df = pd.DataFrame(records) if records else pd.DataFrame(columns=["timestamp", "ac_power", "dc_power", "pr_ratio"])
        return df.to_csv(index=False)

    @staticmethod
    def export_excel(
        kpis: Dict[str, Any],
        records: List[Dict[str, Any]],
        faults: List[Dict[str, Any]],
        audits: List[Dict[str, Any]],
    ) -> bytes:
        output = io.BytesIO()
        flat_kpis = {k: v for k, v in kpis.items() if k != "monthly_stats"}
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            pd.DataFrame([flat_kpis]).to_excel(writer, sheet_name="KPI_Summary", index=False)

            monthly = kpis.get("monthly_stats", {})
            if monthly:
                rows = [{"month": m, **vals} for m, vals in monthly.items()]
                pd.DataFrame(rows).to_excel(writer, sheet_name="Monthly_Yield", index=False)
            else:
                pd.DataFrame(columns=["month", "actual_yield_kwh", "ref_yield_kwh"]).to_excel(
                    writer, sheet_name="Monthly_Yield", index=False
                )

            pd.DataFrame(faults or [{"info": "No faults recorded"}]).to_excel(
                writer, sheet_name="Fault_Log", index=False
            )
            pd.DataFrame(audits or [{"info": "No Modbus writes recorded"}]).to_excel(
                writer, sheet_name="Modbus_Audit", index=False
            )
        return output.getvalue()

    @staticmethod
    def export_json(kpis: Dict[str, Any], station_config: Dict[str, Any]) -> str:
        payload = {"station": station_config, "kpis": kpis}
        return json.dumps(payload, indent=2, default=str, ensure_ascii=False)

    @staticmethod
    def export_html_report(kpis: Dict[str, Any], station_config: Dict[str, Any]) -> str:
        rows = "".join(
            f"<tr><td><b>{k}</b></td><td>{v}</td></tr>"
            for k, v in kpis.items()
            if k != "monthly_stats"
        )
        return f"""<!DOCTYPE html>
<html lang="ru">
<head><meta charset="utf-8"><title>Отчёт СЭС — {station_config.get('station_name')}</title>
<style>body{{font-family:sans-serif;margin:2rem}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccc;padding:8px}}</style>
</head>
<body>
<h1>Аналитический отчёт СЭС: {station_config.get('station_name')}</h1>
<p>Координаты: {station_config.get('latitude')}, {station_config.get('longitude')} | DC: {station_config.get('dc_power_kw')} кВт / AC: {station_config.get('ac_power_kw')} кВт</p>
<table><tr><th>Метрика</th><th>Значение</th></tr>{rows}</table>
</body></html>"""
