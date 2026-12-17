"""Two scripted reference teams that play a whole season.

They are not opponents. They show facilitators and developers what the
extremes look like, and the test suite uses them to check that the game
rewards good teamwork:

* ``messy`` says yes to everything, never asks questions, lets the hero carry
  the release, copies expected results from the build or from last release,
  promises a solid launch and falls for every retro trap.
* ``disciplined`` asks about unclear statements, checks in with quiet people,
  keeps a sustainable plan, writes two-sided boundary, negative and combined
  tests, keeps old tests up to date, and says honestly what is still risky.

The disciplined team cheats in one way: it knows which spec statements are
defective and what the right answer is. Real teams have to earn that through
conversation; the bot is a yardstick for what is possible.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Callable, Iterable

from .agreements import AGREEMENTS
from .engine import Game, SprintReport, Sprint
from .mistakes import CATALOG, detect
from .park import evaluate
from .rules import RIDE_NAMES, Rules
from .team import NoFocusLeft, Role, Trait
from .testsuite import TestCase, judge

GOOD_CHOICES = {
    "MARKETING_PROMISE": "align",
    "SICK_DAY": "rest",
    "CEO_DEADLINE": "negotiate",
    "SAFETY_AUDIT": "prepare",
    "SPEC_REWRITE": "review",
    "TEAM_CONFLICT": "facilitate",
    "VENDOR_UNITS": "convert",
    "PRICE_CHANGE": "next_release",
}
BAD_CHOICES = {
    "MARKETING_PROMISE": "ignore",
    "SICK_DAY": "push_through",
    "CEO_DEADLINE": "crunch",
    "SAFETY_AUDIT": "ignore",
    "SPEC_REWRITE": "accept",
    "TEAM_CONFLICT": "escalate",
    "VENDOR_UNITS": "ignore",
    "PRICE_CHANGE": "accept_now",
}
TRAPS = ["TRAP_OVERTIME", "TRAP_BLAME", "TRAP_SKIP_RETRO"]


# --------------------------------------------------------------- candidates
def _around(*values: int | None) -> list[int]:
    out: set[int] = set()
    for v in values:
        if v is not None:
            out |= {v - 1, v, v + 1}
    return sorted(out)


def candidate_tests(rules: Rules) -> list[tuple[str, dict[str, Any]]]:
    """Inputs a careful tester would consider: around every boundary, plus invalid input."""
    out: list[tuple[str, dict[str, Any]]] = []
    r = rules
    ages = _around(r["ticket.free_under_age"], r["ticket.child_max_age"], r["ticket.senior_min_age"]) + [-1, 30]
    groups = _around(r["ticket.group_min_size"], r["ticket.max_group_size"]) + [1]
    hours = _around(r["ticket.twilight_from_hour"], r["park.open_hour"], r["park.last_entry_hour"]) + [10]
    for age in ages:
        for day in ("MON", "SAT", "SUN"):
            out.append(("ticket", {"age": age, "day": day}))
    for g in groups:
        for age in (30, r["ticket.senior_min_age"], r["ticket.child_max_age"]):
            out.append(("ticket", {"age": age, "group_size": g}))
            out.append(("ticket", {"age": age, "group_size": g, "day": "SAT"}))
    for h in hours:
        for age in (30, r["ticket.child_max_age"], r["ticket.senior_min_age"]):
            out.append(("ticket", {"age": age, "arrival_hour": h}))
            out.append(("ticket", {"age": age, "arrival_hour": h, "day": "SUN",
                                   "group_size": r["ticket.group_min_size"]}))
    for ride in RIDE_NAMES:
        mh = r.get(f"ride.{ride}.min_height_cm", 110)
        acc = r.get(f"ride.{ride}.accompanied_min_cm")
        wind = r.get(f"ride.{ride}.max_wind_kmh")
        for h in _around(mh, acc):
            for adult in (False, True):
                out.append(("ride", {"ride": ride, "height_cm": h, "with_adult": adult}))
        for w in _around(wind) + [0]:
            out.append(("ride", {"ride": ride, "height_cm": (mh or 110) + 20, "wind_kmh": w}))
        out.append(("ride", {"ride": ride, "height_cm": -5}))
    for h in _around(r["refund.full_hours"], r["refund.partial_hours"]) + [-1, 0]:
        for weather in (False, True):
            out.append(("refund", {"price_cents": 4500, "hours_before": h, "weather_closure": weather}))
    out.append(("refund", {"price_cents": -100, "hours_before": 72}))
    out.append(("refund", {"price_cents": 0, "hours_before": 72}))  # a free child ticket
    return out


def best_tests(sprint: Sprint, budget: int) -> list[TestCase]:
    """Pick up to ``budget`` correct tests that cover the most uncovered targets and bugs."""
    rules, release = sprint.rules, sprint.release
    history = sprint.game.history(release)
    from .bugs import applicable
    mutants = [b.id for b in applicable(release, rules)]
    covered: set[tuple[str, str]] = set()
    killed: set[str] = set()
    for t in sprint.game.suite:
        res = judge(t, release, rules, history, None, mutants)
        killed |= res.kills
        covered |= res.sensitivity
    pool = []
    seen = set()
    for feature, inputs in candidate_tests(rules):
        key = (feature, tuple(sorted(inputs.items())))
        if key in seen:
            continue
        seen.add(key)
        expected = evaluate(feature, rules, _normal(feature, inputs))
        test = TestCase("", feature, _normal(feature, inputs), expected)
        res = judge(test, release, rules, history, None, mutants)
        pool.append((test, res.kills, res.sensitivity))
    changed = sprint.changed
    picked: list[TestCase] = []
    while len(picked) < budget and pool:
        def gain(item: tuple[TestCase, set[str], set[tuple[str, str]]]) -> float:
            _, kills, sens = item
            new_sens = {s for s in sens if s not in covered}
            return 3 * len(kills - killed) + sum(2 if k in changed else 0.5 for k, _ in new_sens)
        best = max(pool, key=gain)
        if gain(best) <= 0:
            break
        pool.remove(best)
        test, kills, sens = best
        killed |= kills
        covered |= sens
        test.title = _title(test)
        picked.append(test)
    return picked


def _normal(feature: str, inputs: dict[str, Any]) -> dict[str, Any]:
    from .park import normalize_inputs
    return normalize_inputs(feature, inputs)


def _title(test: TestCase) -> str:
    i = test.inputs
    if test.feature == "ticket":
        return f"ticket for age {i['age']}, group {i['group_size']}, {i['day']} at {i['arrival_hour']}h"
    if test.feature == "ride":
        return f"{i['ride']} at {i['height_cm']} cm, adult={i['with_adult']}, wind {i['wind_kmh']}"
    return f"refund {i['hours_before']}h before, weather={i['weather_closure']}"


# --------------------------------------------------------------- helpers
def _try(action: Callable[[], Any]) -> Any:
    try:
        return action()
    except (NoFocusLeft, ValueError):
        return None


def _writers(sprint: Sprint, roles: Iterable[Role]) -> list[str]:
    return [m.name for m in sprint.game.team if m.role in roles]


def _add_tests(sprint: Sprint, tests: list[TestCase], writers: list[str]) -> int:
    added = 0
    i = 0
    for test in tests:
        for _ in range(len(writers)):
            name = writers[i % len(writers)]
            i += 1
            if _try(lambda: sprint.add_test(test, author=name)) is not None:
                added += 1
                break
        else:
            break
    return added


def _focus(sprint: Sprint, roles: Iterable[Role]) -> float:
    return sum(m.focus_left for m in sprint.game.team if m.role in roles)


# --------------------------------------------------------------- profiles
def play_disciplined(sprint: Sprint) -> SprintReport:
    game = sprint.game
    # 1. talk before building: check in, then clarify every defective statement
    _try(sprint.check_in)
    qa = _writers(sprint, [Role.QA])
    for st in sprint.statements:
        if st.is_defective:
            _try(lambda: sprint.clarify(st.sid, qa[0] if qa else sprint.member_of(Role.PO).name))
    for event_id in list(sprint.pending_events()):
        if _try(lambda: sprint.decide(event_id, GOOD_CHOICES[event_id])) is None:
            _try(lambda: sprint.decide(event_id, BAD_CHOICES[event_id]))
    for st in sprint.statements:  # statements added by events
        if st.is_defective and st.sid not in sprint.clarified:
            _try(lambda: sprint.clarify(st.sid, qa[-1] if qa else sprint.member_of(Role.PO).name))

    # 2. engineering practices, then a plan that fits
    _try(lambda: sprint.use_practice("review"))
    _try(lambda: sprint.use_practice("unit_tests"))
    if any(m.trait is Trait.NEWCOMER for m in sprint.members(Role.DEV)):
        _try(lambda: sprint.use_practice("pairing"))
    for r in sprint.requests:
        sprint.decline_request(r.id)
    room = sprint.dev_focus() - sprint.info.build_points - 1
    for r in sorted(sprint.requests, key=lambda r: r.points):
        if r.points <= room:
            sprint.accept_request(r.id)
            room -= r.points

    # 3. keep old tests true, then add boundary tests
    for t in list(game.suite):
        if evaluate(t.feature, sprint.rules, t.inputs) != t.expected:
            sprint.retire_test(t.tid)
            fixed = TestCase("", t.feature, dict(t.inputs), evaluate(t.feature, sprint.rules, t.inputs), t.title)
            _add_tests(sprint, [fixed], _writers(sprint, [Role.QA, Role.PO, Role.SM]))
    writers = _writers(sprint, [Role.QA, Role.PO, Role.SM])
    budget = int(_focus(sprint, [Role.QA, Role.PO, Role.SM]) / 0.5)
    _add_tests(sprint, best_tests(sprint, budget), writers)

    sprint.build()
    sprint.run_tests()
    assert sprint.recommendation is not None
    sprint.communicate(sprint.recommendation.confidence)
    sprint.open_park()
    findings = detect(sprint)
    suggested = [CATALOG[f.mistake].agreement for f in findings]
    counts = Counter(a for a in suggested
                     if a and a not in game.agreements and not a.startswith("TRAP_"))
    add = [a for a, _ in counts.most_common(2)] or [a for a in AGREEMENTS
                                                    if not a.startswith("TRAP_") and a not in game.agreements][:1]
    return sprint.retro(add)


def play_messy(sprint: Sprint) -> SprintReport:
    game = sprint.game
    for r in sprint.requests:
        sprint.accept_request(r.id)
    for m in sprint.members(Role.DEV):
        if m.trait is Trait.HERO:
            _try(lambda: sprint.set_overtime(m.name))
    for event_id in list(sprint.pending_events()):
        if _try(lambda: sprint.decide(event_id, BAD_CHOICES[event_id])) is None:
            _try(lambda: sprint.decide(event_id, GOOD_CHOICES[event_id]))
    tester = _writers(sprint, [Role.QA])[0]
    old = game.rules_of(max(1, sprint.release - 1))
    # happy-path tests written from memory of last release
    happy = [
        ("ticket", {"age": 30}), ("ticket", {"age": 35}), ("ticket", {"age": 40, "day": "SAT"}),
        ("ticket", {"age": 8}), ("ride", {"ride": "thunder_loop", "height_cm": 150}),
        ("refund", {"price_cents": 4500, "hours_before": 100}),
    ]
    tests = []
    for feature, raw in happy:
        inputs = _normal(feature, raw)
        tests.append(TestCase("", feature, inputs, evaluate(feature, old, inputs)))
    _add_tests(sprint, tests, [tester])
    sprint.build()
    # "the system is the spec": explore and write down what it does
    for feature, raw in [("ticket", {"age": 12}), ("ride", {"ride": "pirate_splash", "height_cm": 100}),
                         ("refund", {"price_cents": 4500, "hours_before": 48}),
                         ("ticket", {"age": 65, "group_size": 10})]:
        inputs = _normal(feature, raw)
        seen = _try(lambda: sprint.explore(feature, inputs, tester))
        if seen is not None:
            _add_tests(sprint, [TestCase("", feature, inputs, seen)], [tester])
    sprint.run_tests()
    sprint.communicate("SOLID")
    sprint.open_park()
    trap = TRAPS[(sprint.release - 1) % len(TRAPS)]
    return sprint.retro([trap])


PROFILES: dict[str, Callable[[Sprint], SprintReport]] = {
    "disciplined": play_disciplined,
    "messy": play_messy,
}


def play_season(profile: str, seed: int | str = 1, difficulty: str = "normal") -> Game:
    if profile not in PROFILES:
        raise ValueError(f"profile must be one of {', '.join(PROFILES)}")
    game = Game(seed=seed, difficulty=difficulty)
    while not game.finished:
        PROFILES[profile](game.start_sprint())
    return game
