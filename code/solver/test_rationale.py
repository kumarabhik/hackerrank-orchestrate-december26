"""Offline tests for the Fix B rationale text. Run: python -B -I -m unittest discover -s code/solver -p "test_rationale.py" -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from solver import FLAG_ABOVE_HISTORY, rationale_flags  # noqa: E402
from solver.rationale import build_rationale  # noqa: E402


class Rationale(unittest.TestCase):
    def test_flagged_row_gets_the_flag_text(self):
        # numbers of case_74 / ad_127 / scope_352 from docs/checks/fix_ab_output.txt (funded 160, history 77.56)
        text = build_rationale("ad_127", "scope_352", 160, scope_max_spend=None, historical_spend_usd=77.56)
        print("\nflagged:   ", text)
        self.assertTrue(text.endswith("; funded above observed historical spend."))
        self.assertIn(FLAG_ABOVE_HISTORY, text)

    def test_unflagged_row_has_no_flag(self):
        text = build_rationale("ad_01", "scope_1", 100, scope_max_spend=None, historical_spend_usd=250.0)
        print("\nunflagged: ", text)
        self.assertNotIn("historical", text)

    def test_capped_scope_is_never_flagged(self):
        self.assertEqual(rationale_flags(500.0, 1000, 10.0), [])

    def test_equal_to_history_is_not_flagged(self):
        self.assertEqual(rationale_flags(None, 100, 100.0), [])

    def test_no_history_is_not_flagged(self):
        self.assertEqual(rationale_flags(None, 100, 0.0), [])
        self.assertEqual(rationale_flags(None, 100, None), [])


if __name__ == "__main__":
    unittest.main()
