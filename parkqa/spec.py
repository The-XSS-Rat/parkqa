"""Generates each release's spec, written as carelessly as real "vibe-coded" specs.

Every spec statement covers one *topic* (a group of rule keys). Some statements
are planted with a defect: ambiguous wording, a missing boundary, an outdated
value, wrong units, a contradicting comment, or noise such as a phantom feature
that does not exist. Every statement has a *truth*: what the business really
means. The team learns it by asking the Product Owner to clarify the statement.

Generation is deterministic for a given seed, so a team can replay a game.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from enum import Enum
from typing import Callable

from .rules import RIDE_NAMES, Rules


class DefectType(str, Enum):
    AMBIGUOUS = "AMBIGUOUS"
    MISSING_BOUNDARY = "MISSING_BOUNDARY"
    STALE_REFERENCE = "STALE_REFERENCE"
    WRONG_UNITS = "WRONG_UNITS"
    CONTRADICTION = "CONTRADICTION"
    UNTESTABLE = "UNTESTABLE"
    PHANTOM_FEATURE = "PHANTOM_FEATURE"
    UNDEFINED_TERM = "UNDEFINED_TERM"


DEFECT_HELP = {
    DefectType.AMBIGUOUS: "Vague words ('kids', 'large groups') that two people will read differently.",
    DefectType.MISSING_BOUNDARY: "Says 'under', 'over' or 'between' but not what happens exactly at the limit.",
    DefectType.STALE_REFERENCE: "Copies a value from an earlier release that is no longer true.",
    DefectType.WRONG_UNITS: "A number without its unit, or in the wrong unit (cents vs euros, days vs hours).",
    DefectType.CONTRADICTION: "Two statements that cannot both be true.",
    DefectType.UNTESTABLE: "A wish with no measurable outcome ('must feel magical').",
    DefectType.PHANTOM_FEATURE: "Refers to a system or feature that does not exist.",
    DefectType.UNDEFINED_TERM: "Uses a business term nobody has defined ('peak day').",
}

DEFECT_RATE = {"easy": 0.25, "normal": 0.4, "hard": 0.55}
NOISE_COUNT = {"easy": 1, "normal": 2, "hard": 3}


@dataclass
class Statement:
    sid: str
    text: str
    topic: str | None
    keys: tuple[str, ...]
    truth: str
    defect: DefectType | None = None
    source: str = "Spec"
    related_sid: str | None = None  # for contradictions: the statement it clashes with

    @property
    def is_defective(self) -> bool:
        return self.defect is not None


def _eur(cents: int) -> str:
    return f"€{cents / 100:.2f}"


# ----------------------------------------------------------------------------
# Topic templates. Each returns {"clean": text, DefectType: defective text, ...}
# for the given rules. Missing entries mean "this defect does not fit here".
# ----------------------------------------------------------------------------
Variants = dict[object, str]


def _prices(r: Rules) -> Variants:
    a, c = r["ticket.adult_price"], r["ticket.child_price"]
    return {
        "clean": f"An adult day ticket costs {_eur(a)}; a child day ticket costs {_eur(c)}.",
        DefectType.WRONG_UNITS: f"Ticket prices: adult {a}, child {c}.",
        DefectType.AMBIGUOUS: "Ticket prices stay in line with the other parks in the region.",
    }


def _free(r: Rules) -> Variants:
    v = r["ticket.free_under_age"]
    return {
        "clean": f"Children aged 0 to {v - 1} enter for free. From age {v} they pay.",
        DefectType.MISSING_BOUNDARY: f"Children under {v} enter for free; children over {v} pay the child price.",
        DefectType.AMBIGUOUS: "Toddlers enter for free.",
    }


def _child(r: Rules) -> Variants:
    v, free = r["ticket.child_max_age"], r["ticket.free_under_age"]
    return {
        "clean": f"Guests aged {free} up to and including {v} pay the child price; from age {v + 1} they pay the adult price.",
        DefectType.MISSING_BOUNDARY: f"Guests under {v} pay the child price and guests over {v} pay the adult price.",
        DefectType.AMBIGUOUS: "Kids pay the child price; grown-ups pay the adult price.",
    }


def _senior(r: Rules) -> Variants:
    v, pct = r["ticket.senior_min_age"], r["ticket.senior_discount_pct"]
    return {
        "clean": f"Guests aged {v} or older get a {pct}% senior discount.",
        DefectType.MISSING_BOUNDARY: f"Seniors over {v} get {pct}% off.",
        DefectType.AMBIGUOUS: "Older guests get a senior discount.",
    }


def _group(r: Rules) -> Variants:
    v, pct, mx = r["ticket.group_min_size"], r["ticket.group_discount_pct"], r["ticket.max_group_size"]
    return {
        "clean": f"Bookings of {v} to {mx} guests get {pct}% off every ticket in the booking. "
                 f"Bookings above {mx} guests are refused.",
        DefectType.MISSING_BOUNDARY: f"Groups bigger than {v} people get {pct}% off.",
        DefectType.AMBIGUOUS: "Large groups get a discount.",
    }


def _stacking(r: Rules) -> Variants:
    if r["ticket.discounts_stack"]:
        clean = ("When several discounts apply, all of them apply one after another "
                 "(20% and 15% off gives 32% off in total).")
    else:
        clean = "When several discounts apply, only the single largest discount is given. Discounts never stack."
    return {"clean": clean, DefectType.AMBIGUOUS: "Discounts can be combined where that makes sense."}


def _weekend(r: Rules) -> Variants:
    v = r["ticket.weekend_surcharge_pct"]
    if not v:
        return {"clean": "There is no weekend surcharge.",
                DefectType.AMBIGUOUS: "Weekend prices follow demand."}
    return {
        "clean": f"On Saturdays and Sundays the ticket price goes up by {v}% before any discount is applied.",
        DefectType.WRONG_UNITS: f"Weekend surcharge: {v / 100}.",
        DefectType.AMBIGUOUS: "Weekend tickets are a bit more expensive.",
    }


def _twilight(r: Rules) -> Variants:
    h, pct = r["ticket.twilight_from_hour"], r["ticket.twilight_discount_pct"]
    if h is None:
        return {"clean": "There is no twilight (evening) ticket."}
    return {
        "clean": f"Guests arriving at {h}:00 or later get {pct}% off their ticket, whatever their age.",
        DefectType.MISSING_BOUNDARY: f"Guests arriving after {h}:00 get {pct}% off.",
        DefectType.AMBIGUOUS: "Evening guests pay less.",
    }


def _hours(r: Rules) -> Variants:
    o, last = r["park.open_hour"], r["park.last_entry_hour"]
    return {
        "clean": f"The park admits guests from {o}:00. Last entry is {last}:00: arrivals at {last}:00 "
                 f"are still admitted, later arrivals are refused.",
        DefectType.MISSING_BOUNDARY: f"Guests can enter between {o}:00 and {last}:00.",
        DefectType.AMBIGUOUS: "The park is open during the day.",
    }


def _ride(name: str) -> Callable[[Rules], Variants]:
    title = RIDE_NAMES.get(name, name)

    def render(r: Rules) -> Variants:
        prefix = f"ride.{name}."
        if prefix + "min_height_cm" not in r:
            return {"clean": f"{title} is closed for the season and can no longer be ridden or booked.",
                    DefectType.AMBIGUOUS: f"{title} is being winterised."}
        m, a, w = (r[prefix + k] for k in ("min_height_cm", "accompanied_min_cm", "max_wind_kmh"))
        acc = (f" Guests from {a} cm up to {m - 1} cm may ride only with an adult." if a
               else " Nobody below that height may ride, with or without an adult.")
        wind = f" The ride closes when the wind reaches {w} km/h or more." if w else " The ride never closes for wind."
        units_wind = f" Closes at wind {w / 3.6:.0f}." if w else ""
        mb_wind = f" It closes when the wind is above {w} km/h." if w else ""
        return {
            "clean": f"{title}: riders must be at least {m} cm tall to ride alone.{acc}{wind}",
            DefectType.WRONG_UNITS: f"{title}: minimum height {m / 100:.2f}.{units_wind}",
            DefectType.MISSING_BOUNDARY: f"{title}: riders taller than {m} cm may ride.{mb_wind}",
            DefectType.AMBIGUOUS: f"{title}: only tall enough guests may ride; small kids need a grown-up; "
                                  f"it closes in strong wind.",
        }

    return render


def _refund_full(r: Rules) -> Variants:
    v = r["refund.full_hours"]
    return {
        "clean": f"Cancellations made {v} hours or more before the visit get a full refund.",
        DefectType.MISSING_BOUNDARY: f"Cancellations more than {v} hours before the visit get a full refund.",
        DefectType.WRONG_UNITS: f"Cancellations at least {v} days before the visit get a full refund.",
    }


def _refund_partial(r: Rules) -> Variants:
    h, full, p = r["refund.partial_hours"], r["refund.full_hours"], r["refund.partial_pct"]
    return {
        "clean": f"Cancellations made at least {h} but less than {full} hours before the visit get {p}% back. "
                 f"Later cancellations get nothing.",
        DefectType.MISSING_BOUNDARY: f"Cancellations between {h} and {full} hours before the visit get {p}% back.",
        DefectType.AMBIGUOUS: "Late cancellations get part of their money back.",
    }


def _refund_fee(r: Rules) -> Variants:
    v = r["refund.admin_fee_cents"]
    if not v:
        return {"clean": "No admin fee is charged on refunds."}
    return {
        "clean": f"An admin fee of {_eur(v)} is deducted from every refund except weather closures. "
                 f"A refund never goes below €0.00.",
        DefectType.WRONG_UNITS: f"An admin fee of {v} is deducted from refunds.",
        DefectType.AMBIGUOUS: "A small admin fee applies to refunds.",
    }


def _weather(r: Rules) -> Variants:
    return {
        "clean": "If the park closes because of the weather, every ticket for that day is refunded in full, without fees.",
        DefectType.AMBIGUOUS: "Weather closures are handled fairly.",
    }


@dataclass(frozen=True)
class Topic:
    name: str
    keys: tuple[str, ...]
    render: Callable[[Rules], Variants]
    perturb: tuple[str, int] | None = None  # key and delta used to fake a contradicting comment


def topics_for(rules: Rules, older: Rules | None) -> list[Topic]:
    topics = [
        Topic("prices", ("ticket.adult_price", "ticket.child_price"), _prices, ("ticket.adult_price", 500)),
        Topic("free", ("ticket.free_under_age",), _free, ("ticket.free_under_age", 1)),
        Topic("child", ("ticket.child_max_age",), _child, ("ticket.child_max_age", 2)),
        Topic("senior", ("ticket.senior_min_age", "ticket.senior_discount_pct"), _senior, ("ticket.senior_discount_pct", 5)),
        Topic("group", ("ticket.group_min_size", "ticket.group_discount_pct", "ticket.max_group_size"), _group,
              ("ticket.group_min_size", -2)),
        Topic("stacking", ("ticket.discounts_stack",), _stacking),
        Topic("weekend", ("ticket.weekend_surcharge_pct",), _weekend, ("ticket.weekend_surcharge_pct", 5)),
        Topic("twilight", ("ticket.twilight_from_hour", "ticket.twilight_discount_pct"), _twilight,
              ("ticket.twilight_from_hour", 1)),
        Topic("hours", ("park.open_hour", "park.last_entry_hour"), _hours, ("park.last_entry_hour", 1)),
        Topic("refund_full", ("refund.full_hours",), _refund_full, ("refund.full_hours", 24)),
        Topic("refund_partial", ("refund.partial_hours", "refund.partial_pct"), _refund_partial, ("refund.partial_pct", 25)),
        Topic("refund_fee", ("refund.admin_fee_cents",), _refund_fee, ("refund.admin_fee_cents", 300)),
        Topic("weather", ("refund.weather_full_refund",), _weather),
    ]
    ride_names = sorted(set(rules.rides()) | set(older.rides() if older else []))
    for name in ride_names:
        keys = tuple(f"ride.{name}.{k}" for k in ("min_height_cm", "accompanied_min_cm", "max_wind_kmh"))
        topics.append(Topic(f"ride:{name}", keys, _ride(name), (keys[0], 5)))
    return topics


TOPIC_OF_KEY: dict[str, str] = {}


def topic_of(key: str) -> str | None:
    if key.startswith("ride."):
        return "ride:" + key.split(".")[1]
    if not TOPIC_OF_KEY:
        from .rules import BASE_RULES

        for t in topics_for(Rules(BASE_RULES), None):
            for k in t.keys:
                TOPIC_OF_KEY[k] = t.name
    return TOPIC_OF_KEY.get(key)


NOISE: dict[DefectType, list[tuple[str, str]]] = {
    DefectType.PHANTOM_FEATURE: [
        ("Season pass holders skip every queue through the FastLane module.",
         "There is no FastLane module and no season pass in this release. Ignore it."),
        ("Ticket prices are synced every minute from the ParkCloud Loyalty API.",
         "There is no loyalty API. Prices come from the rulebook only."),
        ("Birthday guests get a free ticket when they show ID (see Birthday Service).",
         "There is no birthday offer. Someone pasted this from another park's spec."),
        ("The app refunds guests automatically when a ride closes.",
         "Ride closures do not trigger refunds. Only park closures for weather do."),
    ],
    DefectType.UNTESTABLE: [
        ("Buying a ticket must feel magical.", "No measurable requirement. Agree concrete acceptance criteria or drop it."),
        ("Refunds must be quick and fair.", "No measurable requirement. 'Fair' is the refund table; 'quick' is undefined."),
        ("Ride checks must be intuitive for staff.", "No measurable requirement for this release."),
        ("The system must handle busy days gracefully.", "No measurable requirement. Nobody defined load targets."),
    ],
    DefectType.UNDEFINED_TERM: [
        ("On peak days the peak price applies.", "'Peak day' is not defined anywhere. There is no peak price."),
        ("VIP guests are treated according to the VIP policy.", "There is no VIP policy. Ignore it."),
        ("Loyal guests get the loyalty rate.", "There is no loyalty rate."),
    ],
}

SOURCES = ("Spec", "Spec", "Spec", "Slack thread", "Meeting notes", "Marketing deck", "Email from Finance")


def generate_spec(
    release: int,
    rules: Rules,
    older: Rules | None,
    rng: random.Random,
    difficulty: str = "normal",
) -> list[Statement]:
    """Build the spec for a release: one statement per changed topic, plus noise."""
    changed = rules.changed_since(older)
    rate = DEFECT_RATE[difficulty]
    statements: list[Statement] = []

    for topic in topics_for(rules, older):
        if not set(topic.keys) & changed:
            continue
        variants = topic.render(rules)
        truth = variants["clean"]
        options: list[DefectType] = [d for d in variants if isinstance(d, DefectType)]
        if older is not None and any(k in older for k in topic.keys):
            stale = topic.render(older)["clean"]
            if stale != truth:
                options.append(DefectType.STALE_REFERENCE)
        if topic.perturb and rules.get(topic.perturb[0]) is not None:
            options.append(DefectType.CONTRADICTION)

        defect = rng.choice(options) if options and rng.random() < rate else None
        if defect is None:
            statements.append(Statement("", truth, topic.name, topic.keys, truth))
        elif defect is DefectType.STALE_REFERENCE:
            text = f"As agreed for release {release - 1}: {topic.render(older)['clean']}"  # type: ignore[arg-type]
            statements.append(Statement("", text, topic.name, topic.keys, truth, defect))
        elif defect is DefectType.CONTRADICTION:
            key, delta = topic.perturb  # type: ignore[misc]
            wrong = topic.render(rules.with_changes({key: rules[key] + delta}))["clean"]
            main = Statement("", truth, topic.name, topic.keys, truth)
            clash = Statement("", f"Correction: {wrong}", topic.name, topic.keys, truth, defect,
                              source=rng.choice(SOURCES[3:]))
            statements.extend([main, clash])
        else:
            statements.append(Statement("", variants[defect], topic.name, topic.keys, truth, defect,
                                        source=rng.choice(SOURCES)))

    noise_types = list(NOISE)
    for _ in range(NOISE_COUNT[difficulty]):
        kind = rng.choice(noise_types)
        text, truth = rng.choice(NOISE[kind])
        if any(s.text == text for s in statements):
            continue
        statements.append(Statement("", text, None, (), truth, kind, source=rng.choice(SOURCES)))

    if older is not None:
        note = f"All rules not mentioned here are unchanged since release {release - 1}."
        statements.append(Statement("", note, None, (), note))

    rng.shuffle(statements)
    for i, s in enumerate(statements, start=1):
        s.sid = f"S{i}"
    # link contradiction pairs after ids are known
    for s in statements:
        if s.defect is DefectType.CONTRADICTION:
            partner = next(o for o in statements if o is not s and o.topic == s.topic)
            s.related_sid, partner.related_sid = partner.sid, s.sid
    return statements


def extra_statement(sid: str, text: str, keys: tuple[str, ...], source: str,
                    defect: DefectType | None = None, truth: str | None = None) -> Statement:
    """A statement added mid-sprint (by an event)."""
    topic = topic_of(keys[0]) if keys else None
    return Statement(sid, text, topic, keys, truth or text, defect, source)
