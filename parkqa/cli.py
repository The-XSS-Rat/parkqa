"""Command line: play a season, watch a reference team, or print facilitator material."""
from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path
from typing import Callable, TextIO

from . import events as events_mod
from .agreements import AGREEMENTS
from .bots import PROFILES, play_season
from .engine import DIFFICULTIES, PRACTICES, Game, PhaseError, Sprint
from .mistakes import CATALOG
from .park import format_output, normalize_inputs
from .rules import RELEASES, release, rules_for
from .stakeholders import CONFIDENCE_TEXT, STAKEHOLDERS, Confidence
from .team import TRAIT_INFO, NoFocusLeft, load_team
from .report import season_report, sprint_report
from .testsuite import TEMPLATE, load_tests, parse_line

HELP = """\
Planning (talk before you build):
  spec                         read this release's spec (it is not always right)
  flag S3                      mark a statement as suspicious (free)
  clarify S3 Quinn             Quinn asks the PO about S3 (costs focus for both)
  checkin                      the Scrum Master asks everyone for doubts (1 SM focus)
  requests                     stakeholder requests;  accept R1-BANNER / decline R1-BANNER
  capacity                     developer focus versus the work you accepted
  events                       what is happening;  decide EVENT_ID choice
  practice review|unit_tests|pairing   costs every developer 1 focus, prevents bugs
  overtime Dmitri              +3 focus now, +15 fatigue later
  gaps                         untested changed rules (needs BOUNDARY_CHECKLIST)
Tests:
  test @Quinn ticket age=12 day=SAT => 33.00 | oldest child on a weekend
  load tests.json              add tests from a file
  tests                        list the suite;  retire T4
After the build:
  build                        developers build the release
  explore @Ravi ticket age=12  see what the build does (it may be wrong!)
  run                          run the suite and get the honest recommendation
  communicate SOLID|KNOWN_RISKS|SOFT_LAUNCH
  open                         open the park
  retro [AGREEMENT ...]        e.g. retro THREE_AMIGOS BOUNDARY_CHECKLIST;  retro skip
Any time: team, status, agreements, help, quit
"""


class Repl:
    def __init__(self, game: Game, out: TextIO = sys.stdout, report_dir: Path | None = None) -> None:
        self.game = game
        self.out = out
        self.report_dir = report_dir
        self.commands: dict[str, Callable[[list[str], str], None]] = {
            name[4:]: getattr(self, name) for name in dir(self) if name.startswith("cmd_")
        }

    @property
    def sprint(self) -> Sprint:
        if self.game.sprint is None:
            self.game.start_sprint()
            self._intro()
        assert self.game.sprint is not None
        return self.game.sprint

    def say(self, text: str = "") -> None:
        print(text, file=self.out)

    def _intro(self) -> None:
        s = self.game.sprint
        assert s is not None
        if s.release == 1:
            self.say("Welcome to Parkside Pleasures. You are the team behind the park's booking and ride systems.")
        self.say(f"\n=== Release {s.release}: {s.info.name} ===")
        self.say(s.info.story)
        for line in s.log:
            self.say(f"  * {line}")
        self.say("Type 'spec' to read the spec, 'help' for commands.")

    def handle(self, line: str) -> bool:
        """Run one command. Returns False when the player quits."""
        line = line.strip()
        if not line or line.startswith("#"):
            return True
        word, _, rest = line.partition(" ")
        word = word.lower()
        if word in ("quit", "exit"):
            return False
        cmd = self.commands.get(word)
        if cmd is None:
            self.say(f"Unknown command '{word}'. Type 'help'.")
            return True
        try:
            cmd(rest.split(), rest)
        except (ValueError, PhaseError, NoFocusLeft, KeyError) as exc:
            self.say(f"! {exc}")
        return True

    # ------------------------------------------------------------- general
    def cmd_help(self, args: list[str], raw: str) -> None:
        self.say(HELP)

    def cmd_status(self, args: list[str], raw: str) -> None:
        s = self.sprint
        self.say(f"Release {s.release} ({s.info.name}), phase {s.phase.value}. Reputation {self.game.reputation}.")
        self.say("Trust: " + ", ".join(f"{STAKEHOLDERS[k].name} {v}" for k, v in self.game.trust.items()))
        self.cmd_team([], "")

    def cmd_team(self, args: list[str], raw: str) -> None:
        for m in self.game.team:
            ot = " (overtime)" if m.overtime else ""
            self.say(f"  {m.name:8} {m.title:14} focus {m.focus_left:4.1f}  morale {m.morale:3}  "
                     f"fatigue {m.fatigue:3}  {m.trait.value}{ot}")

    def cmd_agreements(self, args: list[str], raw: str) -> None:
        for a in AGREEMENTS.values():
            active = "*" if a.id in self.game.agreements else " "
            self.say(f" {active} {a.id:20} {a.title}: {a.effect}")

    # ------------------------------------------------------------ planning
    def cmd_spec(self, args: list[str], raw: str) -> None:
        s = self.sprint
        for st in s.statements:
            marks = ("?" if st.sid in s.flagged else " ") + ("✓" if st.sid in s.clarified else " ")
            self.say(f" {marks} {st.sid:4} [{st.source}] {st.text}")

    def cmd_flag(self, args: list[str], raw: str) -> None:
        for sid in args:
            self.sprint.flag(sid)
            self.say(f"Flagged {sid}.")

    def cmd_clarify(self, args: list[str], raw: str) -> None:
        if len(args) != 2:
            raise ValueError("use: clarify S3 Quinn")
        self.say(self.sprint.clarify(args[0], args[1]))

    def cmd_checkin(self, args: list[str], raw: str) -> None:
        for line in self.sprint.check_in():
            self.say(line)

    def cmd_requests(self, args: list[str], raw: str) -> None:
        s = self.sprint
        for r in s.requests:
            state = "accepted" if r.id in s.accepted else "declined" if r.id in s.declined else "open"
            self.say(f"  {r.id:14} {r.points} pts  {STAKEHOLDERS[r.stakeholder].name:7} {state:9} {r.title}")

    def cmd_accept(self, args: list[str], raw: str) -> None:
        for rid in args:
            self.sprint.accept_request(rid)
        self.cmd_capacity([], "")

    def cmd_decline(self, args: list[str], raw: str) -> None:
        for rid in args:
            self.sprint.decline_request(rid)
        self.cmd_capacity([], "")

    def cmd_capacity(self, args: list[str], raw: str) -> None:
        c = self.sprint.capacity_preview()
        self.say(f"Developers have {c['developer_focus']:g} focus. The release needs {c['build_points']} "
                 f"+ {c['request_points']} for requests = {c['needed']}.")

    def cmd_events(self, args: list[str], raw: str) -> None:
        s = self.sprint
        if not s.events:
            self.say("A quiet sprint. Enjoy it.")
        for eid in s.events:
            text, choices = events_mod.describe(s, eid)
            done = s.event_choices.get(eid)
            self.say(f"[{eid}] {text}" + (f"  (decided: {done})" if done else ""))
            for c in choices:
                self.say(f"    decide {eid} {c.key:12} {c.label}")

    def cmd_decide(self, args: list[str], raw: str) -> None:
        if len(args) != 2:
            raise ValueError("use: decide EVENT_ID choice")
        self.say(self.sprint.decide(args[0].upper(), args[1]))

    def cmd_practice(self, args: list[str], raw: str) -> None:
        for p in args:
            self.sprint.use_practice(p)
            self.say(f"The developers commit to {p}.")
        if not args:
            self.say("Practices: " + ", ".join(PRACTICES))

    def cmd_overtime(self, args: list[str], raw: str) -> None:
        for name in args:
            self.sprint.set_overtime(name)
            self.say(f"{name} works overtime this sprint.")

    def cmd_gaps(self, args: list[str], raw: str) -> None:
        gaps = self.sprint.coverage_gaps()
        self.say("Untested changed rules: " + (", ".join(gaps["untested"]) or "none"))
        self.say("One-sided boundaries:   " + (", ".join(gaps["one_sided"]) or "none"))

    # --------------------------------------------------------------- tests
    @staticmethod
    def _author(args_raw: str) -> tuple[str | None, str]:
        text = args_raw.strip()
        if text.startswith("@"):
            who, _, rest = text.partition(" ")
            return who[1:], rest
        return None, text

    def cmd_test(self, args: list[str], raw: str) -> None:
        who, line = self._author(raw)
        t = self.sprint.add_test(parse_line(line), author=who)
        self.say(f"Added {t.tid} by {t.author}: {t.to_line()}")

    def cmd_load(self, args: list[str], raw: str) -> None:
        if not args:
            raise ValueError("use: load tests.json")
        for t in load_tests(args[0]):
            t = self.sprint.add_test(t, author=t.author or None)
            self.say(f"Added {t.tid} by {t.author}: {t.to_line()}")

    def cmd_tests(self, args: list[str], raw: str) -> None:
        if not self.game.suite:
            self.say("The suite is empty.")
        for t in self.game.suite:
            self.say(f"  {t.tid:5} R{t.release_added} {t.author:8} {t.to_line()}")

    def cmd_retire(self, args: list[str], raw: str) -> None:
        for tid in args:
            self.sprint.retire_test(tid)
            self.say(f"Retired {tid}.")

    # ---------------------------------------------------------- execution
    def cmd_build(self, args: list[str], raw: str) -> None:
        for line in self.sprint.build():
            self.say(line)

    def cmd_explore(self, args: list[str], raw: str) -> None:
        who, text = self._author(raw)
        parts = text.split()
        if not parts:
            raise ValueError("use: explore @Ravi ticket age=12 day=SAT")
        feature = parts[0].lower()
        inputs = dict(p.split("=", 1) for p in parts[1:])
        value = self.sprint.explore(feature, normalize_inputs(feature, inputs), who)
        self.say(f"The build says: {format_output(feature, value)}  (that is what it does, not what it should do)")

    def cmd_run(self, args: list[str], raw: str) -> None:
        s = self.sprint
        a = s.run_tests()
        self.say(f"Suite: {len(a.results)} tests. It would catch {round(100 * a.score)}% of known bug patterns "
                 f"({round(100 * a.changed_score)}% for this release's changes).")
        self.say(f"Bugs caught and fixed before opening: {len(s.caught)}.")
        failing = [r for r in a.results if r.fails_on_build]
        for r in failing:
            self.say(f"  FAIL {r.test.tid} {r.test.to_line()}  (build gives {format_output(r.test.feature, r.build)})")
        rec = s.recommendation
        assert rec is not None
        self.say(f"Honest recommendation: {rec.confidence.value} - {CONFIDENCE_TEXT[rec.confidence]}")
        for reason in rec.reasons:
            self.say(f"  - {reason}")

    def cmd_communicate(self, args: list[str], raw: str) -> None:
        if len(args) != 1:
            raise ValueError("use: communicate SOLID|KNOWN_RISKS|SOFT_LAUNCH")
        msgs = self.sprint.communicate(Confidence(args[0].upper()))
        for sid, lines in msgs.items():
            self.say(f"To {STAKEHOLDERS[sid].name}: " + " ".join(lines))

    def cmd_open(self, args: list[str], raw: str) -> None:
        incidents = self.sprint.open_park()
        if not incidents:
            self.say("The park opens and nothing goes wrong that anyone notices.")
        for i in incidents:
            self.say(f"  {'SAFETY ' if i.safety else ''}{i.story} ({STAKEHOLDERS[i.stakeholder].name})")

    def cmd_retro(self, args: list[str], raw: str) -> None:
        skip = bool(args) and args[0].lower() == "skip"
        report = self.sprint.retro([] if skip else [a.upper() for a in args], skip=skip)
        text = sprint_report(report)
        self.say(text)
        if self.report_dir:
            self.report_dir.mkdir(parents=True, exist_ok=True)
            (self.report_dir / f"release-{report.release}.md").write_text(text, encoding="utf-8")
        if self.game.finished:
            self.say(season_report(self.game))
        else:
            self.sprint  # start the next sprint and print its intro

    def run(self, inp: TextIO = sys.stdin) -> None:
        _ = self.sprint
        while not self.game.finished:
            self.out.write("parkqa> ")
            self.out.flush()
            line = inp.readline()
            if not line or not self.handle(line):
                break


# ---------------------------------------------------------------- commands
def _play(args: argparse.Namespace) -> int:
    team = load_team(args.team) if args.team else None
    game = Game(team=team, seed=args.seed, difficulty=args.difficulty, last_release=args.releases)
    repl = Repl(game, report_dir=Path(args.reports) if args.reports else None)
    _ = repl.sprint  # start release 1 and show its introduction
    if args.script:
        with open(args.script, encoding="utf-8") as fh:
            for line in fh:
                print(f"parkqa> {line.rstrip()}")
                if not repl.handle(line):
                    break
        return 0
    repl.run()
    return 0


def _demo(args: argparse.Namespace) -> int:
    game = play_season(args.profile, seed=args.seed, difficulty=args.difficulty)
    if args.full:
        for r in game.reports:
            print(sprint_report(r))
    print(season_report(game))
    return 0


def _rulebook(args: argparse.Namespace) -> int:
    rel = release(args.release)
    rules = rules_for(args.release)
    print(f"# Release {rel.number}: {rel.name}\n\n{rel.story}\n")
    if rel.notes:
        print(f"Facilitator notes: {rel.notes}\n")
    older = rules_for(args.release - 1) if args.release > 1 else None
    changed = rules.changed_since(older)
    for key in sorted(set(rules) | changed):
        mark = "*" if key in changed else " "
        print(f" {mark} {key:42} {rules.get(key, '(removed)')}")
    return 0


def _mistakes(args: argparse.Namespace) -> int:
    for m in CATALOG.values():
        auto = "" if m.detected else " (facilitator observes)"
        print(f"[{m.role}] {m.id}: {m.title}{auto}\n    {m.why}\n    Human side: {m.human}\n    Try: {m.improvement}\n")
    return 0


def _template(args: argparse.Namespace) -> int:
    print(json.dumps(TEMPLATE, indent=2))
    return 0


def _traits(args: argparse.Namespace) -> int:
    for trait, text in TRAIT_INFO.items():
        print(f"{trait.value:14} {text}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="parkqa", description="A test-design trainer for Scrum teams running a theme park.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("play", help="play a season interactively")
    p.add_argument("--seed", default="1")
    p.add_argument("--difficulty", choices=DIFFICULTIES, default="normal")
    p.add_argument("--releases", type=int, default=len(RELEASES))
    p.add_argument("--team", help="JSON file describing your team")
    p.add_argument("--reports", help="folder to write a Markdown report per release")
    p.add_argument("--script", help="run commands from a file instead of the keyboard")
    p.set_defaults(func=_play)

    p = sub.add_parser("demo", help="watch a reference team play a season")
    p.add_argument("--profile", choices=sorted(PROFILES), default="messy")
    p.add_argument("--seed", default="1")
    p.add_argument("--difficulty", choices=DIFFICULTIES, default="normal")
    p.add_argument("--full", action="store_true", help="print every sprint report")
    p.set_defaults(func=_demo)

    p = sub.add_parser("rulebook", help="facilitator: the true rules of a release")
    p.add_argument("--release", type=int, default=1, choices=range(1, len(RELEASES) + 1))
    p.set_defaults(func=_rulebook)

    sub.add_parser("mistakes", help="the catalogue of mistakes the game looks for").set_defaults(func=_mistakes)
    sub.add_parser("tests-template", help="an example tests.json").set_defaults(func=_template)
    sub.add_parser("traits", help="the personality traits team members can have").set_defaults(func=_traits)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
