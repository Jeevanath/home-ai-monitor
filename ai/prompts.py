def create_health_prompt(telemetry, temperature_analysis, fan_analysis, history=None):
    context = ""
    if history:
        gaps = history["possible_power_cuts"]
        ongoing = bool(gaps and gaps[-1]["resumed"] is None)
        context = f"""
Last {history['period_hours']}h: {history['records']} readings.
CPU min/mean/max °C: {history['minimum']} / {history['average']} / {history['maximum']}.
Outside vs CPU: {history['outside_analysis']}.
By fan state (0 off, 1 on): {history['by_fan']}.
Detected telemetry gaps: {len(gaps)}, estimated missing minutes: {history['estimated_gap_minutes']}.
Upload interruption ongoing: {ongoing}. Current health unknown if ongoing.
"""
    return f"""Last observed Raspberry Pi CPU: {telemetry['cpu_temperature']} °C
CPU load: {telemetry.get('cpu_load', 'unavailable')}; uptime seconds: {telemetry.get('uptime_seconds', 'unavailable')}.
({temperature_analysis['status']}). Fan: {fan_analysis['status']}.
Outside: {telemetry['outside_temperature']} °C. Humidity: {telemetry['humidity']}%.
{context}
Choose the most useful next action for this system.
check_uploads investigates missing data, check_cooling reviews fan activity at
temperature peaks, measure_load investigates temperature correlations and
monitor continues routine observation. Gaps have unknown cause.
"""
