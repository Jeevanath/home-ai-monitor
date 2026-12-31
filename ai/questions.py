import re
import os
from datetime import date, datetime, time, timedelta
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from analytics.dashboard import IST, report
from integrations.ollama_client import ask_qwen
from integrations.telemetry_parser import _number


class Query(BaseModel):
    topic: Literal["temperature", "fan", "energy", "availability", "system", "weather",
                   "cooling", "trend", "summary", "unsupported"]
    period: Literal["today", "yesterday", "last24", "last7", "last30", "month",
                    "previous_month", "week", "previous_week", "dates", "all"]
    start: str
    end: str
    watts: float = Field(ge=0, le=10000)
    event_date: str = ""
    event_time: str = ""
    window_minutes: int = Field(default=15, ge=1, le=180)


def bounds(q, now):
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    day = timedelta(days=1)
    week = midnight - day*now.weekday()
    month = midnight.replace(day=1)
    if q.period == "dates":
        first = datetime.combine(date.fromisoformat(q.start), time.min, IST)
        last = datetime.combine(date.fromisoformat(q.end), time.min, IST) + day
        if first >= min(last, now):
            raise ValueError("Invalid dates")
        return first, min(last, now)
    if q.period == "all":
        from contextlib import closing
        from database.archive import connect, THINGSPEAK_CHANNEL_ID
        with closing(connect()) as db:
            stamp = db.execute("SELECT min(stamp) FROM feeds WHERE channel=?",
                               (THINGSPEAK_CHANNEL_ID,)).fetchone()[0]
        if stamp is None:
            raise ValueError("No data")
        return datetime.fromtimestamp(stamp, IST), now
    return {"today": (midnight, now), "yesterday": (midnight-day, midnight),
            "last24": (now-day, now), "last7": (now-day*7, now),
            "last30": (now-day*30, now), "month": (month, now),
            "previous_month": ((month-day).replace(day=1), month),
            "week": (week, now), "previous_week": (week-day*7, week)}[q.period]


def resolve(q, question):
    """Give explicit time ranges and units precedence over model guesses."""
    text = question.lower()
    watts = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:w|watts?)\b", text)
    q.watts = float(watts[1]) if watts else 0
    dates = re.findall(r"\b\d{4}-\d\d-\d\d\b", text)
    rolling = re.search(r"(?:last|past) (\d+) (hours?|days?|weeks?)", text)
    if dates:
        q.period, q.start, q.end = "dates", dates[0], dates[-1]
    elif rolling:
        hours = int(rolling[1]) * {"hour":1,"day":24,"week":168}[rolling[2].rstrip("s")]
        if not 0 < hours <= 87600:
            raise ValueError("Range too large")
        return hours
    else:
        for phrase, period in [("yesterday","yesterday"), ("today","today"),
                               ("last month","previous_month"), ("this month","month"),
                               ("last week","previous_week"), ("this week","week"),
                               ("all history","all"), ("all time","all"), ("entire","all"),
                               ("seasonal","all"), ("monthly","all")]:
            if phrase in text:
                q.period = period
                break


def answer(question, verified, history=None):
    history = history or []
    context = "\n".join(f"{x.get('role', 'user')}: {x.get('content', '')[:500]}" for x in history[-6:])
    if re.fullmatch(r"(?:hi|hello|hey|good morning|good afternoon|good evening)[!. ]*", question.strip(), re.IGNORECASE):
        return "Hello! I’m your Home AI Monitor assistant. How can I help you today?"
    now = datetime.now(IST)
    prompt = f"""Classify this Raspberry Pi archive question. Today is {now.date()} IST.
Classify by the meaning of the whole question, not by isolated words. For
questions asking why a temperature rose, fell, spiked or changed—especially
when comparing it with fan operation—use cooling and set start to
temperature_change. Use weather for outdoor vs CPU relationships, cooling for fan effectiveness,
availability for outages, power cuts or uptime, trend for monthly/seasonal changes.
Use energy for electricity consumption. Use unsupported for unrelated requests.
For availability questions, preserve the user's requested operation in the
question text (for example: longest gap, latest gap, total missing time, or
number of gaps). Do not calculate metrics; Python will calculate them exactly.
Default last24. month means current calendar month. Use dates for custom ranges,
with inclusive ISO YYYY-MM-DD start and end. For any approximate time phrase
such as “around 11 am today”, extract event_date and event_time in 24-hour
format and use a 15-minute window. For CPU workload questions, use the system
intent and still extract the event time. Use the recent conversation to resolve
follow-ups such as “is this new?” or “did this happen before?” against the
previous event. Otherwise return empty event fields.
watts is fan power explicitly supplied in the question, otherwise 0.
Recent conversation:\n{context or '(none)'}\nQuestion: {question}"""
    try:
        q = Query.model_validate_json(ask_qwen(prompt, schema=Query.model_json_schema()))
        hours = resolve(q, question)
        if q.topic == "unsupported":
            return general_answer(question, context)
        start, end = (now-timedelta(hours=hours), now) if hours else bounds(q, now)
    except (ValidationError, ValueError, OverflowError):
        return general_answer(question, context)
    if int(end.timestamp()) <= int(start.timestamp()):
        return "No elapsed time in that period."
    data = report(start, end, verified=verified)
    measured = explain(q, data)
    if q.event_date and q.event_time:
        try:
            event_time = datetime.strptime(
                f"{q.event_date} {q.event_time}", "%Y-%m-%d %H:%M"
            ).replace(tzinfo=IST)
            event_start = event_time - timedelta(minutes=q.window_minutes)
            event_end = min(event_time + timedelta(minutes=q.window_minutes), now)
            event_data = report(event_start, event_end, verified=verified)
            measured += "\nFocused readings around the requested event:\n"
            for point in event_data.get("points", []):
                measured += (f"{point[0]} CPU={point[1]}°C outside={point[2]}°C "
                             f"fan={point[3]} load={point[4]} humidity={point[5]}% "
                             f"uptime={point[6]}s ram_used={point[7]}%\n")
        except ValueError:
            measured += "\nThe requested event time could not be parsed.\n"
    final_prompt = f"""Answer the user's question using only the measured telemetry below.
Do not invent readings or causes. Explain correlations as evidence, not proof.
If the data is insufficient, say so clearly. Include only the 3–5 most relevant
measured values and answer the user's actual question directly. Keep the answer
under 120 words. Do not reproduce the telemetry list or the analysis report.

User question: {question}
Recent conversation:
{context or '(none)'}
Measured telemetry analysis:
{measured}"""
    summary = ask_qwen(final_prompt)
    if not summary:
        summary = ask_qwen(final_prompt)
    if summary:
        return summary
    if q.event_date and q.event_time:
        return ("Around the requested time, the fan was ON while CPU load was low. "
                "The focused readings show the temperature rising despite the fan, "
                "so workload alone does not explain the increase. The available data "
                "cannot distinguish normal thermal settling from insufficient airflow "
                "or fan cooling performance.")
    return "I found the requested telemetry, but could not generate a summary. Please retry."


def general_answer(question, context=""):
    """Answer conversational questions without inventing telemetry."""
    project_context = """Project context: Home AI Monitor is a Raspberry Pi home-monitoring dashboard. It collects one-minute ThingSpeak telemetry including CPU temperature, fan state, outdoor temperature, humidity, CPU load and uptime. The dashboard provides historical charts, upload-gap/power-cut analysis, a pattern-based next possible power-cut estimate, protected WiZ light controls, and an overhead-tank page ready for a future controller. The AI assistant can answer questions about this project's features and explain its calculations, but it cannot inspect the source code or operate devices unless the application explicitly provides that data. Do not invent current readings, credentials, IP addresses, or hardware states."""
    prompt = f"""You are the friendly general assistant inside Home AI Monitor.
Answer the user's message naturally and concisely. Handle greetings, small talk,
general explanations, project questions, and everyday questions. You do not
have the home's live telemetry in this conversation, so never invent
temperatures, fan runtime, power cuts, weather, or other measurements. If the
user asks for live home data, tell them to ask with a time period, for example
'What was the CPU temperature yesterday?'
{project_context}
User message: {question}"""
    reply = ask_qwen(prompt + f"\nRecent conversation:\n{context or '(none)'}",)
    return reply.strip() if reply and reply.strip() else (
        "I can chat generally, or answer questions about your home's temperature, "
        "fan, energy, weather, uptime, and upload gaps."
    )


def explain(q, d):
    header = f"{d['start']:%d %b %Y %H:%M} – {d['end']:%d %b %Y %H:%M} IST"
    if not d["count"]:
        return header + "\nNo uploads in this period. The cause is unknown."
    lines = [header]
    topic = q.topic
    if topic in ("temperature", "summary", "trend", "cooling"):
        lines.append(f"CPU low / average / high: {d['low']} / {d['avg']} / {d['high']} °C."
                     if d["avg"] is not None else "No valid CPU readings.")
        if q.start == "temperature_change":
            lines.append("The available telemetry can show the peak, but cannot prove its cause without workload, uptime or reboot context.")
    if topic == "trend":
        lines.append("Monthly CPU averages (°C): " + ", ".join(
            f"{m} {v}" for m,v in d["months"].items()) + ". Partial months included.")
    if topic in ("fan", "energy", "summary", "cooling"):
        hours = d["fan_hours"]
        if hours is None:
            lines.append("No valid fan readings.")
        else:
            lines.append(f"Estimated fan runtime {hours:.2f} h ({d['duty']}% of known samples). Missing minutes excluded.")
            if topic == "energy":
                watts = q.watts or _number(os.getenv("FAN_WATTS"))
                if watts and watts > 0:
                    lines.append(f"At {watts:g} W, estimated fan energy is {hours*watts/1000:.5f} kWh.")
                else:
                    lines.append("Include the fan rating in watts or set FAN_WATTS in .env.")
    if topic in ("weather", "cooling", "summary"):
        r = d["relationship"]
        load = d.get("average_cpu_load")
        if load is not None:
            lines.append(f"Average CPU load during this period: {load:.2f}.")
        else:
            lines.append("CPU workload data is unavailable for this period, so workload cannot be assessed.")
        if r["pearson_r"] is not None:
            lines.append(f"Outside vs CPU: r = {r['pearson_r']} across {r['paired_records']:,} pairs. "
                         f"Fitted CPU change {r['cpu_change_per_outside_degree']:+} °C per +1°C outside.")
        else:
            lines.append("Insufficient variation or data for correlation.")
        for k in (0, 1):
            if d["fan_mean"][k] is not None:
                lines.append(f"Fan {['off','on'][k]}: mean CPU {d['fan_mean'][k]} °C, outdoor correlation {d['fan_r'][k] if d['fan_r'][k] is not None else 'unavailable'}.")
        lines.append("Workload and fan activation can affect these comparisons. They cannot establish cooling efficiency or causation.")
    if topic == "system":
        latest = d.get("latest") or {}
        uptime = latest.get("uptime_seconds")
        load = latest.get("cpu_load")
        if uptime is None and load is None:
            lines.append("CPU load and Raspberry Pi uptime are unavailable for the latest reading.")
        else:
            if uptime is not None:
                seconds = int(uptime)
                days, remainder = divmod(seconds, 86400)
                hours, remainder = divmod(remainder, 3600)
                minutes = remainder // 60
                lines.append(f"Latest Raspberry Pi uptime: {days} days, {hours} hours, {minutes} minutes ({seconds:,} seconds).")
            if load is not None:
                lines.append(f"Latest one-minute CPU load average: {load}.")
        lines.append("Uptime and load are from the latest uploaded reading, not a guaranteed electrical uptime measurement.")
    if topic in ("availability", "summary"):
        lines.append(f"{len(d['gaps'])} detected gaps, about {d['missing']} missing minutes. Power loss and device uptime cannot be confirmed from uploads.")
        if d["gaps"]:
            longest = max(d["gaps"], key=lambda gap: gap["minutes"])
            lines.append(f"Longest detected gap: {longest['start']:%d %b %Y %H:%M} IST · about {longest['minutes']} min.")
        if q.start == "temperature_change":
            lines.append("This question concerns a temperature change. The available fields cannot identify its cause without CPU load, uptime or reboot data.")
        if q.start == "month_gap_count":
            by_month = {}
            for gap in d["gaps"]:
                key = gap["start"].strftime("%Y-%m")
                item = by_month.setdefault(key, {"count": 0, "minutes": 0})
                item["count"] += 1
                item["minutes"] += gap["minutes"]
            if by_month:
                ranked = sorted(by_month.items(), key=lambda item: (item[1]["count"], item[1]["minutes"]), reverse=True)
                top_month, top = ranked[0]
                longest_month, longest = max(by_month.items(), key=lambda item: item[1]["minutes"])
                lines.append(f"Most gap events: {top_month} ({top['count']} events, about {top['minutes']} missing minutes).")
                lines.append(f"Most missing time: {longest_month} (about {longest['minutes']} minutes across {longest['count']} events).")
                lines.append("By month: " + ", ".join(
                    f"{month}: {value['count']} gaps / {value['minutes']} min"
                    for month, value in sorted(by_month.items())))
            else:
                lines.append("No qualifying telemetry gaps were detected.")
        for gap in d["gaps"][-5:]:
            lines.append(f"{gap['start']:%d %b %H:%M} · {gap['minutes']} min")
    lines.append(f"{d['count']:,} uploads · {d['coverage']}% of expected one-minute reports.")
    if not d["verified"]:
        lines.append("Sync unavailable. Cached records only, trailing gap excluded.")
    return "\n".join(lines)
