def estimate_energy(power_watts, operating_hours):

    if power_watts < 0 or operating_hours < 0:
        raise ValueError("Power and operating hours cannot be negative")

    energy_wh = power_watts * operating_hours

    return {
        "power_watts": power_watts,
        "operating_hours": operating_hours,
        "energy_wh": energy_wh,
        "energy_kwh": energy_wh / 1000
    }