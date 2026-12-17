# ParkQA

**A test-design and teamwork trainer for Scrum teams that run a theme park.**

Your team owns the booking and ride systems of *Parkside Pleasures*. Every sprint brings a new release, new business rules,
a spec that was partly written by someone in a hurry, stakeholders who want things, and people who get tired.
Design the tests that protect the guests, tell the stakeholders the truth, and keep the team healthy enough to do it again
next sprint.

The game then tells you, per person and for the team as a whole, which mistakes it saw and what to try next.

- Python 3.10+, **standard library only**, no network, **no LLM**. Every outcome is reproducible from a seed.
- Not about security. The domain is ticket prices, ride access and refunds.

## Quick start

```bash
python -m parkqa demo --profile messy          # watch a team that cuts every corner
python -m parkqa demo --profile disciplined    # and one that works well together
python -m parkqa play                          # play a season yourself
python -m unittest discover -s tests           # run the project's own tests
```

Or install it (`pip install -e .`) and use the `parkqa` command.

## How a sprint works

| Phase | What you do | What it costs |
|---|---|---|
| Planning | Read the spec, `flag` and `clarify` suspicious statements, `checkin` with the team, `accept`/`decline` stakeholder requests, `decide` on events, choose `practice`s | Focus points of the people involved |
| Tests | `test @Name ticket age=12 => 45.00 \| title` – write test cases against the **true** rules | Focus of the author |
| Build | The developers build. Unclear spec topics, missing practices, overtime and a newcomer working alone all plant bugs | Developer focus; deficits become crunch or slipped scope |
| Explore & run | `explore` what the build does (it may be wrong), `run` the suite, get an honest recommendation | False alarms cost developer focus |
| Communicate | Tell stakeholders `SOLID`, `KNOWN_RISKS` or `SOFT_LAUNCH` | Trust, if the park disagrees with you |
| Open | Escaped bugs become guest incidents with complaints, lost revenue or safety problems | Trust and reputation |
| Retro | Adopt up to two working agreements (some are traps) | Morale and fatigue update |

Type `help` in the game for every command. Run `python -m parkqa play --script examples/first-sprint.txt` to see a
scripted sprint.

## What makes it hard

- **Business rules change every release.** The `rulebook` grows over four releases (prices, age limits, opening hours,
  a new ride, a removed ride, refund fees). Tests that were right last release become **STALE**.
- **The spec lies in specific ways.** Each release's spec mixes correct statements with defects: contradictions, missing
  boundaries, undefined terms, ambiguity, untestable statements, wrong units, stale values and phantom features. Some
  arrive by Slack thread or marketing deck. Only clarifying with the PO reveals the truth.
- **Tests are judged by mutation testing.** About 30 realistic bug patterns are planted as mutants. A suite is as strong
  as the share of mutants its **correct** tests kill. Tests that copy the build's output are **BLESSED_BUG**; tests that
  match no version of the rules are **WRONG**.
- **People are people.** Focus is limited. Fatigue and morale carry over. Traits change behaviour: the HERO quietly
  absorbs the crunch, the QUIET tester only speaks when asked, the NEWCOMER needs pairing, the PEOPLE_PLEASER PO says yes to
  everything.
- **Stakeholders remember.** Six stakeholders (director, finance, operations, ride safety, marketing, guest experience)
  each care about different features. Overpromising doubles the trust lost when bugs escape; naming the risks halves it.
- **Events interrupt.** A marketing promise that contradicts the spec, a sick day, a CEO deadline, a safety audit, a spec
  rewrite, a team conflict, a vendor sending values in other units, a mid-sprint price change.

## Mistakes the game detects

`python -m parkqa mistakes` prints the catalogue: about 40 mistakes across PO, SM, DEV, QA and the TEAM as a whole, each
with *why it matters*, *the human side* and *an improvement to try*. Examples:

- QA: only happy paths, boundaries from one side only, copied the system's output, kept stale tests, no negative tests.
- DEV: built from an unclarified statement, no review, no developer tests, newcomer left alone, hero culture.
- PO: unchallenged spec defects, said yes to every request, promised more than the evidence supports.
- SM: overcommitted plan, overtime as a plan, ignored conflict, burnout ignored, no retro actions.
- TEAM: only testers test, bus factor, blame, skipped retro, a quiet voice never heard, released without evidence.

## Project layout

| Module | Responsibility |
|---|---|
| `rules.py` | The true rulebook per release (cumulative changes) |
| `park.py` | The oracle: ticket pricing, ride access, refunds |
| `bugs.py` | Planted bug patterns and their real-world impact |
| `spec.py` | Spec generation with realistic defects |
| `team.py`, `stakeholders.py`, `events.py`, `agreements.py` | People, expectations, interruptions, working agreements |
| `testsuite.py` | Test parsing, verdicts, mutation score, boundary coverage |
| `engine.py` | The game loop: phases, focus, build, incidents, trust |
| `mistakes.py` | Mistake detection and improvement suggestions |
| `bots.py` | Reference teams used for demos and balance tests |
| `report.py`, `cli.py` | Markdown reports and the command line |

Your own team: `python -m parkqa play --team examples/team.json`. Write reports to disk with `--reports reports/`.
Facilitators can print the true rules with `python -m parkqa rulebook --release 2`.

## Status

This is a starting point: a playable command-line season with four releases. Ideas for next steps include a browser
interface for the whole team, more domains (food courts, season passes, staffing), facilitator dashboards and saved games.

## Licence

MIT, see [LICENSE](LICENSE).
