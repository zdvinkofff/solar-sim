from typing import Dict, Any
import pandas as pd

class AnalyticsEngine:
    @staticmethod
    def calculate_kpis(df: pd.DataFrame, installed_dc_power: float) -> Dict[str, Any]:
        if df.empty:
            return {
                "total_actual_yield_kwh": 0.0,
                "total_ref_yield_kwh": 0.0,
                "performance_ratio_pct": 0.0,
                "specific_yield_kwh_kwp": 0.0,
                "capacity_factor_pct": 0.0,
                "clipping_loss_kwh": 0.0,
                "anomaly_loss_kwh": 0.0,
                "availability_pct": 0.0,
                "co2_avoided_kg": 0.0,
                "monthly_stats": {},
            }

        df = df.copy()
        df["timestamp"] = pd.to_datetime(df["timestamp"])
        df = df.sort_values("timestamp")

        deltas = df["timestamp"].diff().dt.total_seconds() / 3600.0
        default_step = float(deltas.dropna().median()) if not deltas.dropna().empty else 1.0
        df["time_delta"] = deltas.fillna(default_step)

        df["actual_yield_kwh"] = df["ac_power"] * df["time_delta"]
        df["ref_yield_kwh"] = df["reference_ac_power"] * df["time_delta"]
        df["clipping_loss_kwh"] = df.get("clipping_loss", 0.0) * df["time_delta"]

        total_actual_yield = float(df["actual_yield_kwh"].sum())
        total_ref_yield = float(df["ref_yield_kwh"].sum())

        pr = (total_actual_yield / total_ref_yield * 100.0) if total_ref_yield > 0 else 0.0
        specific_yield = (total_actual_yield / installed_dc_power) if installed_dc_power > 0 else 0.0

        total_hours = float(df["time_delta"].sum())
        capacity_factor = (
            (total_actual_yield / (installed_dc_power * total_hours) * 100.0)
            if (installed_dc_power * total_hours) > 0
            else 0.0
        )

        total_clipping_loss = float(df["clipping_loss_kwh"].sum())
        anomaly_loss = max(0.0, total_ref_yield - total_actual_yield)

        available_mask = df["status"].isin([1, 2])
        availability = float(available_mask.mean() * 100.0)
        co2_avoided = total_actual_yield * 0.4

        df["month_str"] = df["timestamp"].dt.strftime("%Y-%m")
        grouped = df.groupby("month_str").agg(
            actual_yield_kwh=("actual_yield_kwh", "sum"),
            ref_yield_kwh=("ref_yield_kwh", "sum"),
        )
        monthly_stats = {
            str(idx): {
                "actual_yield_kwh": round(float(row["actual_yield_kwh"]), 3),
                "ref_yield_kwh": round(float(row["ref_yield_kwh"]), 3),
            }
            for idx, row in grouped.iterrows()
        }

        return {
            "total_actual_yield_kwh": round(total_actual_yield, 3),
            "total_ref_yield_kwh": round(total_ref_yield, 3),
            "performance_ratio_pct": round(float(pr), 2),
            "specific_yield_kwh_kwp": round(float(specific_yield), 3),
            "capacity_factor_pct": round(float(capacity_factor), 2),
            "clipping_loss_kwh": round(total_clipping_loss, 3),
            "anomaly_loss_kwh": round(anomaly_loss, 3),
            "availability_pct": round(float(availability), 2),
            "co2_avoided_kg": round(float(co2_avoided), 3),
            "monthly_stats": monthly_stats,
        }
