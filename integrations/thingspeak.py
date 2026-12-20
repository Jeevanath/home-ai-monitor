import requests

from config.settings import THINGSPEAK_CHANNEL_ID, THINGSPEAK_READ_API_KEY

BASE_URL = "https://api.thingspeak.com"


def read_channel(**params):
    if not THINGSPEAK_CHANNEL_ID:
        raise ValueError("ThingSpeak Channel ID is missing")
    url = f"{BASE_URL}/channels/{THINGSPEAK_CHANNEL_ID}/feeds.json"
    try:
        response = requests.get(
            url, params=dict(params, api_key=THINGSPEAK_READ_API_KEY), timeout=45
        )
        response.raise_for_status()
        data = response.json()
    except requests.RequestException:
        raise RuntimeError("ThingSpeak request failed") from None
    if not isinstance(data, dict) or not isinstance(data.get("feeds"), list):
        raise RuntimeError("Invalid ThingSpeak response")
    return data


def fetch_latest_telemetry(results=10):
    return read_channel(results=results)["feeds"]
