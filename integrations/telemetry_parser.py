from datetime import datetime
from math import isfinite


def _number(value):
    try:
        value = float(value)
        return value if isfinite(value) else None
    except (TypeError, ValueError):
        return None


def parse_telemetry(feed):
    fan = _number(feed.get("field2"))
    return {
        "recorded_at": datetime.fromisoformat(feed["created_at"].replace("Z", "+00:00")),
        "cpu_temperature": _number(feed.get("field1")),
        "fan_status": int(fan) if fan in (0, 1) else None,
        "outside_temperature": _number(feed.get("field3")),
        "humidity": _number(feed.get("field4")),
        "feels_like": _number(feed.get("field5")),
        "weather": feed.get("field6")
        ,"cpu_load": _number(feed.get("field7")),
        "uptime_seconds": _number(feed.get("field8")),
        "ram_used_percent": _number(feed.get("field9"))
    }
