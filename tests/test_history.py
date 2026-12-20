from datetime import datetime, timedelta, timezone

from analytics.history import summarize_history

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def record(minutes, cpu=50, outside=20):
    return {"created_at": (NOW - timedelta(minutes=minutes)).isoformat(),
            "field1": cpu, "field3": outside, "field2": "1"}


def test_completed_and_ongoing_gaps():
    result = summarize_history([record(5), record(10)], 1, NOW)
    first, second = result["possible_power_cuts"]
    assert first["estimated_missing_minutes"] == 4
    assert second["resumed"] is None
    assert result["estimated_gap_minutes"] == 8


def test_partial_uploads_and_jitter():
    feeds = [record(4), record(2.8, None), record(1, outside=None), record(0)]
    result = summarize_history(feeds, 1, NOW)
    assert result["records"] == 3
    assert result["outside_analysis"]["paired_records"] == 2
    assert not result["possible_power_cuts"]


def test_slope_and_fan_groups():
    feeds = [record(i, 50 + 2*i, 20 + i) for i in range(4)]
    result = summarize_history(feeds, 1, NOW)
    assert result["outside_analysis"]["cpu_change_per_outside_degree"] == 2
    assert result["by_fan"]["1"]["pearson_r"] == 1
    assert result["by_fan"]["0"]["pearson_r"] is None


def test_window_boundary_and_unknown_coverage():
    result = summarize_history([record(90)], 1, NOW)
    assert result["estimated_gap_minutes"] == 60
    assert result["current"] is None
    assert not summarize_history([], 1, NOW)["window_start_verified"]


def test_constant_weather():
    result = summarize_history([record(i) for i in range(4)], 1, NOW)
    assert result["outside_analysis"]["pearson_r"] is None
