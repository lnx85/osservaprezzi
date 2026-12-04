"""Opening hours of the stations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo

from osservaprezzi.models import OpeningHours

from .helpers import describe_hours

DAYS_AHEAD = 8

type Interval = tuple[datetime, datetime]


@dataclass(frozen=True)
class OpeningStatus:
    """Opening status of a station at a given time."""

    is_open: bool | None
    next_change: datetime | None


# Parse a time, where 24:00 means the end of the day
def parse_time(value: str, day: date, zone: tzinfo) -> datetime:
    hour, minute = (int(part) for part in value.split(":")[:2])
    if (hour, minute) == (24, 0):
        return datetime.combine(day + timedelta(days=1), time(), zone)
    return datetime.combine(day, time(hour, minute), zone)


# Index the hours by weekday: day 8 is not a day
def hours_by_weekday(opening_hours: list[OpeningHours]) -> dict[int, OpeningHours]:
    return {hours.day: hours for hours in opening_hours if 1 <= hours.day <= 7}


# Tell whether the station publishes the hours of at least one day
def has_hours(opening_hours: list[OpeningHours]) -> bool:
    days = hours_by_weekday(opening_hours).values()
    return any(describe_hours(hours) is not None for hours in days)


# Return the intervals of a day, or None when its hours are unknown
def day_intervals(
    hours: OpeningHours | None, day: date, zone: tzinfo
) -> list[Interval] | None:
    if hours is None or describe_hours(hours) is None:
        return None
    if hours.is_closed:
        return []
    start_of_day = datetime.combine(day, time(), zone)
    next_day = datetime.combine(day + timedelta(days=1), time(), zone)
    if hours.is_24h:
        return [(start_of_day, next_day)]
    if hours.is_continuous:
        slots = [(hours.continuous_open, hours.continuous_close)]
    else:
        slots = [
            (hours.morning_open, hours.morning_close),
            (hours.afternoon_open, hours.afternoon_close),
        ]
    intervals: list[Interval] = []
    try:
        for opening, closing in slots:
            if not opening or not closing:
                continue
            start = parse_time(opening, day, zone)
            end = parse_time(closing, day, zone)
            # Closing after midnight
            if end <= start:
                end = parse_time(closing, day + timedelta(days=1), zone)
            intervals.append((start, end))
    except ValueError:
        return None
    return intervals


# Join the intervals that follow one another, such as two 24-hour days
def join_intervals(intervals: list[Interval]) -> list[Interval]:
    joined: list[Interval] = []
    for start, end in sorted(intervals):
        if joined and start <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((start, end))
    return joined


# Return the opening status, where an unknown day hides what comes after it
def opening_status(
    opening_hours: list[OpeningHours], now: datetime, zone: tzinfo
) -> OpeningStatus:
    days = hours_by_weekday(opening_hours)
    today = now.astimezone(zone).date()
    intervals: list[Interval] = []
    known_until = datetime.combine(today, time(), zone)
    for offset in range(-1, DAYS_AHEAD):
        day = today + timedelta(days=offset)
        current = day_intervals(days.get(day.isoweekday()), day, zone)
        if current is None:
            if offset >= 0:
                break
            continue
        intervals += current
        if offset >= 0:
            known_until = datetime.combine(day + timedelta(days=1), time(), zone)

    joined = join_intervals(intervals)
    changes = [moment for interval in joined for moment in interval]
    upcoming = [moment for moment in changes if now < moment < known_until]
    if any(start <= now < end for start, end in joined):
        is_open = True
    else:
        is_open = False if now < known_until else None
    return OpeningStatus(is_open, min(upcoming, default=None))
