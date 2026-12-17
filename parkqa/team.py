"""The scrum team: roles, personal traits and the human limits behind the work.

Focus is the currency of a sprint: everything a person does costs focus.
Fatigue lowers next sprint's focus; morale shapes how the team reacts to bad news.
Traits are the human patterns that the mistake detectors look for.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from enum import Enum
from pathlib import Path


class Role(str, Enum):
    PO = "PO"
    SM = "SM"
    DEV = "DEV"
    QA = "QA"


ROLE_TITLES = {Role.PO: "Product Owner", Role.SM: "Scrum Master", Role.DEV: "Developer", Role.QA: "Tester"}


class Trait(str, Enum):
    STEADY = "STEADY"
    HERO = "HERO"
    QUIET = "QUIET"
    NEWCOMER = "NEWCOMER"
    PERFECTIONIST = "PERFECTIONIST"
    PEOPLE_PLEASER = "PEOPLE_PLEASER"


TRAIT_INFO = {
    Trait.STEADY: "Reliable and calm. No special pattern.",
    Trait.HERO: "Jumps in to save the sprint and absorbs crunch alone. That hides problems and burns them out.",
    Trait.QUIET: "Notices spec problems early but only speaks up when someone explicitly asks.",
    Trait.NEWCOMER: "New to the park's domain. Less focus, and more bugs when working without a pair.",
    Trait.PERFECTIONIST: "Morale drops sharply when the team ships with known gaps.",
    Trait.PEOPLE_PLEASER: "Says yes to stakeholders by default. Every request starts out accepted.",
}


class NoFocusLeft(RuntimeError):
    """A person tried to do more than they have focus for this sprint."""


@dataclass
class Member:
    name: str
    role: Role
    trait: Trait = Trait.STEADY
    morale: int = 70
    fatigue: int = 10
    focus_left: float = 0.0
    overtime: bool = False

    @property
    def base_focus(self) -> int:
        return 8 if self.trait is Trait.NEWCOMER else 10

    @property
    def title(self) -> str:
        return f"{self.name} ({ROLE_TITLES[self.role]}, {self.trait.value.lower().replace('_', ' ')})"

    def start_sprint(self) -> None:
        self.overtime = False
        self.focus_left = round(self.base_focus * (1 - self.fatigue / 200))

    def spend(self, amount: float, what: str) -> None:
        if amount > self.focus_left + 1e-9:
            raise NoFocusLeft(
                f"{self.name} has {self.focus_left:g} focus left and cannot spend {amount:g} on {what}. "
                f"People have limits, so re-plan or ask someone else."
            )
        self.focus_left -= amount

    def adjust(self, morale: int = 0, fatigue: int = 0) -> None:
        self.morale = max(0, min(100, self.morale + morale))
        self.fatigue = max(0, min(100, self.fatigue + fatigue))


def default_team() -> list[Member]:
    return [
        Member("Priya", Role.PO, Trait.PEOPLE_PLEASER),
        Member("Sam", Role.SM, Trait.STEADY),
        Member("Dmitri", Role.DEV, Trait.HERO),
        Member("Lena", Role.DEV, Trait.NEWCOMER),
        Member("Quinn", Role.QA, Trait.QUIET),
        Member("Ravi", Role.QA, Trait.PERFECTIONIST),
    ]


def validate_team(team: list[Member]) -> None:
    names = [m.name.lower() for m in team]
    if len(set(names)) != len(names):
        raise ValueError("team member names must be unique")
    for role, needed in ((Role.PO, 1), (Role.SM, 1)):
        if sum(m.role is role for m in team) != needed:
            raise ValueError(f"the team needs exactly one {ROLE_TITLES[role]}")
    if not any(m.role is Role.DEV for m in team):
        raise ValueError("the team needs at least one Developer")


def load_team(path: str | Path) -> list[Member]:
    """Load a roster: ``[{"name": "Ana", "role": "QA", "trait": "QUIET"}, ...]``."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    team = [
        Member(entry["name"], Role(entry["role"].upper()), Trait(entry.get("trait", "STEADY").upper()))
        for entry in data
    ]
    validate_team(team)
    return team
