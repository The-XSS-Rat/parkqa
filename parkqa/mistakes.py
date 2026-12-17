"""The catalogue of mistakes, and the detectors that find them after a sprint.

Every mistake belongs to a role (or to the team as a whole) and carries three
explanations: why it hurts, the human reason people make it (nobody is lazy;
there is always a pressure behind it), and an improvement the team can adopt.

Detectors read a finished :class:`~parkqa.engine.Sprint` and return findings.
Catalogue entries without a detector are on the roadmap.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from .spec import DefectType
from .stakeholders import CONFIDENCE_RANK, Confidence
from .team import Role, Trait
from .testsuite import Verdict

if TYPE_CHECKING:  # pragma: no cover
    from .engine import Sprint


@dataclass(frozen=True)
class Mistake:
    id: str
    role: str  # PO, SM, DEV, QA or TEAM
    title: str
    why: str
    human: str
    improvement: str
    agreement: str | None = None
    detected: bool = True


@dataclass(frozen=True)
class Finding:
    mistake: str
    who: str
    detail: str


M = Mistake
CATALOG: dict[str, Mistake] = {
    m.id: m
    for m in (
        # ------------------------------------------------------------------ QA
        M("QA-HAPPY-PATH", "QA", "Only happy-path tests",
          "Bugs live at the edges. Tests in the middle of a range cannot see a moved limit.",
          "Happy paths are quick to write and always pass, which feels like progress.",
          "For every changed limit, test the value on the limit and the first value past it.",
          "BOUNDARY_CHECKLIST"),
        M("QA-ONE-SIDED-BOUNDARY", "QA", "Boundaries tested from one side only",
          "A limit can be off by one in two directions. One test only catches one of them.",
          "One test per rule feels complete; the second one looks redundant.",
          "Pair every boundary test: the last value inside and the first value outside.",
          "BOUNDARY_CHECKLIST"),
        M("QA-STALE-RULES", "QA", "Tests still assert last release's rules",
          "A stale test fails on a correct build (false alarm) or blesses old behaviour.",
          "Nobody owns the regression suite, and release notes are not read line by line.",
          "Review the rule diff of every release against the existing tests before writing new ones."),
        M("QA-WRONG-ORACLE", "QA", "Expected results that no rule produces",
          "A wrong expectation wastes developer time and hides real bugs.",
          "Calculating discounts in your head under time pressure goes wrong.",
          "Write the calculation in the test title, and let a second person check the expected value."),
        M("QA-BLESSED-BUG", "QA", "Copied the system's output into the test",
          "The test now protects the bug. It will fail the day someone fixes it.",
          "When the spec is unclear, the running system feels like the most reliable source of truth.",
          "Expected results come from the clarified spec, never from the system under test.",
          "THREE_AMIGOS"),
        M("QA-DUPLICATES", "QA", "Many tests that check the same thing",
          "Duplicates cost focus and give a false feeling of coverage.",
          "Test counts are visible to managers; test value is not.",
          "Before adding a test, name the rule or limit it protects that no other test protects."),
        M("QA-NO-NEGATIVE", "QA", "No tests for requests the park must refuse",
          "Invalid input (negative ages, arrivals after last entry) is where real systems break.",
          "Specs rarely mention what must not happen, so nobody tests it.",
          "Add at least one 'must be refused' test per feature."),
        M("QA-NO-COMBINATIONS", "QA", "Discounts are never tested together",
          "Rules that interact (senior + group + twilight + weekend) are where specs contradict themselves.",
          "Each rule is tested alone because each story described it alone.",
          "Add combination tests for every pair of rules that can apply to the same ticket."),
        M("QA-FEATURE-BLINDSPOT", "QA", "A changed feature has no correct tests at all",
          "Whatever was changed there ships untested.",
          "Attention follows the loudest story, not the riskiest change.",
          "Map every changed rule to at least one test before the build.", "BOUNDARY_CHECKLIST"),
        M("QA-NO-TITLE", "QA", "Tests without a purpose",
          "A test nobody understands is deleted or ignored the first time it fails.",
          "Titles feel like paperwork.", "Give every test a title that says which rule it protects."),
        M("QA-REGRESSION-GAP", "QA", "Old behaviour is not protected",
          "Changes in one place break rules that did not change.",
          "The new release gets all the attention.",
          "Keep a regression suite that still covers every rule that did not change."),
        M("QA-EXPLORE-AS-ORACLE", "QA", "Lots of poking at the build, few tests from the spec",
          "Exploring is great for finding questions, not for deciding answers.",
          "Clicking around feels productive and needs no spec.",
          "Turn every question exploration raises into a clarification for the PO.", detected=False),
        # ----------------------------------------------------------------- DEV
        M("DEV-GUESSED-SPEC", "DEV", "Built from a defective statement without asking",
          "A guess turns into a bug that looks like a feature.",
          "Asking feels slow; guessing feels like ownership.",
          "Any statement with 'under', 'over', 'between' or no unit gets a question before code.",
          "THREE_AMIGOS"),
        M("DEV-NO-REVIEW", "DEV", "No code review",
          "Off-by-one comparisons are the classic bug a second pair of eyes catches.",
          "Review is the first thing cut when the sprint is full.",
          "Keep review in the plan as real work, not as something done if time is left."),
        M("DEV-NO-UNIT-TESTS", "DEV", "No developer tests",
          "Testers then find bugs late, when they are expensive.",
          "'QA will test it' is a comfortable belief.", "Developers test their own changes first.",
          "WHOLE_TEAM_TESTING"),
        M("DEV-HERO-CRUNCH", "DEV", "One hero absorbed the crunch",
          "The plan looked fine because one person silently paid for it. That person burns out.",
          "Heroes are praised; their exhaustion is invisible until it is not.",
          "Make the deficit visible and cut scope instead of letting one person save the sprint.",
          "SUSTAINABLE_PACE"),
        M("DEV-NEWCOMER-ALONE", "DEV", "The newcomer worked alone",
          "New people do not know the park's history, so stale values slip in.",
          "Newcomers do not want to look slow, and seniors are busy.",
          "Pair the newcomer with someone who knows the domain."),
        M("DEV-BUILT-PHANTOM", "DEV", "Phantom features were not challenged",
          "Time goes into systems that do not exist (FastLane, loyalty APIs, VIP policies).",
          "If it is written down, it feels approved.", "Ask who requested it and why before building it."),
        # ------------------------------------------------------------------ PO
        M("PO-ACCEPTED-DEFECTIVE-SPEC", "PO", "Defective spec statements went unchallenged",
          "Every defect left in the spec is a coin flip between a bug and a wasted test.",
          "The spec came from 'upstream'; questioning it feels like questioning the boss.",
          "Hold a refinement where every statement is read aloud and challenged.", "THREE_AMIGOS"),
        M("PO-SAID-YES-TO-ALL", "PO", "Said yes to every stakeholder request",
          "The team cannot deliver it all, so someone will be disappointed later and harder.",
          "Saying no to a person in the room is harder than disappointing them next month.",
          "Accept requests against measured capacity, and say no early with a forecast."),
        M("PO-OVERPROMISE", "PO", "Promised more confidence than the evidence supports",
          "When bugs escape, trust drops twice as hard as when risks were named.",
          "Stakeholders want certainty, and giving it feels kind.",
          "Use the recommendation, and list known risks in plain language.", "RISK_RADAR"),
        M("PO-SANDBAGGING", "PO", "Promised much less than the evidence supports",
          "Constant hedging teaches stakeholders to ignore the team's warnings.",
          "After being burned once, it feels safer to promise nothing.",
          "Report what the evidence says, no more and no less."),
        M("PO-NO-CLARIFY", "PO", "No questions were asked about a defective spec",
          "Nobody learned what the business really meant.",
          "Clarifying needs the PO's time, and the PO's calendar is full of stakeholders.",
          "Reserve PO time for the team every sprint.", "THREE_AMIGOS"),
        M("PO-NO-TRADEOFF", "PO", "Accepted a new deadline without a trade-off",
          "Time, scope and quality: if two are fixed, the third gives way silently.",
          "Pushing back on the director feels career-limiting.",
          "Answer every deadline change with a scope option."),
        M("PO-SILENT-RULE-CHANGE", "PO", "Changed a rule mid-sprint without telling testers",
          "Tests written that morning are now stale.", "It was 'just a number'.",
          "Announce every rule change to the whole team and update the spec.", detected=False),
        # ------------------------------------------------------------------ SM
        M("SM-OVERCOMMIT", "SM", "The sprint plan needs more than the team has",
          "Overcommitment turns into crunch, slipped promises and bugs.",
          "Nobody wants to be the one who says the plan is unrealistic.",
          "Plan against measured focus, and keep a buffer."),
        M("SM-OVERTIME-CULTURE", "SM", "Overtime became the plan",
          "Overtime borrows focus from the next sprint with interest.",
          "Overtime is the easiest lever to pull in a crisis.", "Treat overtime as an incident, not a tool.",
          "SUSTAINABLE_PACE"),
        M("SM-IGNORED-CONFLICT", "SM", "A conflict was left to fester",
          "Unresolved conflict leaks into hand-overs, reviews and test results.",
          "Conflict is uncomfortable; waiting feels neutral.",
          "Address conflict within a day, privately first.", "BLAMELESS"),
        M("SM-BURNOUT-IGNORED", "SM", "An exhausted person kept working at full load",
          "Tired people make mistakes and eventually leave.",
          "Everyone is tired; it feels unfair to single someone out.",
          "Watch fatigue, and take load off people above the red line.", "SUSTAINABLE_PACE"),
        M("SM-NO-ACTIONS", "SM", "The retro produced no agreement",
          "Without a concrete change, the same mistakes come back next sprint.",
          "A retro without actions feels like a calm, successful retro.",
          "Leave every retro with at least one agreement the team will try."),
        # ---------------------------------------------------------------- TEAM
        M("TEAM-QA-ONLY-TESTING", "TEAM", "Only testers wrote tests",
          "Quality is outsourced to two people, who become the bottleneck.",
          "Roles feel like walls: 'testing is QA's job'.",
          "Developers and the PO write acceptance tests too.", "WHOLE_TEAM_TESTING"),
        M("TEAM-BUS-FACTOR", "TEAM", "One person wrote nearly all tests",
          "When that person is ill, nobody knows what is covered.",
          "The most diligent person quietly takes over.", "Spread test writing over the team.",
          "WHOLE_TEAM_TESTING"),
        M("TEAM-CONFLICTING-EXPECTATIONS", "TEAM", "Contradicting statements were never resolved",
          "Half the team builds one version, the other half tests the other.",
          "Everyone assumed someone else had asked.",
          "Treat every contradiction as a blocker until the PO decides.", "THREE_AMIGOS"),
        M("TEAM-BLAME", "TEAM", "Blame instead of learning",
          "People hide mistakes when mistakes are punished.",
          "After a bad release everybody wants someone to be responsible.",
          "Run incident reviews about systems, not people.", "BLAMELESS"),
        M("TEAM-SKIP-RETRO", "TEAM", "Skipped the retrospective",
          "Without reflection the team repeats its mistakes.",
          "The retro is the easiest meeting to cancel.", "Keep the retro, even short."),
        M("TEAM-IGNORED-STAKEHOLDER-MISALIGNMENT", "TEAM", "A public promise contradicts the spec, and nobody acted",
          "Guests believe the newspaper, not the spec.",
          "'That's Marketing's problem.'", "Align with the stakeholder the same day."),
        M("TEAM-ESCAPED-SAFETY", "TEAM", "A ride-safety bug reached guests",
          "Some bugs cost money. These can hurt children.",
          "Ride rules feel simple, so they get fewer tests than pricing.",
          "Treat safety rules as top risk: boundary tests on every height and wind limit.",
          "BOUNDARY_CHECKLIST"),
        M("TEAM-VELOCITY-OVER-QUALITY", "TEAM", "Full scope, weak tests",
          "Shipping everything with weak evidence moves the work to Guest Services.",
          "Delivered stories are counted; escaped bugs are someone else's metric.",
          "Trade scope for evidence when the sprint is full."),
        M("TEAM-QUIET-VOICE-LOST", "TEAM", "A quiet team member's doubts were never heard",
          "They had spotted spec problems that later turned into bugs or wasted tests.",
          "Meetings reward the loudest voice.", "Ask everyone for their doubts, by name.", "ROUND_ROBIN"),
        M("TEAM-CLAIMED-WITHOUT-EVIDENCE", "TEAM", "Released changes with no tests at all",
          "Every changed rule without a test is a promise made blind.",
          "'It's a small change.'", "No changed rule ships without at least one test."),
    )
}


# ---------------------------------------------------------------------------
# Detectors
# ---------------------------------------------------------------------------
Detector = Callable[["Sprint"], list[Finding]]
DETECTORS: list[Detector] = []


def detector(fn: Detector) -> Detector:
    DETECTORS.append(fn)
    return fn


def _qa_names(s: "Sprint") -> str:
    names = [m.name for m in s.game.team if m.role is Role.QA]
    return ", ".join(names) or "Team"


def _authors_of(s: "Sprint", verdict: Verdict) -> str:
    names = sorted({r.test.author or "(unknown)" for r in s.analysis.results if r.verdict is verdict})
    return ", ".join(names)


@detector
def _boundaries(s: "Sprint") -> list[Finding]:
    a = s.analysis
    out = []
    thresholds = [k for k, need in a.targets.items() if need == {"-", "+"}]
    covered = [k for k in thresholds if a.coverage[k]]
    if thresholds and not covered and a.results:
        out.append(Finding("QA-HAPPY-PATH", _qa_names(s),
                           f"None of the {len(thresholds)} changed limits is touched by any correct test."))
    if a.one_sided_keys:
        out.append(Finding("QA-ONE-SIDED-BOUNDARY", _qa_names(s), "One-sided: " + ", ".join(a.one_sided_keys)))
    return out


@detector
def _verdicts(s: "Sprint") -> list[Finding]:
    a, out = s.analysis, []
    if a.verdicts[Verdict.STALE]:
        out.append(Finding("QA-STALE-RULES", _authors_of(s, Verdict.STALE),
                           f"{a.verdicts[Verdict.STALE]} test(s) assert an older release."))
    if a.verdicts[Verdict.WRONG]:
        out.append(Finding("QA-WRONG-ORACLE", _authors_of(s, Verdict.WRONG),
                           f"{a.verdicts[Verdict.WRONG]} test(s) expect a result no rule produces."))
    if a.verdicts[Verdict.BLESSED_BUG]:
        out.append(Finding("QA-BLESSED-BUG", _authors_of(s, Verdict.BLESSED_BUG),
                           f"{a.verdicts[Verdict.BLESSED_BUG]} test(s) expect exactly what the buggy build does."))
    return out


@detector
def _suite_shape(s: "Sprint") -> list[Finding]:
    a, out = s.analysis, []
    total = len(a.results)
    if a.duplicates >= 3 or (total >= 6 and a.duplicates / total > 0.3):
        out.append(Finding("QA-DUPLICATES", _qa_names(s), f"{a.duplicates} test(s) add nothing another test does not."))
    if total >= 5 and a.negatives == 0:
        out.append(Finding("QA-NO-NEGATIVE", _qa_names(s), "No test checks that the park refuses an invalid request."))
    if total >= 5 and "ticket" in a.features_tested and a.combinations == 0:
        out.append(Finding("QA-NO-COMBINATIONS", _qa_names(s), "No ticket test combines two discounts or surcharges."))
    for feature in sorted(a.features_with_changes - a.features_tested):
        out.append(Finding("QA-FEATURE-BLINDSPOT", _qa_names(s), f"'{feature}' changed and has no correct test."))
    if total >= 4 and a.untitled / total > 0.5:
        out.append(Finding("QA-NO-TITLE", _qa_names(s), f"{a.untitled} of {total} tests have no title."))
    if a.regression_score is not None and a.regression_score < 0.5:
        out.append(Finding("QA-REGRESSION-GAP", _qa_names(s),
                           f"Only {a.regression_score:.0%} of bug patterns in unchanged rules would be caught."))
    if a.targets and not any(a.coverage.values()):
        out.append(Finding("TEAM-CLAIMED-WITHOUT-EVIDENCE", "Team",
                           f"{len(a.targets)} changed rules, not one of them tested."))
    return out


def _unresolved(s: "Sprint") -> list:
    return [st for st in s.statements if st.is_defective and st.sid not in s.clarified]


@detector
def _spec(s: "Sprint") -> list[Finding]:
    out = []
    po = s.member_of(Role.PO).name
    unresolved = _unresolved(s)
    unnoticed = [st for st in unresolved if st.sid not in s.flagged]
    if unnoticed:
        out.append(Finding("PO-ACCEPTED-DEFECTIVE-SPEC", po,
                           "Unchallenged: " + ", ".join(f"{st.sid} ({st.defect.value.lower()})" for st in unnoticed)))
    if not s.clarified and any(st.is_defective for st in s.statements):
        out.append(Finding("PO-NO-CLARIFY", po, "The spec had defects and nobody asked a single question."))
    guessed = sorted({st.topic for st in unresolved if st.topic} & s.bug_topics)
    if guessed:
        devs = ", ".join(m.name for m in s.game.team if m.role is Role.DEV)
        out.append(Finding("DEV-GUESSED-SPEC", devs, "Bugs came out of unclarified topics: " + ", ".join(guessed)))
    phantoms = [st for st in unresolved if st.defect is DefectType.PHANTOM_FEATURE and st.sid not in s.flagged]
    if phantoms:
        devs = ", ".join(m.name for m in s.game.team if m.role is Role.DEV)
        out.append(Finding("DEV-BUILT-PHANTOM", devs,
                           f"{len(phantoms)} phantom feature(s) cost {2 * len(phantoms)} focus of wasted work."))
    contradictions = [st for st in unresolved if st.defect is DefectType.CONTRADICTION]
    if contradictions:
        out.append(Finding("TEAM-CONFLICTING-EXPECTATIONS", "Team",
                           "Unresolved: " + ", ".join(f"{st.sid} vs {st.related_sid}" for st in contradictions)))
    quiet_hidden = [sid for sids in s.quiet_insights.values() for sid in sids
                    if sid not in s.flagged and sid not in s.clarified]
    if quiet_hidden and not s.insights_revealed:
        names = ", ".join(s.quiet_insights)
        out.append(Finding("TEAM-QUIET-VOICE-LOST", "Team",
                           f"{names} had doubts about {', '.join(quiet_hidden)} and nobody asked."))
    return out


@detector
def _dev_practice(s: "Sprint") -> list[Finding]:
    out = []
    devs = [m for m in s.game.team if m.role is Role.DEV]
    names = ", ".join(m.name for m in devs)
    if not s.practices["review"]:
        out.append(Finding("DEV-NO-REVIEW", names, "The build went out without review."))
    if not s.practices["unit_tests"]:
        out.append(Finding("DEV-NO-UNIT-TESTS", names, "Developers did not test their own changes."))
    if s.crunch_by and any(s.member(n).trait is Trait.HERO for n in s.crunch_by) and len(s.crunch_by) == 1:
        out.append(Finding("DEV-HERO-CRUNCH", s.crunch_by[0],
                           f"{s.crunch_by[0]} absorbed a deficit of {s.crunch_deficit:g} focus alone."))
    newcomers = [m.name for m in devs if m.trait is Trait.NEWCOMER]
    if newcomers and not s.practices["pairing"]:
        out.append(Finding("DEV-NEWCOMER-ALONE", ", ".join(newcomers), "No pairing this sprint."))
    return out


@detector
def _planning(s: "Sprint") -> list[Finding]:
    out = []
    po = s.member_of(Role.PO).name
    sm = s.member_of(Role.SM).name
    if s.requests and len(s.accepted_at_build) == len(s.requests) and s.committed > s.capacity:
        out.append(Finding("PO-SAID-YES-TO-ALL", po,
                           f"All {len(s.requests)} requests accepted with {s.committed:g} work against {s.capacity:g} capacity."))
    if s.committed > s.capacity:
        out.append(Finding("SM-OVERCOMMIT", sm, f"Planned {s.committed:g} focus of build work with {s.capacity:g} available."))
    if s.event_choices.get("CEO_DEADLINE") == "crunch":
        out.append(Finding("PO-NO-TRADEOFF", po, "The earlier date was met with overtime instead of less scope."))
    if len(s.overtime) >= 2 or (s.overtime & s.game.overtime_last_sprint):
        out.append(Finding("SM-OVERTIME-CULTURE", sm, "Overtime: " + ", ".join(sorted(s.overtime))))
    exhausted = [n for n in s.start_fatigue if s.start_fatigue[n] >= 70 and (n in s.overtime or n in s.crunch_by)]
    if s.event_choices.get("SICK_DAY") == "push_through":
        exhausted.append(s.event_people["SICK_DAY"]["victim"])
    if exhausted:
        out.append(Finding("SM-BURNOUT-IGNORED", sm, "Worked through exhaustion or illness: " + ", ".join(sorted(set(exhausted)))))
    if s.event_choices.get("TEAM_CONFLICT") == "ignore":
        out.append(Finding("SM-IGNORED-CONFLICT", sm, "The conflict was left alone."))
    if s.event_choices.get("TEAM_CONFLICT") == "escalate":
        out.append(Finding("TEAM-BLAME", "Team", "The conflict was escalated for a verdict instead of talked through."))
    if s.event_choices.get("MARKETING_PROMISE") == "ignore":
        out.append(Finding("TEAM-IGNORED-STAKEHOLDER-MISALIGNMENT", "Team", "The newspaper promise was left uncorrected."))
    return out


@detector
def _release(s: "Sprint") -> list[Finding]:
    out = []
    po = s.member_of(Role.PO).name
    if s.recommendation and s.communicated:
        gap = CONFIDENCE_RANK[s.communicated] - CONFIDENCE_RANK[s.recommendation.confidence]
        if gap > 0:
            out.append(Finding("PO-OVERPROMISE", po,
                               f"Told stakeholders {s.communicated.value}; the evidence said {s.recommendation.confidence.value}."))
        if gap <= -2:
            out.append(Finding("PO-SANDBAGGING", po,
                               f"Told stakeholders {s.communicated.value}; the evidence said {s.recommendation.confidence.value}."))
    if any(s.bug(b).impact.safety for b in s.escaped):
        out.append(Finding("TEAM-ESCAPED-SAFETY", "Team",
                           "Escaped: " + ", ".join(b for b in sorted(s.escaped) if s.bug(b).impact.safety)))
    if s.requests and not s.slipped and s.accepted_at_build and s.analysis.changed_score < 0.5:
        out.append(Finding("TEAM-VELOCITY-OVER-QUALITY", "Team",
                           f"Every accepted request shipped; tests catch only {s.analysis.changed_score:.0%} of likely bugs."))
    authors = s.analysis.authors
    total = sum(authors.values())
    roles = {s.member(n).role for n in authors if s.has_member(n)}
    if total >= 5 and roles <= {Role.QA}:
        out.append(Finding("TEAM-QA-ONLY-TESTING", "Team", f"All {total} tests were written by testers."))
    if total >= 6:
        name, count = authors.most_common(1)[0]
        if count / total > 0.8:
            out.append(Finding("TEAM-BUS-FACTOR", name, f"{name} wrote {count} of {total} tests."))
    return out


@detector
def _retro(s: "Sprint") -> list[Finding]:
    out = []
    sm = s.member_of(Role.SM).name
    if s.retro_skipped:
        out.append(Finding("TEAM-SKIP-RETRO", "Team", "No retrospective this sprint."))
    elif not [a for a in s.retro_added if not a.startswith("TRAP_")]:
        out.append(Finding("SM-NO-ACTIONS", sm, "The retro adopted no helpful agreement."))
    if "TRAP_BLAME" in s.retro_added:
        out.append(Finding("TEAM-BLAME", "Team", "The retro looked for someone to blame."))
    if "TRAP_OVERTIME" in s.retro_added:
        out.append(Finding("SM-OVERTIME-CULTURE", sm, "The retro decided to 'just work harder'."))
    return out


def detect(sprint: "Sprint") -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, str]] = set()
    for fn in DETECTORS:
        for f in fn(sprint):
            if (f.mistake, f.detail) not in seen:
                seen.add((f.mistake, f.detail))
                findings.append(f)
    return findings


def improvements(findings: list[Finding]) -> list[str]:
    """Ranked, de-duplicated suggestions for the team, with the agreement that helps."""
    counts: dict[str, int] = {}
    for f in findings:
        agreement = CATALOG[f.mistake].agreement
        if agreement:
            counts[agreement] = counts.get(agreement, 0) + 1
    lines = []
    for f in findings:
        m = CATALOG[f.mistake]
        line = f"{m.improvement}"
        if line not in lines:
            lines.append(line)
    from .agreements import AGREEMENTS

    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    agreement_lines = [f"Try the agreement '{AGREEMENTS[a].title}' ({a}): it addresses {n} finding(s)." for a, n in ranked]
    return agreement_lines + lines


__all__ = ["CATALOG", "DETECTORS", "Finding", "Mistake", "detect", "improvements", "Confidence"]
