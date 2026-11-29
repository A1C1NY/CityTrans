"""Unit tests for geographic distance and transit service-hour helpers."""

from datetime import time

import pytest

from app.core.service_hours import (
    is_operating_at_hour,
    is_overnight,
    line_operating_status,
)
from app.geo.distance import haversine_meters, polyline_length_km


def test_haversine_meters_and_polyline_length() -> None:
    assert haversine_meters(121.47, 31.23, 121.47, 31.23) == 0.0
    # ~0.01 deg latitude at Shanghai is roughly 1.11 km
    dist = haversine_meters(121.50, 31.20, 121.50, 31.21)
    assert 1100.0 <= dist <= 1125.0

    assert polyline_length_km([]) == 0.0
    assert polyline_length_km([(121.50, 31.20)]) == 0.0
    length = polyline_length_km([(121.50, 31.20), (121.50, 31.21), (121.50, 31.22)])
    assert 2.20 <= length <= 2.25


def test_service_hours_day_and_overnight_schedules() -> None:
    assert not is_overnight(time(5, 30), time(22, 30))
    assert is_overnight(time(23, 30), time(4, 30))

    # Day line: 05:30 - 22:30
    assert not is_operating_at_hour(time(5, 30), time(22, 30), 4)
    assert is_operating_at_hour(time(5, 30), time(22, 30), 5)
    assert is_operating_at_hour(time(5, 30), time(22, 30), 22)
    assert not is_operating_at_hour(time(5, 30), time(22, 30), 23)

    # Overnight line: 23:30 - 04:30
    assert is_operating_at_hour(time(23, 30), time(4, 30), 23)
    assert is_operating_at_hour(time(23, 30), time(4, 30), 0)
    assert is_operating_at_hour(time(23, 30), time(4, 30), 4)
    assert not is_operating_at_hour(time(23, 30), time(4, 30), 12)

    with pytest.raises(ValueError):
        is_operating_at_hour(time(6, 0), time(22, 0), 24)


def test_line_operating_status_transitions() -> None:
    assert line_operating_status(None, time(22, 0), time(10, 0)) == "unknown"
    assert line_operating_status(time(6, 0), time(22, 0), time(10, 0)) == "operating"
    assert line_operating_status(time(6, 0), time(22, 0), time(21, 35)) == "closing_soon"
    assert line_operating_status(time(6, 0), time(22, 0), time(22, 1)) == "closed"

    # Overnight line 23:30 - 04:30
    assert line_operating_status(time(23, 30), time(4, 30), time(23, 45)) == "operating"
    assert line_operating_status(time(23, 30), time(4, 30), time(4, 10)) == "closing_soon"
    assert line_operating_status(time(23, 30), time(4, 30), time(14, 0)) == "closed"
