from datetime import datetime, timedelta, timezone
from integrations.telemetry_parser import _number
from statistics import StatisticsError, correlation, linear_regression

from config.settings import TELEMETRY_INTERVAL
from database.archive import load_window

MIN_MISSED_REPORTS = 3


def _outside_analysis(pairs):
    """Compare simultaneous readings only. No interpolation across outages."""
    result = {"paired_records": len(pairs), "pearson_r": None,
              "cpu_change_per_outside_degree": None}
    if len(pairs) < 3:
        return result
    outside, cpu = zip(*pairs)
    try:
        result["cpu_change_per_outside_degree"] = round(
            linear_regression(outside, cpu).slope, 3
        )
        result["pearson_r"] = round(correlation(outside, cpu), 3)
    except StatisticsError:
        # Constant outside temperature prevents fitting a slope.
        # Constant CPU temperature gives a zero slope but undefined r.
        pass
    return result


def _gaps(times, cutoff, now):
    """Estimate missed uploads, allowing half an interval for timing jitter."""
    gaps = []
    for index, last in enumerate(times):
        resumed = times[index + 1] if index + 1 < len(times) else None
        end = resumed or now
        first_missing = last + timedelta(seconds=TELEMETRY_INTERVAL)
        if first_missing < cutoff:
            first_missing = cutoff
        elapsed = (end - first_missing).total_seconds() / TELEMETRY_INTERVAL
        missed = int(elapsed + 0.5)
        if missed >= MIN_MISSED_REPORTS:
            gaps.append({
                "first_expected": first_missing,
                "resumed": resumed,
                "estimated_missing_minutes": missed * TELEMETRY_INTERVAL / 60,
            })
    return gaps


def summarize_history(feeds, hours, now):
    cutoff = now - timedelta(hours=hours)
    readings = {}
    for feed in feeds:
        try:
            stamp = datetime.fromisoformat(feed["created_at"].replace("Z", "+00:00"))
            if stamp.tzinfo is not None and stamp <= now:
                readings[stamp] = feed
        except (AttributeError, ValueError, TypeError, KeyError):
            continue

    times = sorted(readings)
    # Keep one earlier timestamp to detect a gap crossing the window boundary.
    prior = [t for t in times if t < cutoff]
    window = [t for t in times if t >= cutoff]
    temperatures = []
    pairs = []
    by_fan = {"0": [], "1": []}
    for stamp in window:
        feed = readings[stamp]
        cpu = _number(feed.get("field1"))
        outside = _number(feed.get("field3"))
        if cpu is not None:
            temperatures.append((stamp, cpu))
            if outside is not None:
                pairs.append((outside, cpu))
                fan = str(feed.get("field2"))
                if fan in by_fan:
                    by_fan[fan].append((outside, cpu))

    values = [v for _, v in temperatures]
    gaps = _gaps(prior[-1:] + window, cutoff, now)
    return {
        "period_hours": hours,
        "current": values[-1] if values else None,
        "minimum": min(values, default=None),
        "maximum": max(values, default=None),
        "average": round(sum(values) / len(values), 2) if values else None,
        "records": len(values),
        "oldest_reading": temperatures[0][0] if values else None,
        "latest_reading": temperatures[-1][0] if values else None,
        "telemetry_records": len(window),
        "last_upload": times[-1] if times else None,
        "window_start_verified": bool(prior or (window and window[0] <= cutoff + timedelta(seconds=TELEMETRY_INTERVAL))),
        "outside_analysis": _outside_analysis(pairs),
        "by_fan": {state: _outside_analysis(group) for state, group in by_fan.items()},
        "possible_power_cuts": gaps,
        "estimated_gap_minutes": sum(g["estimated_missing_minutes"] for g in gaps),
    }


def get_temperature_history(hours=24):
    feeds = load_window(hours, datetime.now(timezone.utc))
    return summarize_history(feeds, hours, datetime.now(timezone.utc))
