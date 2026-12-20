from datetime import datetime, timedelta

from ai.questions import Query, bounds, resolve, explain
from analytics.dashboard import IST, calculate


def query():
    return Query(topic="summary", period="last24", start="", end="", watts=100)


def test_dates_override_model():
    now = datetime(2026, 12, 20, 9, 45, tzinfo=IST)
    q = query()
    resolve(q, "How long did the fan run yesterday?")
    assert q.topic == "fan"
    assert q.watts == 0
    assert bounds(q, now) == (datetime(2026, 12, 19, tzinfo=IST),
                              datetime(2026, 12, 20, tzinfo=IST))
    assert resolve(q, "Outside temperature over the past 7 days") == 168
    assert q.topic == "weather"
    resolve(q, "Show monthly CPU trends across all history")
    assert (q.topic, q.period) == ("trend", "all")


def test_runtime_excludes_gap_and_unknown():
    rows = [(0, 60, "1", 20, 60), (420, 65, "1", 21, 60),
            (480, 70, None, 22, 60)]
    d = calculate(rows, 0, 540, None, True)
    assert d["missing"] == 6
    assert d["fan_hours"] == 0.033
    assert d["relationship"]["pearson_r"] == 1
    q = query()
    resolve(q, "How much energy did my 2 W fan use?")
    assert "0.00007 kWh" in explain(q, d)


def test_failed_sync_does_not_imply_outage():
    assert not calculate([(0, 50, 1, 20, None)], 0, 600, None, False)["gaps"]


def test_explicit_dates_inclusive():
    q = query()
    resolve(q, "temperature 2026-11-01 to 2026-11-30")
    start, end = bounds(q, datetime(2026, 12, 20, tzinfo=IST))
    assert end-start == timedelta(days=30)


def test_power_cut_month_question_is_deterministic():
    q = query()
    resolve(q, "Which month had most power cuts?")
    assert q.topic == "availability"
    assert q.period == "all"
    assert q.start == "month_gap_count"


def test_gap_month_answer_distinguishes_events_from_missing_time():
    q = query()
    q.topic = "availability"
    q.start = "month_gap_count"
    d = calculate([(0, 50, 1, 20, None)], 0, 600, None, False)
    text = explain(q, d)
    assert "No qualifying telemetry gaps" in text


def test_temperature_dip_question_uses_evidence_path():
    q = query()
    resolve(q, "Why did the CPU temperature dip last night?")
    assert q.topic == "availability"
    assert q.start == "temperature_change"


def test_system_questions_use_uptime_path():
    q = query()
    resolve(q, "How long was the Raspberry Pi up and what was the CPU load?")
    assert q.topic == "system"
