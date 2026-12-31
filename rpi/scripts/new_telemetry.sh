#!/usr/bin/env bash

# Raspberry Pi fan, weather and telemetry monitor
# Sends one ThingSpeak record every minute.

set -u
set -o pipefail

ENV_FILE="/etc/home-ai-monitor.env"

if [ ! -r "$ENV_FILE" ]; then
    echo "Cannot read $ENV_FILE"
    exit 1
fi

set -a
source "$ENV_FILE"
set +a

LAT="12.9165"
LON="79.1325"
INTERVAL=60
TEMP_ON=50
TEMP_OFF=30
GPIO_PIN=14
LOGFILE="/home/jeeva/fan.log"
PINCTRL="/usr/bin/pinctrl"
WEATHER_REFRESH_SECONDS=600

FAN_STATE=0
WEATHER_TEMP=""
WEATHER_HUMIDITY=""
WEATHER_FEELS_LIKE=""
WEATHER_CONDITION="Unavailable"
LAST_WEATHER_UPDATE=0

log_message() {
    local message
    message="$(date '+%Y-%m-%d %H:%M:%S') - $*"
    echo "$message" | tee -a "$LOGFILE"
}

set_fan() {
    local requested_state="$1"
    if [ "$requested_state" -eq 1 ]; then
        "$PINCTRL" set "$GPIO_PIN" dh
    else
        "$PINCTRL" set "$GPIO_PIN" dl
    fi
    FAN_STATE="$requested_state"
}

shutdown_fan() {
    if [ "$FAN_STATE" -eq 1 ]; then
        "$PINCTRL" set "$GPIO_PIN" dl || true
        FAN_STATE=0
        log_message "Fan OFF during shutdown"
    fi
}

trap shutdown_fan EXIT INT TERM

mkdir -p "$(dirname "$LOGFILE")"
log_message "Starting fan and telemetry monitor"
sleep 5

if [ ! -x "$PINCTRL" ]; then
    log_message "ERROR: pinctrl not found at $PINCTRL"
    exit 1
fi

if ! command -v curl >/dev/null 2>&1; then
    log_message "ERROR: curl is required"
    exit 1
fi

if ! command -v jq >/dev/null 2>&1; then
    log_message "ERROR: jq is required"
    exit 1
fi

"$PINCTRL" set "$GPIO_PIN" op
set_fan 0
log_message "GPIO ${GPIO_PIN} initialized with fan OFF"

update_weather() {
    local now response
    now="$(date +%s)"

    if [ $((now - LAST_WEATHER_UPDATE)) -lt "$WEATHER_REFRESH_SECONDS" ]; then
        return 0
    fi

    response="$(curl --fail --silent --show-error --max-time 15 \
        "https://api.openweathermap.org/data/2.5/weather?lat=${LAT}&lon=${LON}&appid=${WEATHER_API_KEY}&units=metric")"

    if [ $? -ne 0 ] || [ -z "$response" ]; then
        WEATHER_TEMP=""
        WEATHER_HUMIDITY=""
        WEATHER_FEELS_LIKE=""
        WEATHER_CONDITION="Unavailable"
        log_message "Weather API unavailable"
        return 1
    fi

    WEATHER_TEMP="$(echo "$response" | jq -r '.main.temp // empty')"
    WEATHER_HUMIDITY="$(echo "$response" | jq -r '.main.humidity // empty')"
    WEATHER_FEELS_LIKE="$(echo "$response" | jq -r '.main.feels_like // empty')"
    WEATHER_CONDITION="$(echo "$response" | jq -r '.weather[0].main // "Unavailable"')"

    if [ -z "$WEATHER_TEMP" ] || [ -z "$WEATHER_HUMIDITY" ] || [ -z "$WEATHER_FEELS_LIKE" ]; then
        WEATHER_TEMP=""
        WEATHER_HUMIDITY=""
        WEATHER_FEELS_LIKE=""
        WEATHER_CONDITION="Unavailable"
        log_message "Weather response did not contain complete readings"
        return 1
    fi

    LAST_WEATHER_UPDATE="$now"
    log_message "Weather updated: ${WEATHER_TEMP}°C, ${WEATHER_HUMIDITY}% humidity, ${WEATHER_CONDITION}"
    return 0
}

while true; do
    hour=$((10#$(date +%H)))

    if [ "$hour" -ge 7 ] && [ "$hour" -lt 22 ]; then
        SCHEDULE_ON=1
    else
        SCHEDULE_ON=0
    fi

    TEMP_RAW="$(cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null || echo 0)"

    if [[ "$TEMP_RAW" =~ ^[0-9]+$ ]] && [ "$TEMP_RAW" -gt 0 ]; then
        TEMP_C=$((TEMP_RAW / 1000))
    else
        TEMP_C=""
        log_message "CPU temperature unavailable"
    fi

    if [ "$SCHEDULE_ON" -eq 1 ] && [ -n "$TEMP_C" ]; then
        if [ "$TEMP_C" -ge "$TEMP_ON" ] && [ "$FAN_STATE" -eq 0 ]; then
            set_fan 1
            log_message "Fan ON: CPU temperature ${TEMP_C}°C"
        elif [ "$TEMP_C" -le "$TEMP_OFF" ] && [ "$FAN_STATE" -eq 1 ]; then
            set_fan 0
            log_message "Fan OFF: CPU temperature ${TEMP_C}°C"
        fi
    elif [ "$SCHEDULE_ON" -eq 0 ] && [ "$FAN_STATE" -eq 1 ]; then
        set_fan 0
        log_message "Fan OFF: outside operating schedule"
    fi

    update_weather || true

    CPU_LOAD="$(awk '{print $1}' /proc/loadavg 2>/dev/null || echo "")"
    UPTIME_SECONDS="$(cut -d. -f1 /proc/uptime 2>/dev/null || echo "")"
    RAM_USED_PERCENT="$(free | awk '/Mem:/ {printf "%.1f", ($3/$2)*100}' 2>/dev/null || echo "")"

    UPDATE_RESPONSE="$(curl --fail --silent --show-error --max-time 15 --get \
        "https://api.thingspeak.com/update" \
        --data-urlencode "api_key=${THINGSPEAK_KEY}" \
        --data-urlencode "field1=${TEMP_C}" \
        --data-urlencode "field2=${FAN_STATE}" \
        --data-urlencode "field3=${WEATHER_TEMP}" \
        --data-urlencode "field4=${WEATHER_HUMIDITY}" \
        --data-urlencode "field5=${WEATHER_FEELS_LIKE}" \
        --data-urlencode "field6=${WEATHER_CONDITION}" \
        --data-urlencode "field7=${CPU_LOAD}" \
        --data-urlencode "field8=${UPTIME_SECONDS}" \
        --data-urlencode "field9=${RAM_USED_PERCENT}")"

    if [ $? -ne 0 ] || [ -z "$UPDATE_RESPONSE" ] || [ "$UPDATE_RESPONSE" = "0" ]; then
        log_message "ThingSpeak upload failed"
    else
        log_message "Telemetry uploaded: entry ${UPDATE_RESPONSE}"
    fi

    sleep "$INTERVAL"
done
