"""Haversine geographic distance helpers for transit lines and stops."""

from collections.abc import Sequence
from itertools import pairwise
from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_M = 6_371_008.8


def haversine_meters(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Return great-circle distance in meters between two (lon, lat) coordinates."""
    if lon1 == lon2 and lat1 == lat2:
        return 0.0
    lat1_rad, lon1_rad = radians(lat1), radians(lon1)
    lat2_rad, lon2_rad = radians(lat2), radians(lon2)
    dlat = lat2_rad - lat1_rad
    dlon = lon2_rad - lon1_rad
    a = sin(dlat / 2.0) ** 2 + cos(lat1_rad) * cos(lat2_rad) * sin(dlon / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * asin(min(1.0, sqrt(a)))


def polyline_length_km(points: Sequence[tuple[float, float]]) -> float:
    """Sum great-circle segment lengths along an ordered (lon, lat) polyline in kilometers."""
    if len(points) < 2:
        return 0.0
    total_m = sum(
        haversine_meters(start[0], start[1], end[0], end[1])
        for start, end in pairwise(points)
    )
    return total_m / 1000.0
