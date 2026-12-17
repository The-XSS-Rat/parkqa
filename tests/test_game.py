"""A whole season plays through, mistakes are detected, and good teamwork pays off."""
import contextlib
import io
import unittest

from parkqa import cli
from parkqa.agreements import validate
from parkqa.bots import play_season
from parkqa.engine import Game, PhaseError
from parkqa.mistakes import CATALOG, detect
from parkqa.team import NoFocusLeft


class SprintFlowTests(unittest.TestCase):
    def test_phases_must_happen_in_order(self):
        sprint = Game(seed=5).start_sprint()
        with self.assertRaises(PhaseError):
            sprint.run_tests()
        with self.assertRaises(PhaseError):
            sprint.open_park()

    def test_same_seed_same_game(self):
        a = Game(seed="x").start_sprint()
        b = Game(seed="x").start_sprint()
        self.assertEqual([s.text for s in a.statements], [s.text for s in b.statements])

    def test_spec_contains_defects(self):
        sprint = Game(seed=5).start_sprint()
        self.assertTrue(any(s.is_defective for s in sprint.statements))
        self.assertTrue(any(not s.is_defective for s in sprint.statements))

    def test_clarify_reveals_truth_and_costs_focus(self):
        game = Game(seed=5)
        sprint = game.start_sprint()
        defective = next(s for s in sprint.statements if s.is_defective)
        quinn = sprint.member("Quinn")
        before = quinn.focus_left
        sprint.clarify(defective.sid, "Quinn")
        self.assertIn(defective.sid, sprint.clarified)
        self.assertLess(quinn.focus_left, before)

    def test_focus_runs_out(self):
        sprint = Game(seed=5).start_sprint()
        with self.assertRaises(NoFocusLeft):
            for _ in range(100):
                sprint.check_in()

    def test_doing_nothing_is_detected(self):
        game = Game(seed=5)
        sprint = game.start_sprint()
        sprint.build()
        sprint.run_tests()
        sprint.communicate("SOLID")
        sprint.open_park()
        ids = {f.mistake for f in detect(sprint)}
        self.assertTrue(ids, "an idle team must make detectable mistakes")
        self.assertTrue(ids <= set(CATALOG))
        roles = {CATALOG[i].role for i in ids}
        self.assertGreaterEqual(len(roles), 3, f"mistakes should span roles, got {roles}")


class AgreementTests(unittest.TestCase):
    def test_unknown_agreement_is_rejected(self):
        with self.assertRaises(ValueError):
            validate(["MAKE_IT_WORK"])

    def test_too_many_at_once_is_rejected(self):
        with self.assertRaises(ValueError):
            validate(["THREE_AMIGOS", "BOUNDARY_CHECKLIST", "ROUND_ROBIN"])


class SeasonTests(unittest.TestCase):
    def test_discipline_beats_chaos(self):
        for seed in ("1", "2", "3"):
            with self.subTest(seed=seed):
                good = play_season("disciplined", seed=seed).score()
                bad = play_season("messy", seed=seed).score()
                self.assertGreater(good["average_trust"], bad["average_trust"])
                self.assertGreater(good["reputation"], bad["reputation"])
                self.assertLess(good["escaped_bugs"], bad["escaped_bugs"])
                self.assertLess(good["mistakes"], bad["mistakes"])

    def test_messy_team_overpromises_and_is_told_so(self):
        game = play_season("messy", seed="1")
        ids = {f.mistake for r in game.reports for f in r.findings}
        self.assertTrue(any("OVERPROMISE" in i or "PROMISE" in i for i in ids), ids)
        self.assertTrue(all(r.improvements for r in game.reports))


class CliTests(unittest.TestCase):
    def test_scripted_sprint(self):
        out = io.StringIO()
        repl = cli.Repl(Game(seed="cli"), out=out)
        for line in ("spec", "requests", "events", "test @Quinn ticket age=11 => 30.00 | oldest child",
                     "test @Quinn ticket age=nonsense => 1.00", "build", "explore @Ravi ticket age=12",
                     "run", "communicate KNOWN_RISKS", "open", "retro THREE_AMIGOS"):
            self.assertTrue(repl.handle(line))
        text = out.getvalue()
        self.assertIn("Added T1", text)
        self.assertIn("! ", text)  # the nonsense test was refused politely
        self.assertIn("# Release 1", text)
        self.assertIn("Release 2", text)  # the next sprint started

    def test_quit(self):
        self.assertFalse(cli.Repl(Game(), out=io.StringIO()).handle("quit"))

    def test_subcommands_run(self):
        for argv in (["mistakes"], ["tests-template"], ["traits"], ["rulebook", "--release", "2"],
                     ["demo", "--profile", "disciplined", "--seed", "4"]):
            with self.subTest(argv=argv), contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli.main(argv), 0)
                self.assertTrue(out.getvalue().strip())


if __name__ == "__main__":
    unittest.main()
