"""Stakeholders, their wish lists, and realistic expectations towards them.

The point of this module is honesty under pressure: the team's evidence (how
strong the tests really are) is turned into a release recommendation and a
per-stakeholder message that says what they will get, what they will not get,
and what is still a risk. Promising more than the evidence supports is a
mistake the game tracks and punishes when bugs escape.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Stakeholder:
    id: str
    name: str
    role: str
    cares_about: str
    features: tuple[str, ...]


STAKEHOLDERS: dict[str, Stakeholder] = {
    s.id: s
    for s in (
        Stakeholder("ceo", "Morgan", "Park Director",
                    "Releases on the date in the press release and a park that makes the news for the right reasons.",
                    ("ticket", "ride", "refund")),
        Stakeholder("finance", "Fatima", "Finance Lead",
                    "Every ticket sold at the right price and every refund matching the terms.",
                    ("ticket", "refund")),
        Stakeholder("ops", "Otto", "Operations Manager",
                    "Gates, queues and staff that are not surprised by the software.",
                    ("ticket", "ride")),
        Stakeholder("safety", "Sasha", "Ride Safety Officer",
                    "Nobody boards a ride they should not. Non-negotiable.",
                    ("ride",)),
        Stakeholder("marketing", "Mika", "Marketing Lead",
                    "Campaigns that work at the till on the day they are announced.",
                    ("ticket",)),
        Stakeholder("guest", "Gwen", "Guest Experience Lead",
                    "Guests who are charged and treated exactly as the website promised.",
                    ("ticket", "ride", "refund")),
    )
}


@dataclass(frozen=True)
class Request:
    """An optional wish a stakeholder brings to sprint planning."""

    id: str
    release: int
    stakeholder: str
    title: str
    points: int
    story: str


REQUESTS: tuple[Request, ...] = (
    Request("R1-BANNER", 1, "marketing", "Opening-week banner on the ticket page", 3,
            "Mika has already booked the radio spot that mentions it."),
    Request("R1-WAITBOARD", 1, "ceo", "Live wait-time board at the entrance", 5,
            "Morgan promised it to the city council during the opening speech."),
    Request("R1-EXPORT", 1, "finance", "Daily revenue export", 3,
            "Fatima rebuilds it by hand in a spreadsheet every evening."),
    Request("R2-PROMO", 2, "marketing", "Promo codes for the summer campaign", 5,
            "The campaign is printed on 20,000 flyers."),
    Request("R2-SMS", 2, "ops", "SMS to guests when the park closes early", 3,
            "Otto's staff phoned 300 guests by hand during the last thunderstorm."),
    Request("R2-WRISTBAND", 2, "guest", "Lost-child wristband registration", 3,
            "Gwen's team reunites ten families a day."),
    Request("R3-PHOTO", 3, "marketing", "Halloween photo filter in the app", 3,
            "An influencer weekend is booked around it."),
    Request("R3-DYNAMIC", 3, "ceo", "Dynamic pricing pilot", 8,
            "Morgan read an article about airlines on the train."),
    Request("R3-WINDBOARD", 3, "safety", "Wind dashboard for ride operators", 3,
            "Sasha's operators check the wind on their own phones today."),
    Request("R4-REMINDER", 4, "guest", "Season pass renewal reminders", 3,
            "Most passes expire in January and nobody gets a reminder."),
    Request("R4-VOUCHER", 4, "finance", "Gift vouchers for the holidays", 5,
            "Fatima wants the December revenue peak."),
    Request("R4-SNOWROTA", 4, "ops", "Snow-clearing staff rota", 3,
            "Last winter the gates opened late twice."),
)


def requests_for(release: int) -> list[Request]:
    return [r for r in REQUESTS if r.release == release]


class Confidence(str, Enum):
    SOLID = "SOLID"
    KNOWN_RISKS = "KNOWN_RISKS"
    SOFT_LAUNCH = "SOFT_LAUNCH"


CONFIDENCE_RANK = {Confidence.SOFT_LAUNCH: 0, Confidence.KNOWN_RISKS: 1, Confidence.SOLID: 2}
CONFIDENCE_TEXT = {
    Confidence.SOLID: "Ready. The tests give strong evidence that this release's changes work.",
    Confidence.KNOWN_RISKS: "Ready with known risks. Some changes are not well tested; we name them and watch them.",
    Confidence.SOFT_LAUNCH: "Not proven. Open carefully (staff briefed, manual checks at the till and rides).",
}


@dataclass(frozen=True)
class Recommendation:
    confidence: Confidence
    evidence: float
    reasons: tuple[str, ...]
    untested_keys: tuple[str, ...]


def short_list(items: list[str] | tuple[str, ...], limit: int = 6) -> str:
    """Join a list for people to read; long lists end with 'and N more'."""
    items = list(items)
    if len(items) <= limit:
        return ", ".join(items)
    return ", ".join(items[:limit]) + f" and {len(items) - limit} more"


def recommend(
    changed_strength: float,
    overall_strength: float,
    spec_recall: float,
    bad_tests: int,
    untested_keys: list[str],
) -> Recommendation:
    """Turn the team's evidence into an honest release confidence.

    ``changed_strength`` and ``overall_strength`` are mutation scores (0..1),
    ``spec_recall`` is the share of defective spec statements the team caught.
    """
    penalty = min(0.3, 0.05 * bad_tests)
    evidence = max(0.0, 0.5 * changed_strength + 0.3 * overall_strength + 0.2 * spec_recall - penalty)
    reasons = [
        f"Tests would catch {changed_strength:.0%} of the bugs this release's changes typically cause.",
        f"Tests would catch {overall_strength:.0%} of all known bug patterns (regression safety).",
        f"The team caught {spec_recall:.0%} of the problems hidden in the spec.",
    ]
    if bad_tests:
        reasons.append(f"{bad_tests} test(s) expect the wrong result, which weakens every claim above.")
    if untested_keys:
        reasons.append("Changed rules nobody tested: " + short_list(untested_keys) + ".")
    if evidence >= 0.75:
        confidence = Confidence.SOLID
    elif evidence >= 0.5:
        confidence = Confidence.KNOWN_RISKS
    else:
        confidence = Confidence.SOFT_LAUNCH
    return Recommendation(confidence, round(evidence, 3), tuple(reasons), tuple(untested_keys))


def forecast_release(points: int, release: int, spare_per_release: float, last_release: int) -> str:
    """When a deferred request can realistically land, from measured spare capacity."""
    if spare_per_release <= 0:
        return "not before the team frees up capacity (no spare capacity measured yet)"
    target = release + max(1, math.ceil(points / spare_per_release))
    if target > last_release:
        return "after this season"
    return f"release {target} at the earliest"


def expectation_messages(
    release: int,
    last_release: int,
    confidence: Confidence,
    delivered: list[Request],
    deferred: list[Request],
    feature_strength: dict[str, float],
    untested_keys: list[str],
    spare_per_release: float,
) -> dict[str, list[str]]:
    """One short, honest message per stakeholder."""
    messages: dict[str, list[str]] = {}
    for s in STAKEHOLDERS.values():
        lines = [CONFIDENCE_TEXT[confidence]]
        for r in delivered:
            if r.stakeholder == s.id:
                lines.append(f"Delivered: {r.title}.")
        for r in deferred:
            if r.stakeholder == s.id:
                when = forecast_release(r.points, release, spare_per_release, last_release)
                lines.append(f"Not in this release: {r.title}. Realistic forecast: {when}. This is a forecast, not a promise.")
        for feature in s.features:
            strength = feature_strength.get(feature)
            if strength is None:
                continue
            if strength >= 0.8:
                lines.append(f"{feature.title()}: well covered by tests ({strength:.0%}).")
            elif strength >= 0.5:
                lines.append(f"{feature.title()}: partly covered ({strength:.0%}). Expect a few issues; we will watch it.")
            else:
                lines.append(f"{feature.title()}: weakly covered ({strength:.0%}). Please brief your staff to double-check.")
        mine = [k for k in untested_keys if k.split(".")[0] in s.features or (k.startswith("park.") and "ticket" in s.features)]
        if mine:
            lines.append("Untested changes that affect you: " + short_list(mine) + ".")
        messages[s.id] = lines
    return messages
