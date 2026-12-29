"""Weather from Open-Meteo, which is free and needs no account."""
import requests

API_URL = "https://api.open-meteo.com/v1/forecast"
PLACES_URL = "https://geocoding-api.open-meteo.com/v1/search"

_CURRENT_FIELDS = "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code,apparent_temperature"
_DAILY_FIELDS = "temperature_2m_max,temperature_2m_min,weather_code"


def fetch_forecast(latitude, longitude, days: int = 5) -> dict | None:
    """Current conditions plus a daily forecast. None if Open-Meteo refused the request."""
    response = requests.get(API_URL, params={
        "latitude": latitude,
        "longitude": longitude,
        "current": _CURRENT_FIELDS,
        "daily": _DAILY_FIELDS,
        "temperature_unit": "fahrenheit",
        "wind_speed_unit": "mph",
        "timezone": "auto",
        "forecast_days": days,
    }, timeout=10)
    return response.json() if response.status_code == 200 else None
