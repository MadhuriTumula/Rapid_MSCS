"""Road speeds and travel times.

OSMnx supplies the driving graph and edge lengths. This module chooses a
speed for each edge and converts that speed to travel time. A missing maxspeed
uses a configured fallback. The result is an estimate, not a traffic measurement.
Straight-line distance is not used.
"""

import math
import re

from utils.exceptions import ProjectError

_MPH_TO_KPH = 1.609344
_NUMBER = re.compile(r"(\d+(?:\.\d+)?)")


def parse_maxspeed_kph(value: object) -> float | None:
    """Parse an OSM maxspeed tag into kilometers per hour.

    Multiple numbers use the smallest parseable speed. Tags such as ``signals``
    that contain no number return ``None``.
    """
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        parsed = [parse_maxspeed_kph(item) for item in value]
        speeds = [item for item in parsed if item is not None]
        return min(speeds) if speeds else None
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    text = str(value).strip().lower()
    if text == "":
        return None
    numbers = [float(match) for match in _NUMBER.findall(text)]
    if not numbers:
        return None
    speed = min(numbers)
    if "mph" in text:
        speed *= _MPH_TO_KPH
    if speed <= 0:
        return None
    return speed


def fallback_speed_kph(highway: object, speeds: dict[str, float]) -> float:
    """Choose the configured fallback for a highway class."""
    if "default" not in speeds:
        raise ProjectError("fallback speeds must include default")
    classes: list[str]
    if isinstance(highway, str):
        classes = [highway]
    elif isinstance(highway, (list, tuple)):
        classes = [item for item in highway if isinstance(item, str)]
    else:
        classes = []
    for name in classes:
        if name in speeds:
            return speeds[name]
    return speeds["default"]


def travel_time_seconds(length_meters: float, speed_kph: float) -> float:
    """Convert length and speed to travel time. Both inputs must be positive."""
    if length_meters <= 0 or speed_kph <= 0 or math.isnan(length_meters) or math.isnan(speed_kph):
        raise ProjectError("travel time requires a positive length and speed")
    return length_meters / (speed_kph * 1000.0 / 3600.0)


def edge_speed_and_time(
    length_meters: object,
    maxspeed: object,
    highway: object,
    speeds: dict[str, float],
) -> tuple[float | None, str, float | None]:
    """Return speed in kph, the speed source, and travel time in seconds."""
    try:
        length = float(length_meters)
    except (TypeError, ValueError):
        return None, "missing_length", None
    if length <= 0:
        return None, "missing_length", None
    parsed = parse_maxspeed_kph(maxspeed)
    if parsed is not None:
        return parsed, "osm_maxspeed", travel_time_seconds(length, parsed)
    speed = fallback_speed_kph(highway, speeds)
    return speed, "assumed_fallback", travel_time_seconds(length, speed)
