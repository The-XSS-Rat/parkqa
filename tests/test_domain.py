"""The rulebook and the park's oracle behave as the business rules say."""
import unittest

from parkqa import bugs, park, rules
from parkqa.park import evaluate, normalize_inputs


def run(feature, release_no, bug_ids=(), **inputs):
    r = rules.rules_for(release_no)
    return evaluate(feature, r, normalize_inputs(feature, {k: str(v) for k, v in inputs.items()}), frozenset(bug_ids))


class RulebookTests(unittest.TestCase):
    def test_releases_are_cumulative(self):
        self.assertEqual(rules.rules_for(1)["ticket.child_max_age"], 11)
        self.assertEqual(rules.rules_for(2)["ticket.child_max_age"], 12)
        # A value nobody changed in release 2 is carried forward from release 1.
        self.assertNotIn("ticket.adult_price", rules.release(2).changes)
        self.assertEqual(rules.rules_for(2)["ticket.adult_price"], rules.rules_for(1)["ticket.adult_price"])

    def test_rides_appear_and_disappear(self):
        self.assertIn("pirate_splash", rules.rules_for(1).rides())
        self.assertNotIn("dragon_drop", rules.rules_for(2).rides())
        self.assertIn("dragon_drop", rules.rules_for(3).rides())
        self.assertNotIn("pirate_splash", rules.rules_for(4).rides())

    def test_changed_since_lists_new_values(self):
        changed = rules.rules_for(2).changed_since(rules.rules_for(1))
        self.assertIn("ticket.child_max_age", changed)
        self.assertNotIn("ticket.adult_price", changed - set(rules.release(2).changes))


class OracleTests(unittest.TestCase):
    def test_child_age_boundary(self):
        self.assertEqual(run("ticket", 1, age=11), 3000)
        self.assertEqual(run("ticket", 1, age=12), 4500)
        self.assertEqual(run("ticket", 2, age=12), rules.rules_for(2)["ticket.child_price"])

    def test_free_under_age(self):
        self.assertEqual(run("ticket", 1, age=2), 0)
        self.assertEqual(run("ticket", 1, age=3), 3000)

    def test_invalid_requests_are_refused(self):
        self.assertEqual(run("ticket", 1, age=-1), park.INVALID)
        self.assertEqual(run("ride", 4, ride="pirate_splash", height_cm=150), park.INVALID)

    def test_ride_height(self):
        self.assertEqual(run("ride", 1, ride="thunder_loop", height_cm=120), "ALLOWED")
        self.assertNotEqual(run("ride", 1, ride="thunder_loop", height_cm=119), "ALLOWED")

    def test_partial_refund(self):
        self.assertEqual(run("refund", 1, price_cents=4500, hours_before=30), 2250)
        self.assertEqual(run("refund", 1, price_cents=4500, hours_before=48), 4500)

    def test_format_and_parse_round_trip(self):
        for feature, value in (("ticket", 3300), ("ride", "ALLOWED"), ("refund", 0)):
            text = park.format_output(feature, value)
            self.assertEqual(park.parse_expected(feature, text), value)


class BugTests(unittest.TestCase):
    def test_every_bug_changes_behaviour_somewhere(self):
        """A planted bug that no input can reveal would be unfair to the players."""
        from parkqa.bots import candidate_tests
        for number in range(1, len(rules.RELEASES) + 1):
            r = rules.rules_for(number)
            cands = candidate_tests(r)
            for bug in bugs.applicable(number, r):
                with self.subTest(release=number, bug=bug.id):
                    self.assertTrue(any(
                        evaluate(feature, r, inputs) != evaluate(feature, r, inputs, frozenset({bug.id}))
                        for feature, inputs in cands if feature == bug.feature
                    ), f"{bug.id} cannot be observed in release {number}")

    def test_child_boundary_bug(self):
        self.assertEqual(run("ticket", 1, ["TKT-CHILD-BOUNDARY"], age=11), 4500)


if __name__ == "__main__":
    unittest.main()
