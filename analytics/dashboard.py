"""Read-only summaries. All ranges are half-open and use Indian local time."""
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta
from statistics import mean
from zoneinfo import ZoneInfo

from analytics.history import _outside_analysis, MIN_MISSED_REPORTS
from config.settings import LOCATION_NAME, TELEMETRY_INTERVAL, THINGSPEAK_CHANNEL_ID
from database.archive import connect
from integrations.telemetry_parser import _number

IST = ZoneInfo("Asia/Kolkata")


def local(stamp):
    return datetime.fromtimestamp(stamp, IST)


def average(values):
    return round(mean(values), 2) if values else None


def weather_notifications(latest):
    """Create conservative notifications from the latest uploaded weather."""
    if not latest:
        return []
    notices = []
    outside = latest.get("outside")
    humidity = latest.get("humidity")
    feels_like = latest.get("feels_like")
    weather = (latest.get("weather") or "").strip()
    if outside is not None and outside >= 35:
        notices.append({"level": "warning", "title": "Hot outside",
                        "message": f"Outside temperature is {outside:g}°C."})
    if humidity is not None and humidity >= 85:
        notices.append({"level": "info", "title": "High humidity",
                        "message": f"Humidity is {humidity:g}%."})
    if feels_like is not None and feels_like >= 38:
        notices.append({"level": "warning", "title": "High feels-like temperature",
                        "message": f"Feels-like temperature is {feels_like:g}°C."})
    lower = weather.lower()
    if any(word in lower for word in ("rain", "storm", "thunder", "drizzle")):
        notices.append({"level": "info", "title": "Rain or storm conditions",
                        "message": f"Reported weather is {weather}."})
    if not notices:
        notices.append({"level": "normal", "title": "Weather looks normal",
                        "message": f"Latest reported condition is {weather or 'unavailable'}."})
    return notices


def report(start, end, *, verified=True):
    a, b = int(start.timestamp()), int(end.timestamp())
    with closing(connect()) as db:
        rows = db.execute("""
            SELECT stamp, json_extract(payload,'$.field1'), json_extract(payload,'$.field2'),
                   json_extract(payload,'$.field3'), json_extract(payload,'$.field4'),
                   json_extract(payload,'$.field5'), json_extract(payload,'$.field6'),
                   json_extract(payload,'$.field7'), json_extract(payload,'$.field8'),
                   json_extract(payload,'$.field9')
            FROM feeds WHERE channel=? AND stamp>=? AND stamp<? ORDER BY stamp, entry_id
        """, (THINGSPEAK_CHANNEL_ID, a, b))
        previous = db.execute("SELECT max(stamp) FROM feeds WHERE channel=? AND stamp<?",
                              (THINGSPEAK_CHANNEL_ID, a)).fetchone()[0]
        result = calculate(rows, a, b, previous, verified)
    from analytics.powercut_prediction import predict_next_power_cut
    result["power_cut_prediction"] = predict_next_power_cut()
    return result


def calculate(rows, a, b, previous, verified):
    cpu, pairs, gaps, points, loads = [], [], [], [], []
    by_fan = {0: [], 1: []}
    months = defaultdict(list)
    latest = None
    count = on = known = 0
    interval = TELEMETRY_INTERVAL
    width = max(interval, (b-a)/160)
    buckets = defaultdict(lambda: [[], [], [], [], [], [], []])

    def gap(stop, trailing=False):
        if previous is None:
            return
        first = max(a, previous + interval)
        minutes = round((stop-first)/interval)
        if minutes >= MIN_MISSED_REPORTS:
            gaps.append(dict(start=local(first), end=local(stop), minutes=minutes,
                             through_end=trailing))

    for row in rows:
        # Keep the calculator compatible with older callers that provide only
        # the original five columns.
        stamp, raw, fan, outside, humidity = row[:5]
        feels_like = row[5] if len(row) > 5 else None
        weather = row[6] if len(row) > 6 else None
        cpu_load = row[7] if len(row) > 7 else None
        uptime_seconds = row[8] if len(row) > 8 else None
        ram_used_percent = row[9] if len(row) > 9 else None
        gap(stamp)
        previous = stamp
        count += 1
        temp, fan, outside = map(_number, (raw, fan, outside))
        latest = dict(time=local(stamp), cpu=temp, fan=fan, outside=outside,
                      humidity=_number(humidity), feels_like=_number(feels_like),
                      weather=weather, cpu_load=_number(cpu_load),
                      uptime_seconds=_number(uptime_seconds),
                      ram_used_percent=_number(ram_used_percent))
        if _number(cpu_load) is not None:
            loads.append(_number(cpu_load))
        if fan in (0, 1):
            known += 1
            on += int(fan)
        bucket = buckets[int((stamp-a)/width)]
        if fan in (0, 1):
            bucket[2].append(fan)
        if outside is not None:
            bucket[1].append(outside)
        load_value = _number(cpu_load)
        humidity_value = _number(humidity)
        uptime_value = _number(uptime_seconds)
        ram_value = _number(ram_used_percent)
        if load_value is not None:
            bucket[3].append(load_value)
        if humidity_value is not None:
            bucket[4].append(humidity_value)
        if uptime_value is not None:
            bucket[5].append(uptime_value)
        if ram_value is not None:
            bucket[6].append(ram_value)
        if temp is not None:
            cpu.append(temp)
            months[local(stamp).strftime("%Y-%m")].append(temp)
            bucket[0].append(temp)
            if outside is not None:
                pairs.append((outside, temp))
                if fan in by_fan:
                    by_fan[fan].append((outside, temp))
    if verified:
        gap(b, True)
    for index, (temps, weather, fan_states, loads, humidities, uptimes, ram) in buckets.items():
        points.append([local(a+index*width), average(temps), average(weather),
                       average(fan_states), average(loads), average(humidities),
                       average(uptimes), average(ram)])
    return dict(start=local(a), end=local(b), latest=latest, count=count,
                low=min(cpu, default=None), high=max(cpu, default=None), avg=average(cpu),
                fan_hours=round(on*interval/3600, 3) if known else None,
                duty=round(100*on/known, 1) if known else None,
                coverage=min(100, round(100*count*interval/(b-a), 2)),
                gaps=gaps, missing=sum(g["minutes"] for g in gaps),
                relationship=_outside_analysis(pairs),
                fan_mean={k:average([t for _, t in v]) for k,v in by_fan.items()},
                fan_r={k:_outside_analysis(v)["pearson_r"] for k,v in by_fan.items()},
                months={m:average(v) for m,v in months.items()},
                location=LOCATION_NAME, weather_notifications=weather_notifications(latest),
                average_cpu_load=average(loads),
                points=points, width=width, verified=verified)
