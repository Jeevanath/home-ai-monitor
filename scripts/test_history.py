from analytics.history import get_temperature_history


def main():
    history = get_temperature_history(hours=24)
    print("\nTEMPERATURE HISTORY (24 hours, °C)")
    for key in ("records", "minimum", "maximum", "average", "oldest_reading", "latest_reading"):
        print(f"{key}: {history[key]}")
    print("Last measured CPU temperature:", history["current"])

    stats = history["outside_analysis"]
    print("\nOUTSIDE AND CPU TEMPERATURE")
    print("Paired readings:", stats["paired_records"])
    if stats["cpu_change_per_outside_degree"] is not None:
        print("Fitted CPU change per +1°C outside:", stats["cpu_change_per_outside_degree"], "°C")
    if stats["pearson_r"] is not None:
        print("Pearson correlation:", stats["pearson_r"])
        print("Association only. CPU load and fan activity can also affect temperature.")
    else:
        print("Correlation requires at least three pairs and variation in both temperatures.")

    for state, group in history["by_fan"].items():
        print("Fan", "ON" if state == "1" else "OFF",
              "- pairs:", group["paired_records"], "Pearson r:", group["pearson_r"])

    print("\nTELEMETRY GAPS (possible power cuts or upload failures)")
    print("Uploads:", history["telemetry_records"], " Last upload:", history["last_upload"])
    if not history["window_start_verified"]:
        print("Coverage before the first available upload is unknown.")
    for gap in history["possible_power_cuts"]:
        print(gap["first_expected"], "to", gap["resumed"] or "ongoing",
              "-", gap["estimated_missing_minutes"], "estimated missing minutes")
    print("Estimated minutes in detected gaps:", history["estimated_gap_minutes"])


if __name__ == "__main__":
    main()
