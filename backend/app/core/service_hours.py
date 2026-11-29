"""Service-hour evaluation helpers handling day and overnight transit schedules."""

from datetime import time
from typing import Literal

OperatingStatus = Literal["operating", "closing_soon", "closed", "unknown"]


def _to_minutes(value: time) -> int:
    return value.hour * 60 + value.minute


def is_overnight(first: time, last: time) -> bool:
    """Return True when last departure wraps past midnight."""
    return _to_minutes(last) < _to_minutes(first)


def is_operating_at_hour(first: time, last: time, hour: int) -> bool:
    """Return True if a line with [first, last] overlaps [hour:00, hour:59]."""
    if not 0 <= hour <= 23:
        raise ValueError("hour 必须位于 0 到 23 之间")
    hour_start = hour * 60
    hour_end = hour_start + 59
    first_min = _to_minutes(first)
    last_min = _to_minutes(last)
    if last_min >= first_min:
        return hour_end >= first_min and hour_start <= last_min
    # Overnight line spans [first_min, 1439] and [0, last_min].
    return hour_end >= first_min or hour_start <= last_min


def line_operating_status(
    first: time | None,
    last: time | None,
    current: time,
    *,
    closing_soon_minutes: int = 30,
) -> OperatingStatus:
    """Classify current operating status from first/last departure times."""
    if first is None or last is None:
        return "unknown"

    first_min = _to_minutes(first)
    last_min = _to_minutes(last)
    now_min = _to_minutes(current)

    if last_min >= first_min:
        if not (first_min <= now_min <= last_min):
            return "closed"
        remaining = last_min - now_min
    else:
        if now_min >= first_min:
            remaining = (1440 - now_min) + last_min
        elif now_min <= last_min:
            remaining = last_min - now_min
        else:
            return "closed"

    return "closing_soon" if remaining <= closing_soon_minutes else "operating"
