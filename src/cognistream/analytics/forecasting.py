"""Rule-based short-term productivity forecasting analytics module."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
import statistics
from typing import Any, Sequence

from cognistream.analytics.base import AnalyticsResult, BaseAnalyzer
from cognistream.analytics.productivity import ProductivityAnalyzer
from cognistream.analytics.workload_distribution import WorkloadDistributionAnalyzer
from cognistream.data.models import ActivityRecord
from cognistream.data.preprocessor import partition_valid_records

FORECAST_DISCLAIMER = (
    "Short-term forecasts are simple statistical extrapolations (linear trend and trailing "
    "moving average) from historical recorded durations. Estimates are uncertain, explicitly "
    "separated from historical observations, and are not guaranteed future outcomes."
)

_MAX_CALENDAR_SERIES_DAYS = 180


def _fit_linear_trend(values: Sequence[float]) -> tuple[float, float]:
    """Return (slope, intercept) via ordinary least squares over index 0..n-1."""
    n = len(values)
    if n < 2:
        return 0.0, float(values[0]) if n == 1 else 0.0

    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    numerator = sum((idx - x_mean) * (val - y_mean) for idx, val in enumerate(values))
    denominator = sum((idx - x_mean) ** 2 for idx in range(n))
    if denominator == 0:
        return 0.0, y_mean
    slope = numerator / denominator
    intercept = y_mean - (slope * x_mean)
    return slope, intercept


def _trend_label(slope: float, baseline_mean: float) -> str:
    """Describe slope direction relative to baseline average."""
    if baseline_mean <= 0:
        return "increasing" if slope > 0 else "flat"
    relative_slope = slope / baseline_mean
    if relative_slope >= 0.05:
        return "upward"
    if relative_slope <= -0.05:
        return "downward"
    return "stable"


def _next_iso_week_label(last_week_start: date, offset_weeks: int) -> tuple[str, str]:
    """Return (ISO week string, Monday-aligned start ISO date) for offset_weeks ahead."""
    target_date = last_week_start + timedelta(weeks=offset_weeks)
    iso_year, iso_week, _ = target_date.isocalendar()
    monday = target_date - timedelta(days=target_date.weekday())
    return f"{iso_year}-W{iso_week:02d}", monday.isoformat()


class ProductivityForecastAnalyzer(BaseAnalyzer):
    """Generates short-term daily and weekly activity duration estimates from historical logs.

    Reuses ProductivityAnalyzer and WorkloadDistributionAnalyzer aggregations and applies
    transparent moving-average / linear-trend projections while handling missing dates,
    irregular activity, and small datasets safely.
    """

    name = "productivity_forecasting"

    def __init__(
        self,
        forecast_horizon_days: int = 3,
        forecast_horizon_weeks: int = 1,
        min_active_days_for_forecast: int = 3,
        min_weeks_for_forecast: int = 2,
        moving_average_window: int = 3,
    ) -> None:
        if forecast_horizon_days <= 0:
            raise ValueError("forecast_horizon_days must be positive")
        if forecast_horizon_weeks <= 0:
            raise ValueError("forecast_horizon_weeks must be positive")
        if min_active_days_for_forecast < 2:
            raise ValueError("min_active_days_for_forecast must be at least 2")
        if min_weeks_for_forecast < 2:
            raise ValueError("min_weeks_for_forecast must be at least 2")
        if moving_average_window <= 0:
            raise ValueError("moving_average_window must be positive")

        self.forecast_horizon_days = forecast_horizon_days
        self.forecast_horizon_weeks = forecast_horizon_weeks
        self.min_active_days_for_forecast = min_active_days_for_forecast
        self.min_weeks_for_forecast = min_weeks_for_forecast
        self.moving_average_window = moving_average_window

    def _forecast_subset(self, records: Sequence[ActivityRecord]) -> dict[str, Any]:
        """Compute historical trends and short-term daily/weekly forecasts for a record subset."""
        prod_metrics = ProductivityAnalyzer().analyze(records).metrics
        workload_metrics = WorkloadDistributionAnalyzer().analyze(records).metrics

        daily_summaries = prod_metrics["daily_summaries"]
        weekly_workload = workload_metrics["weekly_workload"]

        historical_daily = [
            {
                "record_kind": "historical_observation",
                "date": item["date"],
                "total_minutes": item["total_minutes"],
                "session_count": item["session_count"],
                "is_active_day": True,
            }
            for item in daily_summaries
        ]

        historical_weekly = [
            {
                "record_kind": "historical_observation",
                "week": item["week"],
                "week_start_date": item["week_start_date"],
                "total_minutes": item["total_minutes"],
                "active_days": item["active_days"],
            }
            for item in weekly_workload
        ]

        active_days = int(prod_metrics["active_days"])
        calendar_days = int(prod_metrics["calendar_days"])
        missing_days_count = int(prod_metrics["missing_days_count"])
        regularity = round(active_days / calendar_days, 2) if calendar_days > 0 else 0.0
        irregular_activity = missing_days_count > 0 and regularity < 0.7

        active_totals = [float(item["total_minutes"]) for item in daily_summaries]
        trailing_window = active_totals[-self.moving_average_window :]
        trailing_active_avg = (
            round(sum(trailing_window) / len(trailing_window), 2)
            if trailing_window
            else 0.0
        )

        # Daily forecast
        daily_available = active_days >= self.min_active_days_for_forecast
        daily_forecast: list[dict[str, Any]] = []
        daily_trend_direction = "insufficient_data"
        daily_slope = 0.0
        daily_method = "insufficient_data"
        daily_reason = (
            f"Need at least {self.min_active_days_for_forecast} active days for daily "
            f"forecasting (observed {active_days})."
        )

        if daily_available and daily_summaries:
            start_day = date.fromisoformat(daily_summaries[0]["date"])
            end_day = date.fromisoformat(daily_summaries[-1]["date"])
            observed_by_date = {
                date.fromisoformat(item["date"]): float(item["total_minutes"])
                for item in daily_summaries
            }

            if calendar_days <= _MAX_CALENDAR_SERIES_DAYS:
                series_days = [
                    start_day + timedelta(days=offset) for offset in range(calendar_days)
                ]
            else:
                recent_start = end_day - timedelta(days=_MAX_CALENDAR_SERIES_DAYS - 1)
                series_days = [
                    recent_start + timedelta(days=offset)
                    for offset in range(_MAX_CALENDAR_SERIES_DAYS)
                ]

            calendar_series = [observed_by_date.get(day, 0.0) for day in series_days]
            if missing_days_count > 0:
                model_series = calendar_series
                daily_method = "calendar_adjusted_linear_trend"
            else:
                model_series = active_totals
                daily_method = "simple_linear_trend"

            slope, intercept = _fit_linear_trend(model_series)
            daily_slope = round(slope, 2)
            series_mean = sum(model_series) / len(model_series)
            daily_trend_direction = _trend_label(slope, series_mean)
            std_dev = statistics.pstdev(model_series) if len(model_series) > 1 else 0.0
            n = len(model_series)

            for step in range(1, self.forecast_horizon_days + 1):
                future_date = end_day + timedelta(days=step)
                projected = max(0.0, intercept + slope * (n - 1 + step))
                est = round(projected, 2)
                daily_forecast.append(
                    {
                        "record_kind": "estimated_forecast",
                        "is_guaranteed": False,
                        "date": future_date.isoformat(),
                        "estimated_minutes": est,
                        "lower_bound_minutes": round(max(0.0, est - std_dev), 2),
                        "upper_bound_minutes": round(est + std_dev, 2),
                        "method": daily_method,
                    }
                )
            daily_reason = (
                f"Projected next {self.forecast_horizon_days} day(s) using {daily_method} "
                f"over {len(model_series)} day(s) (activity regularity {regularity:.2f})."
            )

        # Weekly forecast
        weekly_available = len(weekly_workload) >= self.min_weeks_for_forecast
        weekly_forecast: list[dict[str, Any]] = []
        weekly_trend_direction = "insufficient_data"
        weekly_slope = 0.0
        weekly_reason = (
            f"Need at least {self.min_weeks_for_forecast} active weeks for weekly "
            f"forecasting (observed {len(weekly_workload)})."
        )

        if weekly_available:
            weekly_totals = [float(item["total_minutes"]) for item in weekly_workload]
            w_slope, w_intercept = _fit_linear_trend(weekly_totals)
            weekly_slope = round(w_slope, 2)
            w_mean = sum(weekly_totals) / len(weekly_totals)
            weekly_trend_direction = _trend_label(w_slope, w_mean)
            w_std = statistics.pstdev(weekly_totals) if len(weekly_totals) > 1 else 0.0
            last_week_start = date.fromisoformat(weekly_workload[-1]["week_start_date"])
            wn = len(weekly_totals)

            for step in range(1, self.forecast_horizon_weeks + 1):
                week_label, week_start_str = _next_iso_week_label(last_week_start, step)
                projected_w = max(0.0, w_intercept + w_slope * (wn - 1 + step))
                est_w = round(projected_w, 2)
                weekly_forecast.append(
                    {
                        "record_kind": "estimated_forecast",
                        "is_guaranteed": False,
                        "week": week_label,
                        "week_start_date": week_start_str,
                        "estimated_minutes": est_w,
                        "lower_bound_minutes": round(max(0.0, est_w - w_std), 2),
                        "upper_bound_minutes": round(est_w + w_std, 2),
                        "method": "weekly_linear_trend",
                    }
                )
            weekly_reason = (
                f"Projected next {self.forecast_horizon_weeks} week(s) across "
                f"{len(weekly_totals)} observed ISO week(s)."
            )

        return {
            "session_count": len(records),
            "active_days": active_days,
            "calendar_days": calendar_days,
            "missing_days_count": missing_days_count,
            "activity_regularity": regularity,
            "irregular_activity_detected": irregular_activity,
            "trailing_active_day_moving_average_minutes": trailing_active_avg,
            "daily_forecast_available": daily_available,
            "daily_forecast_method": daily_method,
            "daily_trend_direction": daily_trend_direction,
            "daily_slope_minutes_per_day": daily_slope,
            "daily_forecast_explanation": daily_reason,
            "historical_daily_observations": historical_daily,
            "estimated_daily_forecast": daily_forecast,
            "weekly_forecast_available": weekly_available,
            "weekly_trend_direction": weekly_trend_direction,
            "weekly_slope_minutes_per_week": weekly_slope,
            "weekly_forecast_explanation": weekly_reason,
            "historical_weekly_observations": historical_weekly,
            "estimated_weekly_forecast": weekly_forecast,
        }

    def analyze(self, records: Sequence[ActivityRecord]) -> AnalyticsResult:
        """Analyze historical trends and estimate short-term daily/weekly activity durations."""
        valid_records, invalid_reasons = partition_valid_records(records)

        if not valid_records:
            return AnalyticsResult(
                analyzer=self.name,
                status="insufficient_data",
                record_count=0,
                metrics={
                    "input_record_count": len(records),
                    "skipped_invalid_records": len(invalid_reasons),
                    "developer_count": 0,
                    "developer_ids": [],
                    "forecast_horizon_days": self.forecast_horizon_days,
                    "forecast_horizon_weeks": self.forecast_horizon_weeks,
                    "daily_forecast_available": False,
                    "weekly_forecast_available": False,
                    "historical_daily_observations": [],
                    "estimated_daily_forecast": [],
                    "historical_weekly_observations": [],
                    "estimated_weekly_forecast": [],
                    "developer_forecasts": {},
                    "methodology_disclaimer": FORECAST_DISCLAIMER,
                    "invalid_record_reasons": invalid_reasons,
                },
                notes=f"No valid records available for productivity forecasting. {FORECAST_DISCLAIMER}",
            )

        overall = self._forecast_subset(valid_records)
        by_developer: dict[str, list[ActivityRecord]] = defaultdict(list)
        for record in valid_records:
            dev_id = (record.developer_id or "").strip() or "unknown"
            by_developer[dev_id].append(record)

        developer_ids = sorted(by_developer.keys())
        developer_forecasts = {
            dev_id: self._forecast_subset(by_developer[dev_id])
            for dev_id in developer_ids
        }

        any_forecast = (
            overall["daily_forecast_available"] or overall["weekly_forecast_available"]
        )
        status = "rule_based" if any_forecast else "insufficient_data"

        return AnalyticsResult(
            analyzer=self.name,
            status=status,
            record_count=len(valid_records),
            metrics={
                "input_record_count": len(records),
                "skipped_invalid_records": len(invalid_reasons),
                "developer_count": len(developer_ids),
                "developer_ids": developer_ids,
                "forecast_horizon_days": self.forecast_horizon_days,
                "forecast_horizon_weeks": self.forecast_horizon_weeks,
                **overall,
                "developer_forecasts": developer_forecasts,
                "methodology_disclaimer": FORECAST_DISCLAIMER,
                "invalid_record_reasons": invalid_reasons,
            },
            notes=FORECAST_DISCLAIMER,
        )
