"""Business rules of the park, versioned per release.

Rules are a flat mapping of dotted keys to values. That keeps every release a
small change set that can be diffed, perturbed and explained generically, which
is what the spec generator, the planted bugs and the coverage checks rely on.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Mapping


class _Remove:
    """Sentinel: a release change that deletes a rule (e.g. a ride closes)."""

    def __repr__(self) -> str:
        return "REMOVE"


REMOVE = _Remove()

RIDE_NAMES = {
    "thunder_loop": "Thunder Loop",
    "pirate_splash": "Pirate Splash",
    "teacup_twirl": "Teacup Twirl",
    "dragon_drop": "Dragon Drop",
}


class Rules(Mapping[str, Any]):
    """Immutable flat rulebook for one release."""

    def __init__(self, data: Mapping[str, Any] | None = None) -> None:
        self._data = dict(data or {})

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        return f"Rules({len(self._data)} keys)"

    def with_changes(self, changes: Mapping[str, Any]) -> "Rules":
        data = dict(self._data)
        for key, value in changes.items():
            if value is REMOVE:
                data.pop(key, None)
            else:
                data[key] = value
        return Rules(data)

    def changed_since(self, older: "Rules | None") -> set[str]:
        """Keys that were added, removed or changed compared to ``older``."""
        if older is None:
            return set(self._data)
        keys = set(self._data) | set(older)
        return {k for k in keys if self._data.get(k, REMOVE) != older.get(k, REMOVE)}

    def rides(self) -> list[str]:
        return sorted(
            k.split(".")[1] for k in self._data if k.startswith("ride.") and k.endswith(".min_height_cm")
        )


@dataclass(frozen=True)
class Release:
    number: int
    name: str
    story: str
    changes: Mapping[str, Any]
    build_points: int
    notes: tuple[str, ...] = field(default_factory=tuple)


BASE_RULES: dict[str, Any] = {
    # Ticketing (prices in euro cents)
    "ticket.adult_price": 4500,
    "ticket.child_price": 3000,
    "ticket.free_under_age": 3,
    "ticket.child_max_age": 11,
    "ticket.senior_min_age": 65,
    "ticket.senior_discount_pct": 20,
    "ticket.group_min_size": 10,
    "ticket.group_discount_pct": 10,
    "ticket.max_group_size": 40,
    "ticket.discounts_stack": False,
    "ticket.weekend_surcharge_pct": 0,
    "ticket.twilight_from_hour": None,
    "ticket.twilight_discount_pct": 50,
    # Opening hours
    "park.open_hour": 9,
    "park.last_entry_hour": 20,
    # Rides
    "ride.thunder_loop.min_height_cm": 120,
    "ride.thunder_loop.accompanied_min_cm": None,
    "ride.thunder_loop.max_wind_kmh": 50,
    "ride.pirate_splash.min_height_cm": 100,
    "ride.pirate_splash.accompanied_min_cm": 90,
    "ride.pirate_splash.max_wind_kmh": 60,
    "ride.teacup_twirl.min_height_cm": 95,
    "ride.teacup_twirl.accompanied_min_cm": 80,
    "ride.teacup_twirl.max_wind_kmh": None,
    # Refunds
    "refund.full_hours": 48,
    "refund.partial_hours": 24,
    "refund.partial_pct": 50,
    "refund.admin_fee_cents": 0,
    "refund.weather_full_refund": True,
}

RELEASES: tuple[Release, ...] = (
    Release(
        1,
        "Grand Opening",
        "The park opens its gates. Everything is new: ticketing, ride access and refunds all ship at once.",
        BASE_RULES,
        build_points=10,
    ),
    Release(
        2,
        "Summer Rush",
        "School holidays. The board wants families and groups in, the Safety Officer tightened a ride, "
        "and Finance is tired of generous refunds.",
        {
            "ticket.child_max_age": 12,
            "ticket.group_min_size": 8,
            "ticket.weekend_surcharge_pct": 10,
            "park.last_entry_hour": 21,
            "ride.thunder_loop.min_height_cm": 122,
            "refund.partial_pct": 25,
        },
        build_points=8,
    ),
    Release(
        3,
        "Halloween Nights",
        "Late opening, a brand-new ride and an evening ticket. Seniors are redefined, and refunds now carry a fee.",
        {
            "ticket.twilight_from_hour": 16,
            "ticket.senior_min_age": 67,
            "ticket.group_discount_pct": 15,
            "park.last_entry_hour": 22,
            "refund.admin_fee_cents": 200,
            "ride.thunder_loop.max_wind_kmh": 45,
            "ride.dragon_drop.min_height_cm": 130,
            "ride.dragon_drop.accompanied_min_cm": None,
            "ride.dragon_drop.max_wind_kmh": 40,
        },
        build_points=10,
    ),
    Release(
        4,
        "Winter Wonderland",
        "Short days and a water ride that cannot run in winter. Marketing finally gets stacking discounts.",
        {
            "ticket.discounts_stack": True,
            "ticket.free_under_age": 4,
            "ticket.weekend_surcharge_pct": 15,
            "ticket.twilight_from_hour": 15,
            "park.last_entry_hour": 18,
            "ride.pirate_splash.min_height_cm": REMOVE,
            "ride.pirate_splash.accompanied_min_cm": REMOVE,
            "ride.pirate_splash.max_wind_kmh": REMOVE,
        },
        build_points=8,
    ),
)


def release(number: int) -> Release:
    if not 1 <= number <= len(RELEASES):
        raise ValueError(f"release must be between 1 and {len(RELEASES)}")
    return RELEASES[number - 1]


def rules_for(number: int, extra: Mapping[int, Mapping[str, Any]] | None = None) -> Rules:
    """Cumulative rulebook for release ``number``.

    ``extra`` holds rule changes that happened during play (for example a
    mid-sprint price change that the team accepted), keyed by release.
    """
    rules = Rules()
    for rel in RELEASES[:number]:
        rules = rules.with_changes(rel.changes)
        if extra and rel.number in extra:
            rules = rules.with_changes(extra[rel.number])
    return rules
