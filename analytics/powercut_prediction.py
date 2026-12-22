"""Conservative, explainable power-cut risk estimate from upload gaps."""
from collections import Counter
from datetime import datetime, timedelta
from contextlib import closing
from zoneinfo import ZoneInfo

from analytics.history import MIN_MISSED_REPORTS
from config.settings import TELEMETRY_INTERVAL, THINGSPEAK_CHANNEL_ID
from database.archive import connect

IST = ZoneInfo("Asia/Kolkata")


def predict_next_power_cut(now=None):
    now = now or datetime.now(IST)
    with closing(connect()) as db:
        stamps = [r[0] for r in db.execute(
            "SELECT stamp FROM feeds WHERE channel=? ORDER BY stamp", (THINGSPEAK_CHANNEL_ID,))]
    if len(stamps) < 10:
        return {"available": False, "message": "Need more telemetry history before making a prediction."}
    events = []
    for first, last in zip(stamps, stamps[1:]):
        missed = round((last - first) / TELEMETRY_INTERVAL) - 1
        if missed >= MIN_MISSED_REPORTS:
            start = datetime.fromtimestamp(first + TELEMETRY_INTERVAL, IST)
            events.append(start)
    if not events:
        return {"available": False, "message": "No recurring upload interruptions found in the available history."}
    patterns = Counter((e.weekday(), e.hour) for e in events)
    candidates = [now + timedelta(hours=h) for h in range(1, 24 * 8)]
    best = max(candidates, key=lambda t: patterns[(t.weekday(), t.hour)])
    hits = patterns[(best.weekday(), best.hour)]
    confidence = "low" if len(events) < 5 or hits < 2 else "moderate" if hits < 4 else "elevated"
    return {"available": True, "window_start": best.replace(minute=0, second=0, microsecond=0),
            "window_end": best.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1),
            "confidence": confidence, "matching_events": hits, "history_events": len(events),
            "message": "Pattern-based estimate from historical telemetry gaps; not a guarantee."}
