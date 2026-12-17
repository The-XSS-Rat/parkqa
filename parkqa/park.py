"""The system under test: the park's ticketing, ride access and refund logic.

Every function takes the release's :class:`~parkqa.rules.Rules` and an
optional set of bug ids. With no bugs it is the oracle (the truth for that
release). With bugs switched on it behaves like the build the developers
actually shipped. The bugs are listed and explained in :mod:`parkqa.bugs`.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from typing import Any, Mapping

from .rules import Rules

DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
WEEKEND = frozenset({"SAT", "SUN"})
INVALID = "INVALID"
RIDE_DECISIONS = ("ALLOWED", "DENIED_HEIGHT", "DENIED_NEEDS_ADULT", "CLOSED_WIND", INVALID)

# The configuration a forgotten code path still carries after a ride is removed.
_LEGACY_RIDES = {"pirate_splash": (100, 90, 60)}

Bugs = frozenset


class InvalidInput(ValueError):
    """The request is outside what the park accepts; the system must refuse it."""


def _money(amount: Decimal, bugs: frozenset[str]) -> int:
    rounding = ROUND_DOWN if "TKT-ROUNDING" in bugs else ROUND_HALF_UP
    return int(amount.quantize(Decimal(1), rounding=rounding))


def price_ticket(
    rules: Rules,
    *,
    age: int,
    group_size: int = 1,
    day: str = "MON",
    arrival_hour: int = 10,
    bugs: frozenset[str] = frozenset(),
) -> int:
    """Price of one day ticket, in euro cents."""
    if age < 0 and "TKT-NEGATIVE-AGE" in bugs:
        return 0
    if not 0 <= age <= 120:
        raise InvalidInput("age must be between 0 and 120")
    if not 1 <= group_size <= rules["ticket.max_group_size"]:
        raise InvalidInput("group size out of range")
    if day not in DAYS:
        raise InvalidInput("unknown day")
    last_entry = rules["park.last_entry_hour"] + (1 if "TKT-LAST-ENTRY" in bugs else 0)
    if not rules["park.open_hour"] <= arrival_hour <= last_entry:
        raise InvalidInput("the park does not admit guests at that hour")

    free_under = rules["ticket.free_under_age"]
    is_free = age <= free_under if "TKT-FREE-BOUNDARY" in bugs else age < free_under
    if is_free:
        return 0

    child_max = 11 if "TKT-CHILD-STALE" in bugs else rules["ticket.child_max_age"]
    is_child = age < child_max if "TKT-CHILD-BOUNDARY" in bugs else age <= child_max
    child_price = 3000 if "TKT-PRICE-STALE" in bugs else rules["ticket.child_price"]
    price = Decimal(child_price if is_child else rules["ticket.adult_price"])

    surcharge = rules["ticket.weekend_surcharge_pct"]
    surcharge_days = {"SAT"} if "TKT-WEEKEND-SAT-ONLY" in bugs else WEEKEND
    if surcharge and day in surcharge_days:
        price = price * (100 + surcharge) / 100

    discounts: list[int] = []
    senior_min = 65 if "TKT-SENIOR-STALE" in bugs else rules["ticket.senior_min_age"]
    is_senior = age > senior_min if "TKT-SENIOR-BOUNDARY" in bugs else age >= senior_min
    if is_senior:
        discounts.append(rules["ticket.senior_discount_pct"])

    group_min = 10 if "TKT-GROUP-STALE" in bugs else rules["ticket.group_min_size"]
    in_group = group_size > group_min if "TKT-GROUP-BOUNDARY" in bugs else group_size >= group_min
    if in_group:
        discounts.append(rules["ticket.group_discount_pct"])

    twilight = rules["ticket.twilight_from_hour"]
    if twilight is not None:
        late = arrival_hour > twilight if "TKT-TWILIGHT-BOUNDARY" in bugs else arrival_hour >= twilight
        if late and not ("TKT-TWILIGHT-ADULT-ONLY" in bugs and is_child):
            discounts.append(rules["ticket.twilight_discount_pct"])

    stack = rules["ticket.discounts_stack"]
    if "TKT-STACK-WRONG" in bugs:
        stack = True
    if "TKT-NO-STACK" in bugs:
        stack = False
    if discounts:
        if stack:
            for pct in discounts:
                price = price * (100 - pct) / 100
        else:
            price = price * (100 - max(discounts)) / 100
    return _money(price, bugs)


def ride_decision(
    rules: Rules,
    *,
    ride: str,
    height_cm: int,
    with_adult: bool = False,
    wind_kmh: int = 0,
    bugs: frozenset[str] = frozenset(),
) -> str:
    """Whether a guest may board a ride right now."""
    prefix = f"ride.{ride}."
    if prefix + "min_height_cm" in rules:
        min_h = rules[prefix + "min_height_cm"]
        acc_min = rules[prefix + "accompanied_min_cm"]
        max_wind = rules[prefix + "max_wind_kmh"]
    elif "RIDE-REMOVED-STILL-OPEN" in bugs and ride in _LEGACY_RIDES:
        min_h, acc_min, max_wind = _LEGACY_RIDES[ride]
    else:
        raise InvalidInput("unknown ride")
    if ride == "dragon_drop" and "RIDE-UNKNOWN-RIDE" in bugs:
        raise InvalidInput("unknown ride")
    if not 40 <= height_cm <= 250:
        raise InvalidInput("height out of range")
    if not 0 <= wind_kmh <= 200:
        raise InvalidInput("wind speed out of range")

    if ride == "thunder_loop" and "RIDE-WIND-STALE" in bugs:
        max_wind = 50
    if max_wind is not None:
        closed = wind_kmh > max_wind if "RIDE-WIND-BOUNDARY" in bugs else wind_kmh >= max_wind
        if closed:
            return "CLOSED_WIND"

    if ride == "thunder_loop" and "RIDE-THUNDER-STALE-HEIGHT" in bugs:
        min_h = 120
    tall = height_cm > min_h if "RIDE-HEIGHT-BOUNDARY" in bugs else height_cm >= min_h
    if tall:
        return "ALLOWED"
    if acc_min is not None:
        in_band = height_cm > acc_min if "RIDE-ACCOMPANIED-BOUNDARY" in bugs else height_cm >= acc_min
        if in_band:
            if with_adult or "RIDE-ADULT-IGNORED" in bugs:
                return "ALLOWED"
            return "DENIED_NEEDS_ADULT"
    return "DENIED_HEIGHT"


def refund_amount(
    rules: Rules,
    *,
    price_cents: int,
    hours_before: int,
    weather_closure: bool = False,
    bugs: frozenset[str] = frozenset(),
) -> int:
    """Refund for a cancelled ticket, in euro cents."""
    if price_cents < 0 or price_cents > 100_000:
        raise InvalidInput("price out of range")
    if hours_before < 0:
        raise InvalidInput("cannot cancel after the visit")

    fee = 0 if "REF-FEE-MISSING" in bugs else rules["refund.admin_fee_cents"]
    floor = (lambda v: v) if "REF-NEGATIVE" in bugs else (lambda v: max(v, 0))

    if weather_closure and rules["refund.weather_full_refund"]:
        refund = price_cents - (fee if "REF-FEE-ON-WEATHER" in bugs else 0)
        return floor(refund)

    full_h = rules["refund.full_hours"]
    partial_h = rules["refund.partial_hours"]
    full = hours_before > full_h if "REF-FULL-BOUNDARY" in bugs else hours_before >= full_h
    if full:
        amount = Decimal(price_cents)
    else:
        partial = hours_before > partial_h if "REF-PARTIAL-BOUNDARY" in bugs else hours_before >= partial_h
        if not partial:
            return 0
        pct = 50 if "REF-PARTIAL-STALE" in bugs else rules["refund.partial_pct"]
        amount = Decimal(price_cents) * pct / 100
    return floor(_money(amount, frozenset()) - fee)


# --------------------------------------------------------------------------
# Feature schema: what a test case for each feature looks like.
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Field:
    name: str
    kind: str  # int | bool | day | ride
    default: Any = None  # None means required


FEATURES: dict[str, tuple[Field, ...]] = {
    "ticket": (
        Field("age", "int"),
        Field("group_size", "int", 1),
        Field("day", "day", "MON"),
        Field("arrival_hour", "int", 10),
    ),
    "ride": (
        Field("ride", "ride"),
        Field("height_cm", "int"),
        Field("with_adult", "bool", False),
        Field("wind_kmh", "int", 0),
    ),
    "refund": (
        Field("price_cents", "int"),
        Field("hours_before", "int"),
        Field("weather_closure", "bool", False),
    ),
}
OUTPUT_KIND = {"ticket": "cents", "ride": "decision", "refund": "cents"}
_FUNCS = {"ticket": price_ticket, "ride": ride_decision, "refund": refund_amount}


def _coerce(field_: Field, value: Any) -> Any:
    if field_.kind == "int":
        if isinstance(value, bool):
            raise ValueError(f"{field_.name} must be a whole number")
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{field_.name} must be a whole number, got {value!r}") from None
    if field_.kind == "bool":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in {"true", "yes", "y", "1"}:
            return True
        if text in {"false", "no", "n", "0"}:
            return False
        raise ValueError(f"{field_.name} must be yes/no, got {value!r}")
    if field_.kind == "day":
        return str(value).strip().upper()[:3]
    if field_.kind == "ride":
        return str(value).strip().lower().replace(" ", "_").replace("-", "_")
    raise AssertionError(field_.kind)


def normalize_inputs(feature: str, raw: Mapping[str, Any]) -> dict[str, Any]:
    """Validate field names and types, and fill in defaults."""
    if feature not in FEATURES:
        raise ValueError(f"unknown feature {feature!r}; use one of {', '.join(FEATURES)}")
    fields = {f.name: f for f in FEATURES[feature]}
    unknown = set(raw) - set(fields)
    if unknown:
        raise ValueError(f"unknown field(s) for {feature}: {', '.join(sorted(unknown))}")
    result: dict[str, Any] = {}
    for name, field_ in fields.items():
        if name in raw:
            result[name] = _coerce(field_, raw[name])
        elif field_.default is None:
            raise ValueError(f"{feature} test needs a value for {name}")
        else:
            result[name] = field_.default
    return result


def parse_expected(feature: str, raw: Any) -> int | str:
    """Expected output: cents (``3300`` or euros ``33.00``), a ride decision, or INVALID."""
    text = str(raw).strip().upper().lstrip("€")
    if text == INVALID:
        return INVALID
    if OUTPUT_KIND[feature] == "decision":
        if text not in RIDE_DECISIONS:
            raise ValueError(f"ride decision must be one of {', '.join(RIDE_DECISIONS)}")
        return text
    try:
        if "." in text or "," in text:
            return int((Decimal(text.replace(",", ".")) * 100).quantize(Decimal(1)))
        return int(text)
    except Exception:  # noqa: BLE001 - report any parse problem the same way
        raise ValueError(f"expected an amount in cents (3300) or euros (33.00), got {raw!r}") from None


def format_output(feature: str, value: int | str) -> str:
    if isinstance(value, str):
        return value
    return f"€{value / 100:.2f}" if OUTPUT_KIND[feature] == "cents" else str(value)


def evaluate(
    feature: str, rules: Rules, inputs: Mapping[str, Any], bugs: frozenset[str] = frozenset()
) -> int | str:
    """Run one request through the system. Refused requests return ``INVALID``."""
    try:
        return _FUNCS[feature](rules, bugs=bugs, **inputs)
    except InvalidInput:
        return INVALID
