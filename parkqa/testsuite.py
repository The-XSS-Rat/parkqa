"""Test cases written by the team, and how good they really are.

A test is judged on two things:

* **Is it right?** Its expected result is compared with the oracle (the real
  rules of this release). A wrong expectation is classified: STALE (it matches
  an older release), BLESSED_BUG (it matches what the buggy build does, so
  someone copied the system's output), or WRONG.
* **Does it matter?** Mutation testing: which planted bugs would make this
  test fail. And sensitivity: which rule values the test actually depends on.
  A test at age 12 with a child limit of 12 notices when the limit moves down;
  a test at age 13 notices when it moves up. Both are needed for a boundary.
"""
from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping

from .bugs import BUGS_BY_ID, applicable, candidates
from .park import FEATURES, INVALID, WEEKEND, evaluate, format_output, normalize_inputs, parse_expected
from .rules import REMOVE, Rules

THRESHOLD_SUFFIXES = (
    "free_under_age", "child_max_age", "senior_min_age", "group_min_size", "max_group_size",
    "twilight_from_hour", "open_hour", "last_entry_hour", "min_height_cm", "accompanied_min_cm",
    "max_wind_kmh", "full_hours", "partial_hours",
)


def is_threshold(key: str) -> bool:
    return key.rsplit(".", 1)[-1] in THRESHOLD_SUFFIXES


@dataclass
class TestCase:
    tid: str
    feature: str
    inputs: dict[str, Any]
    expected: int | str
    title: str = ""
    author: str = ""
    release_added: int = 0

    def to_line(self) -> str:
        args = " ".join(f"{k}={v}" for k, v in self.inputs.items())
        text = f"{self.feature} {args} => {format_output(self.feature, self.expected)}"
        return text + (f" | {self.title}" if self.title else "")


def parse_line(line: str, author: str = "", tid: str = "") -> TestCase:
    """Parse ``ticket age=12 day=SAT => 33.00 | oldest child on a weekend``."""
    body, _, title = line.partition("|")
    left, sep, expected = body.partition("=>")
    if not sep:
        raise ValueError("write the expected result after '=>', e.g. ticket age=12 => 30.00")
    parts = left.split()
    if not parts:
        raise ValueError("start with the feature: ticket, ride or refund")
    feature = parts[0].lower()
    raw: dict[str, str] = {}
    for part in parts[1:]:
        name, eq, value = part.partition("=")
        if not eq:
            raise ValueError(f"'{part}' should look like name=value")
        raw[name.strip().lower()] = value.strip()
    inputs = normalize_inputs(feature, raw)
    return TestCase(tid, feature, inputs, parse_expected(feature, expected.strip()), title.strip(), author)


def load_tests(path: str | Path, author: str = "") -> list[TestCase]:
    """Load tests from JSON: a list of ``{"line": ...}`` or ``{"feature", "inputs", "expected"}`` objects."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("the test file must contain a JSON list")
    tests = []
    for i, entry in enumerate(data, start=1):
        who = entry.get("author", author)
        if "line" in entry:
            test = parse_line(entry["line"], who)
        else:
            feature = str(entry["feature"]).lower()
            test = TestCase("", feature, normalize_inputs(feature, entry.get("inputs", {})),
                            parse_expected(feature, entry["expected"]), entry.get("title", ""), who)
        tests.append(test)
    return tests


TEMPLATE = [
    {"line": "ticket age=12 day=SAT => 33.00 | oldest child on a weekend", "author": "Quinn"},
    {"feature": "ride", "inputs": {"ride": "thunder_loop", "height_cm": 119}, "expected": "DENIED_HEIGHT",
     "title": "one centimetre too short", "author": "Ravi"},
    {"feature": "refund", "inputs": {"price_cents": 4500, "hours_before": 24}, "expected": "22.50",
     "title": "cancel exactly on the partial deadline", "author": "Lena"},
]


class Verdict(str, Enum):
    CORRECT = "CORRECT"
    STALE = "STALE"
    BLESSED_BUG = "BLESSED_BUG"
    WRONG = "WRONG"


VERDICT_HELP = {
    Verdict.CORRECT: "Expects what the rules of this release say.",
    Verdict.STALE: "Expects what an older release said. The rules moved and the test did not.",
    Verdict.BLESSED_BUG: "Expects exactly what the buggy build does. Someone copied the system's output into the test.",
    Verdict.WRONG: "Expects a result no version of the rules produces.",
}


@dataclass
class TestResult:
    test: TestCase
    oracle: int | str
    build: int | str | None
    verdict: Verdict
    stale_release: int | None = None
    kills: set[str] = field(default_factory=set)
    sensitivity: set[tuple[str, str]] = field(default_factory=set)

    @property
    def fails_on_build(self) -> bool:
        return self.build is not None and self.build != self.test.expected


def _relevant_keys(feature: str, rules: Rules, inputs: Mapping[str, Any]) -> list[str]:
    if feature == "ticket":
        return [k for k in rules if k.startswith(("ticket.", "park."))]
    if feature == "ride":
        return [k for k in rules if k.startswith(f"ride.{inputs['ride']}.")]
    return [k for k in rules if k.startswith("refund.")]


def _perturbations(rules: Rules, key: str) -> list[tuple[str, Rules]]:
    value = rules.get(key)
    if isinstance(value, bool):
        return [("flip", rules.with_changes({key: not value}))]
    if isinstance(value, int):
        return [("-", rules.with_changes({key: value - 1})), ("+", rules.with_changes({key: value + 1}))]
    return []


def judge(
    test: TestCase,
    release: int,
    rules: Rules,
    history: Mapping[int, Rules],
    build_bugs: frozenset[str] | None,
    mutants: Iterable[str],
) -> TestResult:
    oracle = evaluate(test.feature, rules, test.inputs)
    build = evaluate(test.feature, rules, test.inputs, build_bugs) if build_bugs is not None else None
    result = TestResult(test, oracle, build, Verdict.WRONG)
    if test.expected == oracle:
        result.verdict = Verdict.CORRECT
    else:
        for old in sorted((r for r in history if r < release), reverse=True):
            if evaluate(test.feature, history[old], test.inputs) == test.expected:
                result.verdict, result.stale_release = Verdict.STALE, old
                break
        else:
            if build is not None and build == test.expected:
                result.verdict = Verdict.BLESSED_BUG
    if result.verdict is Verdict.CORRECT:
        for bug_id in mutants:
            if BUGS_BY_ID[bug_id].feature == test.feature and \
                    evaluate(test.feature, rules, test.inputs, frozenset({bug_id})) != test.expected:
                result.kills.add(bug_id)
        for key in _relevant_keys(test.feature, rules, test.inputs):
            for direction, perturbed in _perturbations(rules, key):
                if evaluate(test.feature, perturbed, test.inputs) != oracle:
                    result.sensitivity.add((key, direction))
    return result


def conditions(feature: str, rules: Rules, inputs: Mapping[str, Any]) -> int:
    """How many business conditions interact in this test (for combination testing)."""
    if feature == "ticket":
        if evaluate(feature, rules, inputs) == INVALID:
            return 0
        twilight = rules["ticket.twilight_from_hour"]
        flags = [
            bool(rules["ticket.weekend_surcharge_pct"]) and inputs["day"] in WEEKEND,
            inputs["age"] >= rules["ticket.senior_min_age"],
            inputs["group_size"] >= rules["ticket.group_min_size"],
            twilight is not None and inputs["arrival_hour"] >= twilight,
        ]
        return sum(flags)
    if feature == "ride":
        return int(bool(inputs["with_adult"])) + int(inputs["wind_kmh"] > 0)
    return int(bool(inputs["weather_closure"])) + int(rules["refund.admin_fee_cents"] > 0)


@dataclass
class SuiteAnalysis:
    results: list[TestResult]
    verdicts: Counter
    mutants: list[str]
    changed_mutants: list[str]
    killed: set[str]
    score: float
    changed_score: float
    regression_score: float | None
    feature_score: dict[str, float]
    targets: dict[str, set[str]]
    coverage: dict[str, set[str]]
    untested_keys: list[str]
    one_sided_keys: list[str]
    duplicates: int
    negatives: int
    combinations: int
    authors: Counter
    untitled: int
    features_with_changes: set[str]
    features_tested: set[str]

    @property
    def bad_tests(self) -> int:
        return sum(n for v, n in self.verdicts.items() if v is not Verdict.CORRECT)


def _feature_of_key(key: str) -> str:
    head = key.split(".")[0]
    return {"park": "ticket"}.get(head, head)


def coverage_targets(rules: Rules, older: Rules | None, changed: set[str]) -> dict[str, set[str]]:
    targets: dict[str, set[str]] = {}
    for key in sorted(changed):
        if key not in rules:
            if older is not None and key in older and key.endswith(".min_height_cm"):
                targets[key] = {"removed"}
            continue
        value = rules[key]
        if isinstance(value, bool):
            targets[key] = {"flip"}
        elif isinstance(value, int):
            targets[key] = {"-", "+"} if is_threshold(key) else {"any"}
    return targets


def analyze(
    tests: list[TestCase],
    release: int,
    rules: Rules,
    history: Mapping[int, Rules],
    build_bugs: frozenset[str] | None = None,
) -> SuiteAnalysis:
    older = history.get(release - 1)
    changed = rules.changed_since(older)
    mutants = [b.id for b in applicable(release, rules)]
    changed_mutants = [b.id for b in candidates(release, rules, changed)]
    results = [judge(t, release, rules, history, build_bugs, mutants) for t in tests]
    correct = [r for r in results if r.verdict is Verdict.CORRECT]

    killed = set().union(*(r.kills for r in correct)) if correct else set()

    def score(ids: list[str]) -> float:
        return len(killed & set(ids)) / len(ids) if ids else 1.0

    regression = [m for m in mutants if m not in changed_mutants]
    feature_score = {
        f: score([m for m in mutants if BUGS_BY_ID[m].feature == f]) for f in FEATURES
    }

    targets = coverage_targets(rules, older, changed)
    coverage: dict[str, set[str]] = {k: set() for k in targets}
    for r in correct:
        for key, direction in r.sensitivity:
            if key in coverage:
                coverage[key].add(direction)
        if r.test.feature == "ride":
            removed_key = f"ride.{r.test.inputs['ride']}.min_height_cm"
            if targets.get(removed_key) == {"removed"}:
                coverage[removed_key].add("removed")

    untested, one_sided = [], []
    for key, need in targets.items():
        got = coverage[key]
        if not got:
            untested.append(key)
        elif need == {"-", "+"} and got & need != need:
            one_sided.append(key)

    signatures = Counter(
        (r.test.feature, r.oracle, frozenset(r.sensitivity)) for r in correct if r.oracle != INVALID
    )
    duplicates = sum(n - 1 for n in signatures.values() if n > 1)

    return SuiteAnalysis(
        results=results,
        verdicts=Counter(r.verdict for r in results),
        mutants=mutants,
        changed_mutants=changed_mutants,
        killed=killed,
        score=score(mutants),
        changed_score=score(changed_mutants),
        regression_score=score(regression) if release > 1 and regression else None,
        feature_score=feature_score,
        targets=targets,
        coverage=coverage,
        untested_keys=untested,
        one_sided_keys=one_sided,
        duplicates=duplicates,
        negatives=sum(1 for r in correct if r.oracle == INVALID),
        combinations=sum(1 for r in correct if r.test.feature == "ticket"
                         and conditions("ticket", rules, r.test.inputs) >= 2),
        authors=Counter(r.test.author or "(unknown)" for r in results),
        untitled=sum(1 for r in results if not r.test.title),
        features_with_changes={_feature_of_key(k) for k in targets},
        features_tested={r.test.feature for r in correct},
    )


__all__ = [
    "REMOVE", "TestCase", "TestResult", "Verdict", "SuiteAnalysis", "analyze", "judge",
    "parse_line", "load_tests", "TEMPLATE", "conditions", "is_threshold",
]
