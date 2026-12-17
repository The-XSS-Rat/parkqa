"""Plain-text / Markdown reports for sprints and seasons."""
from __future__ import annotations

from collections import defaultdict

from .engine import Game, SprintReport
from .mistakes import CATALOG
from .park import format_output
from .stakeholders import CONFIDENCE_TEXT, STAKEHOLDERS, short_list
from .testsuite import VERDICT_HELP, Verdict


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{round(100 * x)}%"


def sprint_report(r: SprintReport) -> str:
    a = r.analysis
    out: list[str] = [f"# Release {r.release}: {r.name}", ""]

    out += ["## Outcome", ""]
    out.append(f"- Recommended confidence: **{r.recommendation.confidence.value}**, "
               f"communicated: **{r.communicated.value}**")
    out.append(f"- Bugs in the build: {len(r.build_bugs)}, caught by tests: {len(r.caught)}, "
               f"escaped to guests: {len(r.escaped)}")
    out.append(f"- Planned work: {r.committed:g} focus, developer capacity: {r.capacity:g}")
    if r.delivered:
        out.append(f"- Delivered requests: {', '.join(r.delivered)}")
    if r.slipped:
        out.append(f"- Slipped requests: {', '.join(r.slipped)}")
    if r.declined:
        out.append(f"- Declined or deferred: {', '.join(r.declined)}")
    out.append(f"- Spec problems found: {_pct(r.spec_recall)} of {r.spec_defective} "
               f"(the spec had {r.spec_total} statements)")
    out.append(f"- Park reputation: {r.reputation}")
    out.append("")

    out += ["## Test suite", ""]
    out.append(f"- Bug-pattern detection (all): {_pct(a.score)}, for this release's changes: "
               f"{_pct(a.changed_score)}, regression: {_pct(a.regression_score)}")
    out.append("- By feature: " + ", ".join(f"{f} {_pct(s)}" for f, s in a.feature_score.items()))
    out.append(f"- Tests: {len(a.results)} ({', '.join(f'{n} {v.value}' for v, n in a.verdicts.items())})")
    out.append(f"- Negative tests: {a.negatives}, combined-condition tests: {a.combinations}, "
               f"duplicates: {a.duplicates}, untitled: {a.untitled}")
    if a.untested_keys:
        out.append(f"- Changed rules nobody tested: {short_list(a.untested_keys, 12)}")
    if a.one_sided_keys:
        out.append(f"- Boundaries tested from one side only: {', '.join(a.one_sided_keys)}")
    if r.false_alarms:
        out.append(f"- False alarms developers chased: {r.false_alarms}")
    bad = [res for res in a.results if res.verdict is not Verdict.CORRECT]
    if bad:
        out += ["", "Tests that expect the wrong thing:", ""]
        for res in bad:
            note = VERDICT_HELP[res.verdict]
            if res.stale_release:
                note += f" (matches release {res.stale_release})"
            out.append(f"- `{res.test.tid}` {res.test.to_line()} → should be `{format_output(res.test.feature, res.oracle)}`. "
                       f"**{res.verdict.value}**: {note}")
    out.append("")

    if r.incidents:
        out += ["## What happened in the park", ""]
        for i in r.incidents:
            who = STAKEHOLDERS[i.stakeholder]
            cost = []
            if i.complaints:
                cost.append(f"{i.complaints} complaints")
            if i.revenue_lost_eur:
                cost.append(f"EUR {i.revenue_lost_eur} lost")
            tag = " **SAFETY**" if i.safety else ""
            out.append(f"- {i.story}{tag} ({who.name}, {who.role}; {', '.join(cost) or 'reputation'}; "
                       f"trust -{i.trust_loss}) [{i.bug}]")
        out.append("")

    out += ["## Stakeholders", ""]
    for sid, value in r.trust.items():
        s = STAKEHOLDERS[sid]
        delta = r.trust_delta.get(sid, 0)
        out.append(f"- {s.name} ({s.role}): trust {value} ({delta:+d})")
    if r.messages:
        out += ["", f"What the PO told them ({CONFIDENCE_TEXT[r.communicated]}):", ""]
        for sid, lines in r.messages.items():
            out.append(f"- **{STAKEHOLDERS[sid].name}**: " + " ".join(lines))
    out.append("")

    out += ["## Mistakes this sprint", ""]
    if not r.findings:
        out.append("None detected. Well played.")
    by_role: dict[str, list] = defaultdict(list)
    for f in r.findings:
        by_role[CATALOG[f.mistake].role].append(f)
    for role in sorted(by_role):
        out += [f"### {role}", ""]
        for f in by_role[role]:
            m = CATALOG[f.mistake]
            who = f" ({f.who})" if f.who else ""
            out.append(f"- **{m.title}**{who}: {f.detail}")
            out.append(f"  - Why it matters: {m.why}")
            out.append(f"  - The human side: {m.human}")
        out.append("")

    out += ["## Suggested improvements", ""]
    out += [f"- {line}" for line in r.improvements] or ["- Keep doing what you are doing."]
    out.append("")

    out += ["## Team", ""]
    for m in r.team:
        out.append(f"- {m['name']} ({m['role']}, {m['trait']}): morale {m['morale']}, fatigue {m['fatigue']}")
    out.append(f"- Working agreements: {', '.join(r.agreements) or 'none'}")
    if r.log:
        out += ["", "Sprint log:", ""] + [f"- {line}" for line in r.log]
    return "\n".join(out) + "\n"


def season_report(game: Game) -> str:
    score = game.score()
    out = ["# Season summary", ""]
    out.append("| Release | Communicated | Recommended | Suite | Escaped | Mistakes |")
    out.append("|---|---|---|---|---|---|")
    for r in game.reports:
        out.append(f"| {r.release} {r.name} | {r.communicated.value} | {r.recommendation.confidence.value} | "
                   f"{_pct(r.analysis.score)} | {len(r.escaped)} | {len(r.findings)} |")
    out.append("")
    for k, v in score.items():
        out.append(f"- {k.replace('_', ' ')}: {v}")
    counts: dict[str, int] = defaultdict(int)
    for r in game.reports:
        for f in r.findings:
            counts[f.mistake] += 1
    if counts:
        out += ["", "## Recurring mistakes", ""]
        for mid, n in sorted(counts.items(), key=lambda kv: -kv[1])[:10]:
            m = CATALOG[mid]
            out.append(f"- {m.title} ({m.role}) x{n}: {m.improvement}")
    return "\n".join(out) + "\n"
