"""Tests written by players are judged fairly: verdicts, mutation score and coverage."""
import unittest

from parkqa import rules
from parkqa.testsuite import Verdict, analyze, judge, parse_line


def history(upto):
    return {n: rules.rules_for(n) for n in range(1, upto + 1)}


class ParseTests(unittest.TestCase):
    def test_parse_line_fills_defaults(self):
        t = parse_line("ticket age=12 day=SAT => 45.00 | youngest adult")
        self.assertEqual(t.feature, "ticket")
        self.assertEqual(t.inputs["age"], 12)
        self.assertEqual(t.inputs["group_size"], 1)
        self.assertEqual(t.expected, 4500)
        self.assertEqual(t.title, "youngest adult")

    def test_parse_line_rejects_nonsense(self):
        for bad in ("ticket age=12", "rollercoaster x=1 => ALLOWED", "ticket shoe=4 => 1.00"):
            with self.subTest(line=bad), self.assertRaises(ValueError):
                parse_line(bad)


class VerdictTests(unittest.TestCase):
    def verdict(self, line, release=2, bugs=frozenset()):
        return judge(parse_line(line), release, rules.rules_for(release), history(release), bugs, []).verdict

    def test_correct(self):
        self.assertEqual(self.verdict("ticket age=12 => 30.00"), Verdict.CORRECT)

    def test_stale_expectation_from_older_release(self):
        self.assertEqual(self.verdict("ticket age=12 => 45.00"), Verdict.STALE)

    def test_blessed_bug(self):
        self.assertEqual(self.verdict("ticket age=12 => 45.00", release=1, bugs=frozenset({"TKT-CHILD-BOUNDARY"}))
                         if False else
                         self.verdict("ticket age=11 => 45.00", release=1, bugs=frozenset({"TKT-CHILD-BOUNDARY"})),
                         Verdict.BLESSED_BUG)

    def test_wrong(self):
        self.assertEqual(self.verdict("ticket age=12 => 12.34"), Verdict.WRONG)


class AnalysisTests(unittest.TestCase):
    def test_boundary_tests_beat_happy_path_tests(self):
        r = rules.rules_for(1)
        happy = [parse_line(f"ticket age={a} => {'30.00' if a < 12 else '45.00'}") for a in (6, 7, 30, 40)]
        edges = [parse_line(line) for line in (
            "ticket age=11 => 30.00", "ticket age=12 => 45.00", "ticket age=2 => 0.00", "ticket age=3 => 30.00")]
        weak = analyze(happy, 1, r, history(1))
        strong = analyze(edges, 1, r, history(1))
        self.assertGreater(strong.feature_score["ticket"], weak.feature_score["ticket"])
        self.assertIn("ticket.child_max_age", weak.untested_keys)
        self.assertNotIn("ticket.child_max_age", strong.untested_keys)

    def test_duplicates_are_noticed(self):
        r = rules.rules_for(1)
        tests = [parse_line("ticket age=30 => 45.00"), parse_line("ticket age=31 => 45.00")]
        self.assertTrue(analyze(tests, 1, r, history(1)).duplicates)


if __name__ == "__main__":
    unittest.main()
