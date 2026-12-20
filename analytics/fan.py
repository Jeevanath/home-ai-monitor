def analyse_fan(fan_status):

    if fan_status is None:
        return {
            "status": "UNKNOWN",
            "message": "Fan status unavailable"
        }

    if fan_status == 1:
        return {
            "status": "ON",
            "message": "Cooling fan is operating"
        }

    return {
        "status": "OFF",
        "message": "Cooling fan is not operating"
    }