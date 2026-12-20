from datetime import datetime, timezone

from analytics.history import summarize_history
from database.archive import load_window
from integrations.telemetry_parser import parse_telemetry

from ai.assistant import analyse_system


def main():

    print("\n================================")
    print("       HOME AI MONITOR")
    print("================================")

    # Fetch latest telemetry from ThingSpeak
    print("\nFetching Raspberry Pi telemetry...")

    try:
        feeds = load_window(24, datetime.now(timezone.utc))
    except RuntimeError as error:
        print(f"Sync failed: {error}. Cannot assess current availability.")
        return

    if not feeds:
        print("No telemetry available.")
        return

    # Parse telemetry
    telemetry = parse_telemetry(feeds[-1])

    history = summarize_history(feeds, 24, datetime.now(timezone.utc))
    print("24h CPU min/mean/max (°C):", history["minimum"], history["average"], history["maximum"])
    print("Outside vs CPU:", history["outside_analysis"])
    r = history["outside_analysis"]["pearson_r"]
    if r is not None and r != 0:
        direction = "lower" if r < 0 else "higher"
        print(f"Warmer outdoor readings coincided with {direction} CPU temperatures on average. Cause unknown.")
    print("Telemetry gaps:", len(history["possible_power_cuts"]),
          "Estimated missing minutes:", history["estimated_gap_minutes"])
    if history["possible_power_cuts"] and not history["possible_power_cuts"][-1]["resumed"]:
        print("Upload gap ongoing. Current device health unknown.")
    elif history["possible_power_cuts"]:
        print("All detected gaps ended. Cause unknown.")
    print("\nLAST OBSERVED TELEMETRY")
    print("--------------------------------")

    for key, value in telemetry.items():
        print(f"{key}: {value}")

    # AI analysis
    print("\nRunning AI health analysis...")

    result = analyse_system(telemetry, history)

    print("\nTEMPERATURE ANALYSIS")
    print("--------------------------------")
    print(result["temperature"])

    print("\nFAN ANALYSIS")
    print("--------------------------------")
    print(result["fan"])

    print("\nAI RECOMMENDATION")
    print("--------------------------------")
    print(result["ai_report"] or "AI report unavailable.")

    print("\n================================")
    print("       MONITORING COMPLETE")
    print("================================")


if __name__ == "__main__":
    main()