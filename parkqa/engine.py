"""The game loop: a season of releases, each played as one sprint.

A sprint moves through fixed phases::

    PLANNING  read the spec, flag and clarify statements, accept or decline
              stakeholder requests, decide events, pick practices, write tests
    BUILT     the developers build; bugs get in (more if the spec was unclear,
              people were exhausted or practices were skipped). Testers may
              explore the build and keep writing tests.
    TESTED    the suite runs: caught bugs are fixed, the rest will escape.
              The game recommends an honest release confidence.
    COMMUNICATED  the PO tells stakeholders what to expect.
    OPENED    the park opens: escaped bugs become incidents, trust moves.
    DONE      the retrospective: agreements, morale, fatigue, and the list of
              mistakes the team made, individually and together.

Everything is deterministic for a given seed, so a facilitator can replay a
session or compare two teams on the same season.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping

from . import agreements as agreements_mod
from . import events as events_mod
from .bugs import BUGS_BY_ID, Bug, applicable, candidates
from .mistakes import Finding, detect, improvements
from .park import evaluate, normalize_inputs
from .rules import RELEASES, Release, Rules, release, rules_for
from .spec import DefectType, Statement, extra_statement, generate_spec, topic_of
from .stakeholders import (
    CONFIDENCE_RANK,
    STAKEHOLDERS,
    Confidence,
    Recommendation,
    Request,
    expectation_messages,
    recommend,
    requests_for,
)
from .team import Member, NoFocusLeft, Role, Trait, default_team, validate_team
from .testsuite import SuiteAnalysis, TestCase, Verdict, analyze, parse_line

DIFFICULTIES = ("easy", "normal", "hard")

# What happens when nobody makes a decision: not deciding is a decision too.
EVENT_DEFAULTS = {
    "MARKETING_PROMISE": "ignore",
    "SICK_DAY": "push_through",
    "CEO_DEADLINE": "crunch",
    "SAFETY_AUDIT": "ignore",
    "SPEC_REWRITE": "accept",
    "TEAM_CONFLICT": "ignore",
    "VENDOR_UNITS": "ignore",
    "PRICE_CHANGE": "accept_now",
}

PRACTICES = ("review", "unit_tests", "pairing")
INCIDENT_DAYS = 7  # how long an escaped bug hurts before the hotfix


class Phase(str, Enum):
    PLANNING = "PLANNING"
    BUILT = "BUILT"
    TESTED = "TESTED"
    COMMUNICATED = "COMMUNICATED"
    OPENED = "OPENED"
    DONE = "DONE"


class PhaseError(RuntimeError):
    """An action was tried in the wrong phase of the sprint."""


@dataclass
class Incident:
    bug: str
    stakeholder: str
    story: str
    safety: bool
    complaints: int
    revenue_lost_eur: int
    trust_loss: int


@dataclass
class SprintReport:
    release: int
    name: str
    recommendation: Recommendation
    communicated: Confidence
    analysis: SuiteAnalysis
    spec_total: int
    spec_defective: int
    spec_recall: float
    build_bugs: list[str]
    caught: list[str]
    escaped: list[str]
    incidents: list[Incident]
    delivered: list[str]
    slipped: list[str]
    declined: list[str]
    trust: dict[str, int]
    trust_delta: dict[str, int]
    reputation: int
    messages: dict[str, list[str]]
    findings: list[Finding]
    improvements: list[str]
    team: list[dict[str, Any]]
    agreements: list[str]
    log: list[str]
    capacity: float
    committed: float
    false_alarms: int


class Game:
    """A season at the park: one sprint per release."""

    def __init__(
        self,
        team: list[Member] | None = None,
        seed: int | str = 1,
        difficulty: str = "normal",
        last_release: int | None = None,
    ) -> None:
        if difficulty not in DIFFICULTIES:
            raise ValueError(f"difficulty must be one of {', '.join(DIFFICULTIES)}")
        self.team = team if team is not None else default_team()
        validate_team(self.team)
        self.seed = seed
        self.difficulty = difficulty
        self.last_release = last_release or len(RELEASES)
        if not 1 <= self.last_release <= len(RELEASES):
            raise ValueError(f"last_release must be between 1 and {len(RELEASES)}")
        self.extra_changes: dict[int, dict[str, Any]] = {}
        self.trust: dict[str, int] = {s: 60 for s in STAKEHOLDERS}
        self.reputation = 70
        self.suite: list[TestCase] = []
        self.agreements: list[str] = []
        self.escaped_open: set[str] = set()
        self.reports: list[SprintReport] = []
        self.spare_history: list[float] = []
        self.overtime_last_sprint: set[str] = set()
        self.sprint: Sprint | None = None
        self._next_tid = 1

    # ------------------------------------------------------------------ state
    @property
    def release_number(self) -> int:
        return len(self.reports) + 1

    @property
    def finished(self) -> bool:
        return len(self.reports) >= self.last_release

    def rules_of(self, number: int) -> Rules:
        return rules_for(number, self.extra_changes)

    def history(self, upto: int) -> dict[int, Rules]:
        return {n: self.rules_of(n) for n in range(1, upto + 1)}

    def has(self, agreement: str) -> bool:
        return agreement in self.agreements

    def change_trust(self, stakeholder: str, delta: int) -> None:
        self.trust[stakeholder] = max(0, min(100, self.trust[stakeholder] + delta))

    def new_tid(self) -> str:
        tid = f"T{self._next_tid}"
        self._next_tid += 1
        return tid

    def start_sprint(self) -> "Sprint":
        if self.finished:
            raise PhaseError("the season is over")
        if self.sprint is not None:
            raise PhaseError("finish the current sprint (retro) first")
        self.sprint = Sprint(self)
        return self.sprint

    def score(self) -> dict[str, Any]:
        findings = [f for r in self.reports for f in r.findings]
        return {
            "releases": len(self.reports),
            "reputation": self.reputation,
            "average_trust": round(sum(self.trust.values()) / len(self.trust), 1),
            "escaped_bugs": sum(len(r.escaped) for r in self.reports),
            "escaped_safety_bugs": sum(1 for r in self.reports for i in r.incidents if i.safety),
            "mistakes": len(findings),
            "average_morale": round(sum(m.morale for m in self.team) / len(self.team), 1),
            "average_fatigue": round(sum(m.fatigue for m in self.team) / len(self.team), 1),
        }


class Sprint:
    """One release, played as one sprint."""

    def __init__(self, game: Game) -> None:
        self.game = game
        self.release = game.release_number
        self.info: Release = release(self.release)
        self.older: Rules | None = game.rules_of(self.release - 1) if self.release > 1 else None
        self.rules: Rules = game.rules_of(self.release)
        self.changed: set[str] = self.rules.changed_since(self.older)
        self.phase = Phase.PLANNING
        self.log: list[str] = []

        self.statements: list[Statement] = generate_spec(
            self.release, self.rules, self.older, self._rng("spec"), game.difficulty
        )
        self.clarified: set[str] = set()
        self.flagged: set[str] = set()
        self.false_flags: set[str] = set()
        self.free_clarifications = 3 if game.has("THREE_AMIGOS") else 0

        self.requests: list[Request] = requests_for(self.release)
        po = self.member_of(Role.PO)
        self.accepted: set[str] = {r.id for r in self.requests} if po.trait is Trait.PEOPLE_PLEASER else set()
        if self.accepted:
            self.log.append(f"{po.name} already said yes to every request before planning started.")
        self.declined: set[str] = set()
        self.deferred_by_deadline: list[str] = []

        self.practices = {p: False for p in PRACTICES}
        self.overtime: set[str] = set()
        self.trust_penalties: dict[str, int] = {}
        self.fatigue_extra: dict[str, int] = {}
        self.risk_extra = 0.0
        self.bug_boost: dict[str, float] = {}
        self.audit: str | None = None

        self.start_fatigue = {m.name: m.fatigue for m in game.team}
        for m in game.team:
            m.start_sprint()
            if game.has("TRAP_SKIP_RETRO"):
                m.focus_left += 1
        if game.has("TRAP_OVERTIME"):
            for m in game.team:
                self.set_overtime_for(m)

        blame = game.has("TRAP_BLAME")
        self.insights_revealed = game.has("ROUND_ROBIN") and not blame
        self.quiet_insights: dict[str, list[str]] = {}
        defective = [s.sid for s in self.statements if s.is_defective]
        for m in game.team:
            if m.trait is Trait.QUIET and defective and not blame:
                rng = self._rng(f"quiet-{m.name}")
                self.quiet_insights[m.name] = sorted(rng.sample(defective, max(1, len(defective) // 2)),
                                                     key=lambda sid: int(sid[1:]))

        rng = self._rng("events")
        self.events: list[str] = []
        self.event_people: dict[str, dict[str, str]] = {}
        self.event_choices: dict[str, str] = {}
        for event_id in events_mod.pick_events(self, rng):
            self.events.append(event_id)
            self.event_people[event_id] = events_mod.cast(self, event_id, rng)

        # filled in later phases
        self.capacity = 0.0
        self.committed = 0.0
        self.crunch_by: list[str] = []
        self.crunch_deficit = 0.0
        self.accepted_at_build: list[str] = []
        self.slipped: list[str] = []
        self.build_bugs: set[str] = set()
        self.injected: set[str] = set()
        self.bug_topics: set[str] = set()
        self.caught: set[str] = set()
        self.escaped: set[str] = set()
        self.analysis: SuiteAnalysis | None = None
        self.recommendation: Recommendation | None = None
        self.communicated: Confidence | None = None
        self.messages: dict[str, list[str]] = {}
        self.incidents: list[Incident] = []
        self.false_alarms = 0
        self.explored = 0
        self.retro_added: list[str] = []
        self.retro_skipped = False
        self._trust_before = dict(game.trust)

    # --------------------------------------------------------------- helpers
    def _rng(self, purpose: str) -> random.Random:
        return random.Random(f"{self.game.seed}-{self.release}-{purpose}")

    def _require(self, *phases: Phase) -> None:
        if self.phase not in phases:
            allowed = " or ".join(p.value for p in phases)
            raise PhaseError(f"this can only be done in {allowed}; the sprint is in {self.phase.value}")

    def member(self, name: str) -> Member:
        for m in self.game.team:
            if m.name.lower() == name.strip().lower():
                return m
        raise ValueError(f"nobody called {name!r} is on the team")

    def has_member(self, name: str) -> bool:
        return any(m.name.lower() == name.strip().lower() for m in self.game.team)

    def member_of(self, role: Role) -> Member:
        for m in self.game.team:
            if m.role is role:
                return m
        raise ValueError(f"the team has no {role.value}")

    def members(self, role: Role) -> list[Member]:
        return [m for m in self.game.team if m.role is role]

    def statement(self, sid: str) -> Statement:
        for s in self.statements:
            if s.sid.lower() == sid.strip().lower():
                return s
        raise ValueError(f"no statement {sid!r} in the spec")

    @staticmethod
    def bug(bug_id: str) -> Bug:
        return BUGS_BY_ID[bug_id]

    def dev_focus(self) -> float:
        return sum(m.focus_left for m in self.members(Role.DEV))

    def spend_dev_focus(self, amount: float, what: str) -> None:
        devs = self.members(Role.DEV)
        if amount > self.dev_focus() + 1e-9:
            raise NoFocusLeft(f"the developers have {self.dev_focus():g} focus left together, not {amount:g} for {what}")
        remaining = amount
        for m in sorted(devs, key=lambda d: -d.focus_left):
            part = min(m.focus_left, remaining)
            m.focus_left -= part
            remaining -= part
            if remaining <= 1e-9:
                break

    def set_overtime_for(self, member: Member) -> bool:
        if self.game.has("SUSTAINABLE_PACE"):
            self.log.append(f"Sustainable pace: {member.name} does not work overtime.")
            return False
        if not member.overtime:
            member.overtime = True
            member.focus_left += 3
            self.overtime.add(member.name)
        return True

    @property
    def spec_recall(self) -> float:
        defective = [s for s in self.statements if s.is_defective]
        if not defective:
            return 1.0
        found = [s for s in defective if s.sid in self.flagged or s.sid in self.clarified]
        return len(found) / len(defective)

    def unresolved_topics(self) -> set[str]:
        return {s.topic for s in self.statements if s.is_defective and s.sid not in self.clarified and s.topic}

    # ---------------------------------------------------------------- planning
    def flag(self, sid: str) -> bool:
        """Mark a statement as suspicious. Free; returns whether it really is defective (shown after the sprint)."""
        self._require(Phase.PLANNING)
        st = self.statement(sid)
        self.flagged.add(st.sid)
        if not st.is_defective:
            self.false_flags.add(st.sid)
        return st.is_defective

    def clarify(self, sid: str, asker: str) -> str:
        """Ask the PO what a statement really means. Costs the asker's and the PO's focus."""
        self._require(Phase.PLANNING, Phase.BUILT)
        st = self.statement(sid)
        who = self.member(asker)
        po = self.member_of(Role.PO)
        if self.free_clarifications > 0:
            self.free_clarifications -= 1
            cost_note = " (three amigos: no extra cost)"
        else:
            need = {who.name: 0.5}
            need[po.name] = need.get(po.name, 0) + 0.5
            for name, amount in need.items():
                m = self.member(name)
                if amount > m.focus_left + 1e-9:
                    raise NoFocusLeft(f"{m.name} has {m.focus_left:g} focus left and cannot spend {amount:g} on a clarification")
            for name, amount in need.items():
                self.member(name).spend(amount, f"clarifying {st.sid}")
            cost_note = ""
        self.clarified.add(st.sid)
        if st.is_defective:
            self.flagged.add(st.sid)
            answer = f"{po.name}: '{st.sid} is not right. {st.truth}'"
        else:
            answer = f"{po.name}: '{st.sid} is correct as written.'"
        self.log.append(f"{who.name} asked about {st.sid}{cost_note}.")
        return answer

    def check_in(self) -> list[str]:
        """The Scrum Master asks everyone, by name, for doubts. Costs the SM 1 focus."""
        self._require(Phase.PLANNING)
        sm = self.member_of(Role.SM)
        sm.spend(1, "a check-in round")
        self.insights_revealed = True
        lines = []
        if self.game.has("TRAP_BLAME"):
            lines.append("Nobody says much. After last retro, raising doubts feels risky.")
            self.insights_revealed = False
            return lines
        for name, sids in self.quiet_insights.items():
            lines.append(f"{name}: 'Since you ask... I am not sure about {', '.join(sids)}.'")
        if not lines:
            lines.append("Everybody says they are fine.")
        return lines

    def accept_request(self, request_id: str) -> None:
        self._require(Phase.PLANNING)
        r = self._request(request_id)
        self.accepted.add(r.id)
        self.declined.discard(r.id)

    def decline_request(self, request_id: str) -> None:
        self._require(Phase.PLANNING)
        r = self._request(request_id)
        self.accepted.discard(r.id)
        self.declined.add(r.id)

    def _request(self, request_id: str) -> Request:
        for r in self.requests:
            if r.id.lower() == request_id.strip().lower():
                return r
        raise ValueError(f"no request {request_id!r} this release")

    def set_overtime(self, name: str) -> None:
        self._require(Phase.PLANNING)
        if self.game.has("SUSTAINABLE_PACE"):
            raise ValueError("the team agreed on a sustainable pace: no overtime")
        self.set_overtime_for(self.member(name))

    def use_practice(self, practice: str) -> None:
        """Code review, unit tests or pairing: each costs every developer 1 focus."""
        self._require(Phase.PLANNING)
        if practice not in PRACTICES:
            raise ValueError(f"practice must be one of {', '.join(PRACTICES)}")
        if self.practices[practice]:
            return
        devs = self.members(Role.DEV)
        if practice == "pairing" and len(devs) < 2:
            raise ValueError("pairing needs two developers")
        short = [d.name for d in devs if d.focus_left < 1]
        if short:
            raise NoFocusLeft(f"{', '.join(short)} has no focus left for {practice}")
        for d in devs:
            d.spend(1, practice)
        self.practices[practice] = True

    def decide(self, event_id: str, key: str) -> str:
        self._require(Phase.PLANNING)
        if event_id not in self.events:
            raise ValueError(f"{event_id} is not happening this sprint")
        if event_id in self.event_choices:
            raise ValueError(f"{event_id} was already decided")
        line = events_mod.apply(self, event_id, key)
        self.event_choices[event_id] = key
        self.log.append(line)
        return line

    def pending_events(self) -> list[str]:
        return [e for e in self.events if e not in self.event_choices]

    def add_rewritten_statements(self) -> list[Statement]:
        added = events_mod.rewritten_statements(self, len(self.statements) + 1)
        self.statements.extend(added)
        return added

    def apply_rule_change(self, changes: Mapping[str, Any], source: str, text: str) -> None:
        self.game.extra_changes.setdefault(self.release, {}).update(changes)
        self.rules = self.game.rules_of(self.release)
        self.changed = self.rules.changed_since(self.older)
        self.statements.append(
            extra_statement(f"S{len(self.statements) + 1}", text, tuple(changes), source)
        )

    def capacity_preview(self) -> dict[str, float]:
        request_points = sum(r.points for r in self.requests if r.id in self.accepted)
        return {
            "developer_focus": self.dev_focus(),
            "build_points": self.info.build_points,
            "request_points": request_points,
            "needed": self.info.build_points + request_points,
        }

    def coverage_gaps(self) -> dict[str, list[str]]:
        """Which changed rules have no (or one-sided) boundary tests. Needs the BOUNDARY_CHECKLIST agreement."""
        if not self.game.has("BOUNDARY_CHECKLIST"):
            raise PhaseError("adopt the BOUNDARY_CHECKLIST agreement in a retro to use this")
        a = analyze(self.game.suite, self.release, self.rules, self.game.history(self.release))
        return {"untested": a.untested_keys, "one_sided": a.one_sided_keys}

    # ------------------------------------------------------------------- tests
    def add_test(self, test: TestCase | str, author: str | None = None) -> TestCase:
        """Add a test (a TestCase or a line like ``ticket age=12 => 30.00 | title``)."""
        self._require(Phase.PLANNING, Phase.BUILT)
        if author is None:
            author = test.author if isinstance(test, TestCase) and test.author else self._default_author()
        who = self.member(author)
        if isinstance(test, str):
            test = parse_line(test, who.name)
        cost = 1.0 if who.role is Role.DEV and not self.game.has("WHOLE_TEAM_TESTING") else 0.5
        who.spend(cost, "writing a test")
        test.author = who.name
        test.tid = self.game.new_tid()
        test.release_added = self.release
        self.game.suite.append(test)
        return test

    def _default_author(self) -> str:
        qa = self.members(Role.QA)
        return (qa or self.game.team)[0].name

    def retire_test(self, tid: str) -> None:
        self._require(Phase.PLANNING, Phase.BUILT)
        before = len(self.game.suite)
        self.game.suite = [t for t in self.game.suite if t.tid.lower() != tid.strip().lower()]
        if len(self.game.suite) == before:
            raise ValueError(f"no test {tid!r} in the suite")

    def explore(self, feature: str, inputs: Mapping[str, Any], who: str | None = None) -> Any:
        """Try a request on the built system and see what it does. Not an oracle!"""
        self._require(Phase.BUILT)
        person = self.member(who or self._default_author())
        person.spend(0.25, "exploring the build")
        self.explored += 1
        return evaluate(feature, self.rules, normalize_inputs(feature, inputs), frozenset(self.build_bugs))

    # ------------------------------------------------------------------- build
    def build(self) -> list[str]:
        self._require(Phase.PLANNING)
        notes: list[str] = []
        for event_id in self.pending_events():
            key = EVENT_DEFAULTS[event_id]
            line = events_mod.apply(self, event_id, key)
            self.event_choices[event_id] = key
            notes.append(f"Nobody decided on {event_id}, so it defaulted to '{key}'. {line}")

        phantoms = [s for s in self.statements if s.defect is DefectType.PHANTOM_FEATURE
                    and s.sid not in self.flagged and s.sid not in self.clarified]
        request_points = sum(r.points for r in self.requests if r.id in self.accepted)
        self.committed = float(self.info.build_points + request_points + 2 * len(phantoms))
        self.capacity = self.dev_focus()
        self.accepted_at_build = sorted(self.accepted)
        if phantoms:
            notes.append(f"Developers spent {2 * len(phantoms)} focus building something nobody asked for.")

        devs = self.members(Role.DEV)
        crunch = False
        if self.capacity + 1e-9 >= self.committed:
            self.spend_dev_focus(self.committed, "building the release")
        else:
            deficit = self.committed - self.capacity
            for d in devs:
                d.focus_left = 0.0
            cover = 0.0 if self.game.has("SUSTAINABLE_PACE") else min(deficit, 2.0 * len(devs))
            if cover > 0:
                crunch = True
                self.crunch_deficit = cover
                heroes = [d for d in devs if d.trait is Trait.HERO]
                if heroes:
                    hero = heroes[0]
                    self.crunch_by = [hero.name]
                    self.fatigue_extra[hero.name] = self.fatigue_extra.get(hero.name, 0) + int(cover * 4)
                    notes.append(f"{hero.name} quietly worked nights to cover {cover:g} focus of missing capacity.")
                else:
                    self.crunch_by = [d.name for d in devs]
                    for d in devs:
                        self.fatigue_extra[d.name] = self.fatigue_extra.get(d.name, 0) + int(cover * 2)
                    notes.append(f"The developers crunched to cover {cover:g} focus of missing capacity.")
            remaining = deficit - cover
            for r in sorted((r for r in self.requests if r.id in self.accepted), key=lambda r: -r.points):
                if remaining <= 1e-9:
                    break
                self.slipped.append(r.id)
                remaining -= r.points
            if self.slipped:
                notes.append("Slipped out of the release: " + ", ".join(self.slipped) + ".")

        self._inject_bugs(crunch)
        self.phase = Phase.BUILT
        self.log.extend(notes)
        notes.append(f"The build is ready. {len(self.build_bugs)} bug(s) are hiding in it (you cannot see which).")
        return notes

    def _inject_bugs(self, crunch: bool) -> None:
        rng = self._rng("build")
        unresolved = self.unresolved_topics()
        devs = self.members(Role.DEV)
        avg_fatigue = sum(d.fatigue + self.fatigue_extra.get(d.name, 0) for d in devs) / len(devs)
        newcomer_alone = any(d.trait is Trait.NEWCOMER for d in devs) and not self.practices["pairing"]
        cands = candidates(self.release, self.rules, self.changed)
        cand_ids = {b.id for b in cands}
        for bug in cands:
            p = 0.30
            topics = {topic_of(k) for k in bug.keys}
            if topics & unresolved:
                p += 0.25
            if crunch:
                p += 0.10
            if avg_fatigue > 50:
                p += 0.10
            if newcomer_alone:
                p += 0.08
            if self.practices["review"]:
                p -= 0.15
            if self.practices["unit_tests"]:
                p -= 0.10
            if self.practices["pairing"]:
                p -= 0.05
            p += self.risk_extra + self.bug_boost.get(bug.id, 0.0)
            p = max(0.02, min(0.9, p))
            if rng.random() < p:
                self.injected.add(bug.id)
                self.bug_topics |= {t for t in topics if t}
        for bug in applicable(self.release, self.rules):
            if bug.id not in cand_ids and rng.random() < 0.04:
                self.injected.add(bug.id)
        still_open = {b for b in self.game.escaped_open if BUGS_BY_ID[b].applies(self.release, self.rules)}
        self.build_bugs = self.injected | still_open

    # ------------------------------------------------------------------ verify
    def run_tests(self) -> SuiteAnalysis:
        self._require(Phase.BUILT)
        a = analyze(self.game.suite, self.release, self.rules, self.game.history(self.release),
                    frozenset(self.build_bugs))
        self.analysis = a
        self.caught = self.build_bugs & a.killed
        self.escaped = self.build_bugs - self.caught
        for r in a.results:
            if r.verdict in (Verdict.STALE, Verdict.WRONG) and r.fails_on_build:
                self.false_alarms += 1
                if self.dev_focus() >= 0.5:
                    self.spend_dev_focus(0.5, "chasing a false alarm")
        if self.false_alarms:
            self.log.append(f"Developers chased {self.false_alarms} failing test(s) that were wrong, not the code.")
        if self.caught:
            self.log.append(f"Tests caught {len(self.caught)} bug(s); they are fixed before opening.")
        self.recommendation = recommend(a.changed_score, a.score, self.spec_recall, a.bad_tests, a.untested_keys)
        self.phase = Phase.TESTED
        return a

    # ----------------------------------------------------------- communicate
    def delivered(self) -> list[str]:
        return [r for r in self.accepted_at_build if r not in self.slipped]

    def communicate(self, confidence: Confidence | str) -> dict[str, list[str]]:
        self._require(Phase.TESTED)
        assert self.analysis is not None
        conf = Confidence(confidence.upper() if isinstance(confidence, str) else confidence)
        self.communicated = conf
        by_id = {r.id: r for r in self.requests}
        deferred_ids = [r.id for r in self.requests if r.id not in self.delivered()]
        risks = list(self.analysis.untested_keys) if (conf is not Confidence.SOLID or self.game.has("RISK_RADAR")) else []
        spare = sum(self.game.spare_history) / len(self.game.spare_history) if self.game.spare_history else max(
            0.0, self.capacity - self.committed)
        self.messages = expectation_messages(
            self.release, self.game.last_release, conf,
            [by_id[i] for i in self.delivered()], [by_id[i] for i in deferred_ids],
            self.analysis.feature_score, risks, spare,
        )
        self.phase = Phase.COMMUNICATED
        return self.messages

    # ------------------------------------------------------------------ open
    def open_park(self) -> list[Incident]:
        if self.phase is Phase.TESTED:
            self.log.append("Nobody told the stakeholders anything, so they assume everything works.")
            self.communicate(Confidence.SOLID)
        self._require(Phase.COMMUNICATED)
        assert self.analysis is not None and self.recommendation is not None and self.communicated is not None
        game = self.game
        overpromised = CONFIDENCE_RANK[self.communicated] > CONFIDENCE_RANK[self.recommendation.confidence]
        honest = self.communicated is not Confidence.SOLID
        untested = set(self.analysis.untested_keys)
        for bug_id in sorted(self.escaped):
            bug = BUGS_BY_ID[bug_id]
            loss = 4 + (15 if bug.impact.safety else 0)
            if overpromised:
                loss *= 2
            elif honest or (game.has("RISK_RADAR") and set(bug.keys) & untested):
                loss = loss // 2
            game.change_trust(bug.impact.stakeholder, -loss)
            game.reputation = max(0, game.reputation - (8 if bug.impact.safety else 2))
            self.incidents.append(Incident(
                bug_id, bug.impact.stakeholder, bug.impact.story, bug.impact.safety,
                bug.impact.complaints_per_day * INCIDENT_DAYS, bug.impact.revenue_eur_per_day * INCIDENT_DAYS, loss,
            ))
        by_id = {r.id: r for r in self.requests}
        for rid in self.delivered():
            game.change_trust(by_id[rid].stakeholder, 5)
        for rid in self.slipped:
            game.change_trust(by_id[rid].stakeholder, -8)
        for rid in self.declined:
            game.change_trust(by_id[rid].stakeholder, -3)
        for sid, penalty in self.trust_penalties.items():
            game.change_trust(sid, -penalty)
        if self.audit:
            ride_ok = self.analysis.feature_score.get("ride", 0.0) >= 0.7
            if self.audit == "prepare":
                game.change_trust("safety", 6 if ride_ok else -2)
            elif not ride_ok:
                game.change_trust("safety", -12)
                self.log.append("The safety audit found weak ride checks and nobody had prepared.")
        if not self.escaped and not self.slipped:
            game.reputation = min(100, game.reputation + 3)
        game.escaped_open = set(self.escaped)
        self.phase = Phase.OPENED
        return self.incidents

    # ----------------------------------------------------------------- retro
    def retro(self, add: list[str] | None = None, skip: bool = False) -> SprintReport:
        self._require(Phase.OPENED)
        game = self.game
        forced_skip = game.has("TRAP_SKIP_RETRO")
        self.retro_skipped = skip or forced_skip
        # traps last for one sprint
        game.agreements = [a for a in game.agreements if not a.startswith("TRAP_")]
        new = [] if self.retro_skipped else agreements_mod.validate(add or [])
        self.retro_added = new
        for a in new:
            if a not in game.agreements:
                game.agreements.append(a)
        helpful = [a for a in game.agreements if not a.startswith("TRAP_")]
        while len(helpful) > agreements_mod.MAX_ACTIVE:
            game.agreements.remove(helpful.pop(0))

        blameless = "BLAMELESS" in game.agreements
        for m in game.team:
            recovery = 20 if "SUSTAINABLE_PACE" in game.agreements else 10
            fatigue = (15 if m.overtime else 0) - recovery + self.fatigue_extra.get(m.name, 0)
            morale = 5 if not self.escaped else -min(15, 3 * len(self.escaped)) // (2 if blameless else 1)
            if m.trait is Trait.PERFECTIONIST and (self.escaped or self.analysis.untested_keys):
                morale -= 8
            if m.overtime:
                morale -= 2
            if "TRAP_BLAME" in new:
                morale -= 8
            m.adjust(morale=morale, fatigue=fatigue)

        game.overtime_last_sprint = set(self.overtime)
        game.spare_history.append(max(0.0, self.capacity - self.committed))
        findings = detect(self)
        report = SprintReport(
            release=self.release,
            name=self.info.name,
            recommendation=self.recommendation,
            communicated=self.communicated,
            analysis=self.analysis,
            spec_total=len(self.statements),
            spec_defective=sum(1 for s in self.statements if s.is_defective),
            spec_recall=self.spec_recall,
            build_bugs=sorted(self.build_bugs),
            caught=sorted(self.caught),
            escaped=sorted(self.escaped),
            incidents=self.incidents,
            delivered=self.delivered(),
            slipped=list(self.slipped),
            declined=sorted(self.declined | set(self.deferred_by_deadline)),
            trust=dict(game.trust),
            trust_delta={k: game.trust[k] - self._trust_before[k] for k in game.trust},
            reputation=game.reputation,
            messages=self.messages,
            findings=findings,
            improvements=improvements(findings),
            team=[{"name": m.name, "role": m.role.value, "trait": m.trait.value,
                   "morale": m.morale, "fatigue": m.fatigue} for m in game.team],
            agreements=list(game.agreements),
            log=list(self.log),
            capacity=self.capacity,
            committed=self.committed,
            false_alarms=self.false_alarms,
        )
        game.reports.append(report)
        game.sprint = None
        self.phase = Phase.DONE
        return report
