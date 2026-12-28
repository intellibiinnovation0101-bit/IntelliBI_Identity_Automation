"""One weather reading per branch per day, fetched by the nightly job only (never while a page is loading) and kept in the identity database.
The provider is a setting: 'off' (default) uses none, 'open-meteo' calls api.open-meteo.com. Note: Open-Meteo's free service is for
non-commercial use; a commercial plan or another licensed provider is needed before it is switched on for the company."""
import json
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Optional


def classify(tmax: Optional[float], rain_prob: Optional[float], rain_mm: Optional[float]) -> str:
    if (rain_prob is not None and rain_prob >= 60) or (rain_mm is not None and rain_mm >= 2):
        return "rain"
    if tmax is not None and tmax >= 35:
        return "hot"
    if tmax is not None and tmax <= 26:
        return "cool"
    return "sunny"


def open_meteo(lat: float, lon: float, iso_day: str) -> Optional[Dict[str, Any]]:
    q = urllib.parse.urlencode({"latitude": lat, "longitude": lon, "timezone": "Asia/Kolkata", "start_date": iso_day, "end_date": iso_day,
                                "daily": "temperature_2m_max,precipitation_probability_max,precipitation_sum"})
    try:
        with urllib.request.urlopen("https://api.open-meteo.com/v1/forecast?" + q, timeout=8) as r:      # nosec - fixed https host
            d = json.loads(r.read().decode())["daily"]
        tmax, prob, mm = d["temperature_2m_max"][0], d["precipitation_probability_max"][0], d["precipitation_sum"][0]
    except Exception:
        return None
    return {"cond": classify(tmax, prob, mm), "tmax": tmax}


PROVIDERS: Dict[str, Callable[[float, float, str], Optional[Dict[str, Any]]]] = {"open-meteo": open_meteo}
