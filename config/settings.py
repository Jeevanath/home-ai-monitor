import os
from dotenv import load_dotenv

load_dotenv()

# Ollama
OLLAMA_HOST = os.getenv(
    "OLLAMA_HOST",
    "http://localhost:11434"
)

OLLAMA_MODEL = os.getenv(
    "OLLAMA_MODEL",
    "qwen3:4b"
)

# ThingSpeak
THINGSPEAK_CHANNEL_ID = os.getenv("THINGSPEAK_CHANNEL_ID")
THINGSPEAK_READ_API_KEY = os.getenv("THINGSPEAK_READ_API_KEY")

# Database
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:///./data/monitoring.db"
)

# Application
APP_NAME = "Home AI Monitor"
TELEMETRY_INTERVAL = 60

# Display metadata for the monitored home. Weather notifications are based on
# the weather values uploaded by the Raspberry Pi for this location.
LOCATION_NAME = os.getenv("LOCATION_NAME", "Sethuvalai, Vellore")
WIZ_RPI_URL = os.getenv("WIZ_RPI_URL", "")
LIGHTS_USERNAME = os.getenv("LIGHTS_USERNAME", "")
LIGHTS_PASSWORD = os.getenv("LIGHTS_PASSWORD", "")
TANK_API_URL = os.getenv("TANK_API_URL", "")
JELLYFIN_URL = os.getenv("JELLYFIN_URL", "")
JELLYFIN_API_KEY = os.getenv("JELLYFIN_API_KEY", "")
JELLYFIN_CONTAINER_NAME = os.getenv("JELLYFIN_CONTAINER_NAME", "jellyfin")
# Comma-separated host paths. The first entry is used for the headline storage card.
MONITORED_STORAGE_PATHS = [p.strip() for p in os.getenv("MONITORED_STORAGE_PATHS", "/").split(",") if p.strip()]
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin")
TESTER_USERNAME = os.getenv("TESTER_USERNAME", "test")
TESTER_PASSWORD = os.getenv("TESTER_PASSWORD", "test")
