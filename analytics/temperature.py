def analyse_temperature(temperature):

    if temperature is None:
        return {
            "status": "UNKNOWN",
            "message": "Temperature reading unavailable"
        }

    if temperature >= 80:
        status = "CRITICAL"
        message = "CPU temperature is critically high"

    elif temperature >= 70:
        status = "WARNING"
        message = "CPU temperature is elevated"

    elif temperature >= 60:
        status = "MODERATE"
        message = "CPU temperature is moderately elevated"

    else:
        status = "NORMAL"
        message = "CPU temperature is within the configured range"

    return {
        "temperature": temperature,
        "status": status,
        "message": message
    }