"""Offline tests for the MILP solver's shared-cap constraint (block 4d, E62, D11) and the text-cap parser.

    python -B -I -m unittest discover -s code/solver -p "test_milp.py" -v      (from the repo root)
"""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from solver.milp import solve_rows  # noqa: E402
from solver.textcaps import AmbiguousCap, shared_cap  # noqa: E402

INF = math.inf


def row(ad, scope, w, acap=INF, scap=INF, indiv=None):
    return dict(ad=ad, scope=scope, w=w, acap=acap, scap=scap, indiv=indiv)


# two ads in two scopes; ad_1 is the more efficient; each row capped at $70 by its ad limit
ROWS = [row("ad_1", "scope_1", 2.0, acap=70), row("ad_2", "scope_2", 1.0, acap=70)]
COVER = frozenset({"ad_1", "ad_2"})


class SharedCapConstraint(unittest.TestCase):
    def test_plan_under_the_cap_is_unchanged(self):
        free = solve_rows(ROWS, 100)
        capped = solve_rows(ROWS, 100, group_caps=[(COVER, 130)])
        print(f"\n  under cap 130, budget 100: free {free} capped {capped}")
        self.assertEqual(free, capped)
        self.assertEqual(free, ([("ad_1", "scope_1", 70.0), ("ad_2", "scope_2", 30.0)], 0.0))

    def test_plan_over_the_cap_is_reduced_to_fit(self):
        free = solve_rows(ROWS, 140)
        capped = solve_rows(ROWS, 140, group_caps=[(COVER, 110)])
        total = sum(a[2] for a in capped[0])
        print(f"  over cap: free {free}; cap 110 -> {capped} (total {total:g})")
        self.assertEqual(sum(a[2] for a in free[0]), 140)
        self.assertEqual(total, 110)
        self.assertEqual(capped, ([("ad_1", "scope_1", 70.0), ("ad_2", "scope_2", 40.0)], 30.0))   # best ad first

    def test_plan_exactly_at_the_cap_is_accepted(self):
        capped = solve_rows(ROWS, 140, group_caps=[(COVER, 140)])
        self.assertEqual(capped, solve_rows(ROWS, 140))
        self.assertEqual(sum(a[2] for a in capped[0]), 140)

    def test_cap_of_zero_allocates_nothing(self):
        capped = solve_rows(ROWS, 140, group_caps=[(COVER, 0)])
        print(f"  cap 0 -> {capped}")
        self.assertEqual(capped, ([], 140.0))

    def test_cap_only_binds_the_named_ads(self):
        rows = ROWS + [row("ad_3", "scope_1", 0.5, acap=50)]
        capped = solve_rows(rows, 200, group_caps=[(COVER, 60)])
        self.assertEqual(sum(a[2] for a in capped[0] if a[0] in COVER), 60)
        self.assertIn(("ad_3", "scope_1", 50.0), capped[0])

    def test_cap_works_with_an_all_or_nothing_row(self):
        rows = [row("ad_1", "scope_1", 2.0, acap=80, indiv=80), row("ad_2", "scope_2", 1.0, acap=70)]
        capped = solve_rows(rows, 140, group_caps=[(COVER, 75)])
        self.assertEqual(capped, ([("ad_2", "scope_2", 70.0)], 70.0))   # the $80 block cannot fit under $75


Q = ("The client has $125 left. The shared cap covers ad_135 and ad_136 together. The shared cap published and "
     "effective on 2026-09-29 was $133. The shared cap published and effective on 2026-10-05 is $110.")


class TextCapParser(unittest.TestCase):
    def test_cap_in_force_at_as_of(self):
        c = shared_cap({"case_id": "c", "question": Q, "as_of": "2026-10-06"})
        self.assertEqual((c.ads, c.amount, c.effective_on), (frozenset({"ad_135", "ad_136"}), 110.0, "2026-10-05"))
        c2 = shared_cap({"case_id": "c", "question": Q, "as_of": "2026-10-01"})
        self.assertEqual(c2.amount, 133.0)                                   # the later cap is not yet in force
        self.assertIsNone(shared_cap({"case_id": "c", "question": Q, "as_of": "2026-09-01"}))

    def test_no_cap_sentence_gives_none(self):
        self.assertIsNone(shared_cap({"case_id": "c", "question": "Fund the best ad.", "as_of": "2026-01-01"}))

    def test_cap_without_coverage_is_not_guessed(self):
        q = "The shared cap published and effective on 2026-10-05 is $110."
        with self.assertRaises(AmbiguousCap):
            shared_cap({"case_id": "c", "question": q, "as_of": "2026-10-06"})


if __name__ == "__main__":
    unittest.main()
