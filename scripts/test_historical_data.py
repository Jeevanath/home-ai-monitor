from integrations.thingspeak import fetch_latest_telemetry

def main():
    print("Fetching historical telemetry from ThingSpeak...")

    feeds = fetch_latest_telemetry(results=8000)

    print(f"\nTotal records received: {len(feeds)}")

    if not feeds:
        print("No historical data found.")
        return

    print("\nOLDEST RECORD:")
    print(feeds[0])

    print("\nLATEST RECORD:")
    print(feeds[-1])

if __name__ == "__main__":
    main()