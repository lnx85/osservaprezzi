"""Helper functions."""

from __future__ import annotations

import re

from osservaprezzi.models import Fuel, OpeningHours, Station

from .const import FUELS_BY_WEIGHT

WEIGHT_NAMES = re.compile(r"metano|\b(l-gnc|gnc|gnl|lng|cng)\b", re.IGNORECASE)


# Make brand names comparable: endpoints write them differently
def normalize_brand(brand: str | None) -> str:
    return re.sub(r"[\W_]", "", brand or "").lower()


# Return the key that identifies a fuel within a station
def fuel_key(fuel: Fuel) -> str:
    return f"{fuel.fuel_id}_{'self' if fuel.is_self else 'served'}"


# Return the unit of a price: gases are sold by weight
def fuel_unit(fuel: Fuel) -> str:
    by_weight = fuel.fuel_id in FUELS_BY_WEIGHT or WEIGHT_NAMES.search(fuel.name)
    return "€/kg" if by_weight else "€/L"


# Index the fuels of a station by key, keeping the most recent price
def fuels_by_key(station: Station) -> dict[str, Fuel]:
    fuels: dict[str, Fuel] = {}
    for fuel in station.fuels:
        key = fuel_key(fuel)
        current = fuels.get(key)
        if current is None or (
            fuel.validity_date is not None
            and (
                current.validity_date is None
                or fuel.validity_date > current.validity_date
            )
        ):
            fuels[key] = fuel
    return fuels


# Suggest a readable name, since many stations are only called with a code
def suggested_name(station: Station) -> str:
    name = (station.name or "").strip()
    if name and not name.isdigit():
        return name
    street = (station.address or "").split(" - ")[0].strip()
    parts = [part for part in ((station.brand or "").strip(), street) if part]
    return " ".join(parts) or name or str(station.id)


# Describe the opening hours of a day, or return None when they are unknown
def describe_hours(hours: OpeningHours) -> str | None:
    if hours.is_closed:
        return "closed"
    if hours.is_24h:
        return "open_24h"
    if hours.is_unknown:
        return None
    if hours.is_continuous:
        slots = [(hours.continuous_open, hours.continuous_close)]
    else:
        slots = [
            (hours.morning_open, hours.morning_close),
            (hours.afternoon_open, hours.afternoon_close),
        ]
    text = ", ".join(f"{start}-{end}" for start, end in slots if start and end)
    return text or None
