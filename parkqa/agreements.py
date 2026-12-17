"""Working agreements the team can adopt at a retrospective.

Good agreements change the rules of the next sprint in the team's favour.
Traps look attractive in a tired retro and make the next sprint worse.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Agreement:
    id: str
    title: str
    effect: str
    trap: bool = False


AGREEMENTS: dict[str, Agreement] = {
    a.id: a
    for a in (
        Agreement("THREE_AMIGOS", "Three amigos before building",
                  "PO, a developer and a tester read the spec together: the first 3 clarifications cost nobody focus."),
        Agreement("BOUNDARY_CHECKLIST", "Boundary checklist",
                  "Before the build, the team may list which changed rules have no boundary tests yet."),
        Agreement("WHOLE_TEAM_TESTING", "The whole team tests",
                  "Developers write tests at the same cost as testers (instead of double)."),
        Agreement("ROUND_ROBIN", "Everyone speaks in refinement",
                  "Quiet team members' doubts about the spec are heard automatically."),
        Agreement("SUSTAINABLE_PACE", "Sustainable pace",
                  "No overtime. Fatigue recovers twice as fast between sprints."),
        Agreement("BLAMELESS", "Blameless incident reviews",
                  "Escaped bugs cost the team half as much morale."),
        Agreement("RISK_RADAR", "Risk radar in every release note",
                  "Stakeholders are always told which changes are untested: bugs there cost half the trust."),
        Agreement("TRAP_OVERTIME", "'We will just work harder'",
                  "Everybody works overtime next sprint. More focus, much more fatigue.", trap=True),
        Agreement("TRAP_BLAME", "'Find out whose fault it was'",
                  "Everybody loses morale, and quiet people stop raising doubts.", trap=True),
        Agreement("TRAP_SKIP_RETRO", "'Retros are a waste of time'",
                  "No retro next time: one extra focus for everybody, and no new agreements.", trap=True),
    )
}

MAX_NEW_PER_RETRO = 2
MAX_ACTIVE = 3


def validate(ids: list[str]) -> list[str]:
    unknown = [i for i in ids if i not in AGREEMENTS]
    if unknown:
        raise ValueError(f"unknown agreement(s): {', '.join(unknown)}. Choose from {', '.join(AGREEMENTS)}")
    if len(ids) > MAX_NEW_PER_RETRO:
        raise ValueError(f"a retro can adopt at most {MAX_NEW_PER_RETRO} new agreements; change is hard")
    return list(dict.fromkeys(ids))
