from integrations.thingspeak import fetch_latest_telemetry

def main():

    print("Connecting to ThingSpeak...")

    feeds = fetch_latest_telemetry(results=10)

    if not feeds:
        print("No telemetry records found.")
        return

    print(f"\nRetrieved {len(feeds)} records\n")

    latest = feeds[-1]

    print("LATEST TELEMETRY")
    print("-------------------------")

    for key, value in latest.items():

        if key.startswith("field"):
            print(f"{key}: {value}")

    print(f"Recorded at: {latest['created_at']}")


if __name__ == "__main__":
    main()