"""Things that happen during a sprint, whether the team planned for them or not.

Every event names the role that should own the decision and offers choices.
There is rarely a free option: each choice costs focus, trust, morale or risk.
The engine records the choice; the mistake detectors judge it later.
"""
from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from .spec import DefectType, extra_statement, topics_for
from .team import Role

if TYPE_CHECKING:  # pragma: no cover
    from .engine import Sprint


@dataclass(frozen=True)
class Choice:
    key: str
    label: str
    consequence: str


@dataclass(frozen=True)
class Event:
    id: str
    title: str
    owner: Role
    text: str
    choices: tuple[Choice, ...]
    eligible: Callable[["Sprint"], bool] = lambda sprint: True

    def choice(self, key: str) -> Choice:
        for c in self.choices:
            if c.key == key:
                return c
        raise ValueError(f"{self.id} has no choice {key!r}; use one of {', '.join(c.key for c in self.choices)}")


def _has_role(role: Role) -> Callable[["Sprint"], bool]:
    return lambda sprint: any(m.role is role for m in sprint.game.team)


EVENTS: dict[str, Event] = {
    e.id: e
    for e in (
        Event(
            "MARKETING_PROMISE", "Marketing promised something that is not in the spec", Role.PO,
            "Mika told a newspaper that 'from now on groups of 6 get the group discount'. "
            "The spec says something else, and the article is out tomorrow.",
            (
                Choice("align", "PO and Mika agree on one message and publish a correction",
                       "PO spends 1 focus. Marketing is a little annoyed, but guests get the truth."),
                Choice("ignore", "Say nothing; it is Marketing's problem",
                       "Free today. Guests will quote the article at the till."),
            ),
        ),
        Event(
            "SICK_DAY", "Someone is ill", Role.SM,
            "{victim} wakes up with the flu in the middle of the sprint.",
            (
                Choice("rest", "{victim} stays home; the team re-plans",
                       "{victim} loses 4 focus. Capacity drops, and the plan must change."),
                Choice("push_through", "{victim} works from bed",
                       "No focus lost. {victim}'s fatigue rises sharply and their work gets sloppier."),
            ),
        ),
        Event(
            "CEO_DEADLINE", "The release date moved forward", Role.PO,
            "Morgan arranged a TV feature and wants the release live one week early.",
            (
                Choice("negotiate", "Offer a smaller release on the new date",
                       "Every accepted stakeholder request is deferred. Morgan accepts the trade-off."),
                Choice("crunch", "Everybody works overtime",
                       "Everybody gets overtime this sprint: more focus now, more fatigue later."),
                Choice("refuse", "Keep the date; explain why",
                       "Morgan's trust drops a little, but nobody burns out."),
            ),
        ),
        Event(
            "SAFETY_AUDIT", "Ride safety audit announced", Role.QA,
            "Sasha will audit the ride access checks after this release opens.",
            (
                Choice("prepare", "QA prepares evidence for the audit",
                       "A tester spends 1.5 focus. Safety trust rises if the ride tests are strong."),
                Choice("ignore", "We will deal with it when it comes",
                       "Free now. Weak ride tests during the audit cost a lot of safety trust."),
            ),
            eligible=_has_role(Role.QA),
        ),
        Event(
            "SPEC_REWRITE", "Somebody regenerated the spec", Role.PO,
            "Half-way through the sprint a new spec version appears. Someone 'cleaned it up with a tool'. "
            "Two statements changed and nobody knows who approved them.",
            (
                Choice("review", "PO and a tester diff the new version against the old one",
                       "PO and a tester spend 1 focus each. The new statements are revealed for what they are."),
                Choice("accept", "Trust the new version",
                       "Free. The two new statements join the spec without anyone checking them."),
            ),
        ),
        Event(
            "TEAM_CONFLICT", "A developer and a tester clash", Role.SM,
            "{dev} says '{qa} is blocking the release with nitpicks'. {qa} says '{dev} ships untested code'.",
            (
                Choice("facilitate", "The Scrum Master facilitates a conversation",
                       "SM spends 2 focus. Both feel heard."),
                Choice("escalate", "Let the manager decide who is right",
                       "Free for the SM. Both lose morale and stop talking to each other."),
                Choice("ignore", "It will blow over",
                       "Free. Both lose morale, and the tension leaks into the work."),
            ),
            eligible=lambda s: _has_role(Role.QA)(s) and _has_role(Role.DEV)(s),
        ),
        Event(
            "VENDOR_UNITS", "The ride vendor changed sensor units", Role.DEV,
            "The new wind sensors report metres per second instead of km/h. The vendor mentions it on page 41 of a PDF.",
            (
                Choice("convert", "Developers add and check the unit conversion",
                       "Developers spend 2 focus in total."),
                Choice("ignore", "Probably fine",
                       "Free. Wind checks are much more likely to break."),
            ),
        ),
        Event(
            "PRICE_CHANGE", "Finance changes a price mid-sprint", Role.PO,
            "Fatima: 'From today the child ticket costs €29.00. Can you just change the number?'",
            (
                Choice("accept_now", "Change it in this release",
                       "The rule changes now. It is new work, so it can carry new bugs and needs new tests."),
                Choice("next_release", "Plan it for the next release",
                       "Finance is mildly disappointed. The change lands in the next release."),
                Choice("refuse", "Refuse the change",
                       "Finance trust drops."),
            ),
            eligible=lambda s: s.rules.get("ticket.child_price") != 2900,
        ),
    )
}

EVENTS_PER_RELEASE = {"easy": 1, "normal": 2, "hard": 3}


def pick_events(sprint: "Sprint", rng: random.Random) -> list[str]:
    eligible = [e.id for e in EVENTS.values() if e.eligible(sprint)]
    count = min(len(eligible), EVENTS_PER_RELEASE[sprint.game.difficulty])
    return rng.sample(eligible, count)


def describe(sprint: "Sprint", event_id: str) -> tuple[str, list[Choice]]:
    """Event text and choices with the people involved filled in."""
    event = EVENTS[event_id]
    names = sprint.event_people.get(event_id, {})
    text = event.text.format(**names) if names else event.text
    choices = [Choice(c.key, c.label.format(**names), c.consequence.format(**names)) for c in event.choices]
    return text, choices


def cast(sprint: "Sprint", event_id: str, rng: random.Random) -> dict[str, str]:
    """Choose the people an event happens to."""
    team = sprint.game.team
    if event_id == "SICK_DAY":
        workers = [m for m in team if m.role in (Role.DEV, Role.QA)] or team
        return {"victim": rng.choice(workers).name}
    if event_id == "TEAM_CONFLICT":
        devs = [m for m in team if m.role is Role.DEV]
        qas = [m for m in team if m.role is Role.QA]
        return {"dev": rng.choice(devs).name, "qa": rng.choice(qas).name}
    return {}


def apply(sprint: "Sprint", event_id: str, key: str) -> str:
    """Apply a choice's effects. Returns a short line for the log."""
    event = EVENTS[event_id]
    event.choice(key)  # validates
    people = sprint.event_people.get(event_id, {})
    game = sprint.game

    if event_id == "MARKETING_PROMISE":
        if key == "align":
            sprint.member_of(Role.PO).spend(1, "aligning with Marketing")
            game.change_trust("marketing", -2)
        else:
            sprint.trust_penalties["marketing"] = sprint.trust_penalties.get("marketing", 0) + 6
            sprint.trust_penalties["guest"] = sprint.trust_penalties.get("guest", 0) + 4
        return "Marketing promise handled: " + key

    if event_id == "SICK_DAY":
        victim = sprint.member(people["victim"])
        if key == "rest":
            victim.focus_left = max(0.0, victim.focus_left - 4)
        else:
            sprint.fatigue_extra[victim.name] = sprint.fatigue_extra.get(victim.name, 0) + 25
            if victim.role is Role.DEV:
                sprint.risk_extra += 0.05
        return f"{victim.name}: {key}"

    if event_id == "CEO_DEADLINE":
        if key == "negotiate":
            sprint.deferred_by_deadline = sorted(sprint.accepted)
            sprint.accepted.clear()
            game.change_trust("ceo", 1)
        elif key == "crunch":
            for m in game.team:
                sprint.set_overtime_for(m)
        else:
            game.change_trust("ceo", -4)
        return "Deadline: " + key

    if event_id == "SAFETY_AUDIT":
        if key == "prepare":
            qa = max((m for m in game.team if m.role is Role.QA), key=lambda m: m.focus_left)
            qa.spend(1.5, "safety audit preparation")
        sprint.audit = key
        return "Safety audit: " + key

    if event_id == "SPEC_REWRITE":
        added = sprint.add_rewritten_statements()
        if key == "review":
            sprint.member_of(Role.PO).spend(1, "reviewing the regenerated spec")
            qa = [m for m in game.team if m.role is Role.QA] or [m for m in game.team if m.role is Role.DEV]
            max(qa, key=lambda m: m.focus_left).spend(1, "reviewing the regenerated spec")
            for st in added:
                sprint.clarified.add(st.sid)
                sprint.flagged.add(st.sid)
        return "Spec rewrite: " + key + " (" + ", ".join(s.sid for s in added) + ")"

    if event_id == "TEAM_CONFLICT":
        dev, qa = sprint.member(people["dev"]), sprint.member(people["qa"])
        if key == "facilitate":
            sprint.member_of(Role.SM).spend(2, "facilitating a conflict")
            dev.adjust(morale=3)
            qa.adjust(morale=3)
        else:
            dev.adjust(morale=-10)
            qa.adjust(morale=-10)
            sprint.risk_extra += 0.05
        return "Conflict: " + key

    if event_id == "VENDOR_UNITS":
        if key == "convert":
            sprint.spend_dev_focus(2, "converting sensor units")
        else:
            sprint.bug_boost["RIDE-WIND-BOUNDARY"] = 0.4
            sprint.bug_boost["RIDE-WIND-STALE"] = 0.3
        return "Sensor units: " + key

    if event_id == "PRICE_CHANGE":
        if key == "accept_now":
            sprint.apply_rule_change({"ticket.child_price": 2900}, source="Email from Finance",
                                     text="From today the child ticket costs €29.00.")
            game.change_trust("finance", 2)
        elif key == "next_release":
            game.extra_changes.setdefault(sprint.release + 1, {})["ticket.child_price"] = 2900
            game.change_trust("finance", -1)
        else:
            game.change_trust("finance", -6)
        return "Price change: " + key

    raise AssertionError(event_id)


def rewritten_statements(sprint: "Sprint", start: int) -> list:
    """Two plausible-looking but wrong statements from a 'regenerated' spec."""
    rules = sprint.rules
    out = []
    candidates = [
        ("ticket.child_max_age", lambda v: f"Children up to {v - 1} pay the child price.",
         DefectType.STALE_REFERENCE),
        ("park.last_entry_hour", lambda v: f"Last entry is {v - 1}:00 sharp.", DefectType.CONTRADICTION),
        ("refund.full_hours", lambda v: f"Full refunds need {v // 24} days notice.", DefectType.WRONG_UNITS),
        ("ticket.group_min_size", lambda v: f"Groups larger than {v} get the group rate.", DefectType.MISSING_BOUNDARY),
    ]
    rng = random.Random(f"{game_seed(sprint)}-{sprint.release}-rewrite")
    for i, (key, render, defect) in enumerate(rng.sample(candidates, 2)):
        topic = next(t for t in topics_for(rules, None) if key in t.keys)
        truth = "Not approved by anyone. The real rule is: " + topic.render(rules)["clean"]
        out.append(extra_statement(f"S{start + i}", render(rules[key]), (key,), "Spec v2 (regenerated)", defect, truth))
    return out


def game_seed(sprint: "Sprint") -> object:
    return sprint.game.seed
