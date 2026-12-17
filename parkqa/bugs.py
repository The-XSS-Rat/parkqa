"""Planted bugs: the mistakes developers really make when rules keep changing.

Each bug is a switch in :mod:`parkqa.park`. The game uses them twice:

* as **mutants**: a test suite is strong when, for each bug, some correct test
  would fail if that bug were in the build (mutation testing);
* as **the shipped build**: some bugs really get in, more often when the spec
  was unclear, the team crunched or skipped review. Bugs no test catches
  escape into the park and hurt guests, revenue and stakeholder trust.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .rules import Rules


@dataclass(frozen=True)
class Impact:
    stakeholder: str  # id in parkqa.stakeholders.STAKEHOLDERS
    complaints_per_day: int
    revenue_eur_per_day: int  # lost (or refunded by goodwill) per day
    safety: bool
    story: str  # what guests and staff experience


@dataclass(frozen=True)
class Bug:
    id: str
    feature: str
    keys: tuple[str, ...]
    summary: str
    impact: Impact
    from_release: int = 1
    requires: Callable[[Rules], bool] | None = None

    def applies(self, release: int, rules: Rules) -> bool:
        """Can this bug change behaviour in this release (is it a non-equivalent mutant)?"""
        if release < self.from_release:
            return False
        return self.requires(rules) if self.requires else True


def _has(key: str) -> Callable[[Rules], bool]:
    return lambda r: r.get(key) is not None


def _differs(key: str, value: object) -> Callable[[Rules], bool]:
    return lambda r: r.get(key) is not None and r.get(key) != value


BUGS: tuple[Bug, ...] = (
    # ---------------------------------------------------------------- ticketing
    Bug("TKT-CHILD-BOUNDARY", "ticket", ("ticket.child_max_age",),
        "Child price uses '<' instead of '<=': the oldest child age pays the adult price.",
        Impact("guest", 25, 0, False, "Parents of children at the age limit are overcharged and queue at Guest Services.")),
    Bug("TKT-CHILD-STALE", "ticket", ("ticket.child_max_age",),
        "Child age limit is still hard-coded to 11.",
        Impact("guest", 30, 0, False, "The new child age limit is advertised but the till charges the adult price."),
        requires=_differs("ticket.child_max_age", 11)),
    Bug("TKT-PRICE-STALE", "ticket", ("ticket.child_price",),
        "Child price is still hard-coded to the old €30.00.",
        Impact("finance", 10, 300, False, "Every child ticket is sold at the old price."),
        requires=_differs("ticket.child_price", 3000)),
    Bug("TKT-FREE-BOUNDARY", "ticket", ("ticket.free_under_age",),
        "Free entry uses '<=': children at the first paying age get in free.",
        Impact("finance", 0, 400, False, "A whole age group enters for free.")),
    Bug("TKT-SENIOR-BOUNDARY", "ticket", ("ticket.senior_min_age",),
        "Senior discount uses '>' instead of '>=': guests exactly at the senior age pay full price.",
        Impact("guest", 15, 0, False, "Guests celebrating their senior birthday are refused the discount.")),
    Bug("TKT-SENIOR-STALE", "ticket", ("ticket.senior_min_age",),
        "Senior age is still hard-coded to 65.",
        Impact("finance", 2, 250, False, "Guests who are no longer seniors still get the discount."),
        requires=_differs("ticket.senior_min_age", 65)),
    Bug("TKT-GROUP-BOUNDARY", "ticket", ("ticket.group_min_size",),
        "Group discount uses '>' instead of '>=': a group of exactly the minimum size pays full price.",
        Impact("marketing", 20, 0, False, "School trips of exactly the advertised size lose their discount.")),
    Bug("TKT-GROUP-STALE", "ticket", ("ticket.group_min_size",),
        "Group minimum is still hard-coded to 10.",
        Impact("marketing", 25, 0, False, "The advertised smaller-group deal does not work at the till."),
        requires=_differs("ticket.group_min_size", 10)),
    Bug("TKT-STACK-WRONG", "ticket", ("ticket.discounts_stack",),
        "Discounts are stacked although only the largest should apply.",
        Impact("finance", 0, 350, False, "Senior groups get far more discount than intended."),
        requires=lambda r: r["ticket.discounts_stack"] is False),
    Bug("TKT-NO-STACK", "ticket", ("ticket.discounts_stack",),
        "Only the largest discount is applied although discounts now stack.",
        Impact("marketing", 20, 0, False, "The 'combine your discounts' campaign does not work."),
        requires=lambda r: r["ticket.discounts_stack"] is True),
    Bug("TKT-WEEKEND-SAT-ONLY", "ticket", ("ticket.weekend_surcharge_pct",),
        "Weekend surcharge is applied on Saturday only.",
        Impact("finance", 0, 300, False, "Sunday tickets are sold below price."),
        requires=lambda r: r["ticket.weekend_surcharge_pct"] > 0),
    Bug("TKT-TWILIGHT-BOUNDARY", "ticket", ("ticket.twilight_from_hour",),
        "Twilight discount uses '>' instead of '>=': guests arriving on the hour pay full price.",
        Impact("guest", 15, 0, False, "Guests who arrive right at twilight time are refused the evening price."),
        requires=_has("ticket.twilight_from_hour")),
    Bug("TKT-TWILIGHT-ADULT-ONLY", "ticket", ("ticket.twilight_from_hour",),
        "Twilight discount is only given to adults.",
        Impact("guest", 20, 0, False, "Families coming in the evening pay full price for the kids."),
        requires=_has("ticket.twilight_from_hour")),
    Bug("TKT-LAST-ENTRY", "ticket", ("park.last_entry_hour",),
        "Tickets are sold one hour after last entry.",
        Impact("ops", 10, 0, False, "Guests buy tickets for an hour when the gates are already closed."),
    ),
    Bug("TKT-NEGATIVE-AGE", "ticket", ("park.validation",),
        "A negative age is accepted and treated as a free toddler ticket.",
        Impact("finance", 0, 100, False, "Typos at the kiosk produce free tickets.")),
    Bug("TKT-ROUNDING", "ticket", ("ticket.group_discount_pct", "ticket.weekend_surcharge_pct"),
        "Prices are rounded down instead of half-up.",
        Impact("finance", 0, 40, False, "Half-cent prices are always rounded in the guest's favour."),
        from_release=3),
    # -------------------------------------------------------------------- rides
    Bug("RIDE-HEIGHT-BOUNDARY", "ride", ("ride.thunder_loop.min_height_cm", "ride.pirate_splash.min_height_cm",
                                         "ride.teacup_twirl.min_height_cm", "ride.dragon_drop.min_height_cm"),
        "Height check uses '>' instead of '>=': guests exactly at the minimum height are turned away.",
        Impact("guest", 20, 0, False, "Children who are exactly tall enough cry at the ride entrance.")),
    Bug("RIDE-THUNDER-STALE-HEIGHT", "ride", ("ride.thunder_loop.min_height_cm",),
        "Thunder Loop minimum height is still hard-coded to 120 cm.",
        Impact("safety", 0, 0, True, "Riders below the new safety height board Thunder Loop."),
        requires=_differs("ride.thunder_loop.min_height_cm", 120)),
    Bug("RIDE-ADULT-IGNORED", "ride", ("ride.pirate_splash.accompanied_min_cm", "ride.teacup_twirl.accompanied_min_cm"),
        "Guests in the 'with an adult' height band may ride alone.",
        Impact("safety", 0, 0, True, "Small children ride without a grown-up next to them."),
        requires=lambda r: any(r.get(f"ride.{n}.accompanied_min_cm") for n in r.rides())),
    Bug("RIDE-ACCOMPANIED-BOUNDARY", "ride", ("ride.pirate_splash.accompanied_min_cm", "ride.teacup_twirl.accompanied_min_cm"),
        "Accompanied band uses '>': children exactly at the accompanied height are refused even with an adult.",
        Impact("guest", 10, 0, False, "Families are refused although the sign says their child may ride."),
        requires=lambda r: any(r.get(f"ride.{n}.accompanied_min_cm") for n in r.rides())),
    Bug("RIDE-WIND-BOUNDARY", "ride", ("ride.thunder_loop.max_wind_kmh", "ride.pirate_splash.max_wind_kmh",
                                       "ride.dragon_drop.max_wind_kmh"),
        "Wind closure uses '>' instead of '>=': rides keep running at the closing wind speed.",
        Impact("safety", 0, 0, True, "A ride keeps running at the wind speed where it must close.")),
    Bug("RIDE-WIND-STALE", "ride", ("ride.thunder_loop.max_wind_kmh",),
        "Thunder Loop wind limit is still hard-coded to 50 km/h.",
        Impact("safety", 0, 0, True, "Thunder Loop runs in winds above its new limit."),
        requires=_differs("ride.thunder_loop.max_wind_kmh", 50)),
    Bug("RIDE-UNKNOWN-RIDE", "ride", ("ride.dragon_drop.min_height_cm",),
        "The new ride is missing from the configuration: every Dragon Drop check is refused.",
        Impact("ops", 40, 500, False, "Dragon Drop stands empty on its launch weekend."),
        requires=_has("ride.dragon_drop.min_height_cm")),
    Bug("RIDE-REMOVED-STILL-OPEN", "ride", ("ride.pirate_splash.min_height_cm",),
        "A removed ride is still accepted with its old configuration.",
        Impact("ops", 15, 0, False, "Guests are sent to a ride that is closed for the season."),
        requires=lambda r: "ride.pirate_splash.min_height_cm" not in r),
    # ------------------------------------------------------------------ refunds
    Bug("REF-FULL-BOUNDARY", "refund", ("refund.full_hours",),
        "Full refund uses '>' instead of '>=': cancelling exactly on the deadline loses the full refund.",
        Impact("guest", 10, 0, False, "Guests who cancel right on the deadline get less than promised.")),
    Bug("REF-PARTIAL-BOUNDARY", "refund", ("refund.partial_hours",),
        "Partial refund uses '>' instead of '>=': cancelling exactly on the partial deadline gets nothing.",
        Impact("guest", 10, 0, False, "Guests get no refund although the terms promise part of it.")),
    Bug("REF-PARTIAL-STALE", "refund", ("refund.partial_pct",),
        "Partial refund percentage is still hard-coded to 50%.",
        Impact("finance", 0, 200, False, "Late cancellations get more money back than the new policy allows."),
        requires=_differs("refund.partial_pct", 50)),
    Bug("REF-FEE-MISSING", "refund", ("refund.admin_fee_cents",),
        "The admin fee is never deducted.",
        Impact("finance", 0, 150, False, "The new admin fee never reaches the books."),
        requires=lambda r: r["refund.admin_fee_cents"] > 0),
    Bug("REF-FEE-ON-WEATHER", "refund", ("refund.admin_fee_cents",),
        "The admin fee is also deducted from weather-closure refunds.",
        Impact("guest", 30, 0, False, "Guests sent home by a storm are charged a fee on top."),
        requires=lambda r: r["refund.admin_fee_cents"] > 0),
    Bug("REF-NEGATIVE", "refund", ("refund.admin_fee_cents",),
        "The admin fee can make a refund negative (the guest is charged).",
        Impact("guest", 5, 0, False, "Guests cancelling a free ticket are billed the admin fee."),
        requires=lambda r: r["refund.admin_fee_cents"] > 0),
)

BUGS_BY_ID = {b.id: b for b in BUGS}


def applicable(release: int, rules: Rules) -> list[Bug]:
    return [b for b in BUGS if b.applies(release, rules)]


def candidates(release: int, rules: Rules, changed_keys: set[str]) -> list[Bug]:
    """Bugs that new work in this release can introduce."""
    return [
        b for b in applicable(release, rules)
        if b.from_release == release or set(b.keys) & changed_keys
    ]
