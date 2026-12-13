"""Null and zero handling in decision_metrics_json (block 4f step 2; invariant 7; output_json.md: "Use null for a value
you can't report. Use 0 for a measured zero.").

    python -B -I -m unittest discover -s code/writer -p "test_nullzero.py" -v      (from the repo root)
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from writer.format import metric_rows  # noqa: E402

DS = SimpleNamespace(deliveries={"delivery_1": {"delivery_date": "2026-01-01"}})


def cand(**kw):
    base = dict(ad="ad_1", scope="scope_1", elig=1, spend=50.0, outs=0, ps="confirmed", ss="confirmed", rate=0.0,
                meets=True, cpo=None, net=None, sec_num=0, sec_den=20, delivery_ids=["delivery_1"])
    base.update(kw)
    return base


def req(objective):
    return {"objective": objective, "secondary_metric": "refund_rate", "secondary_operator": "<=",
            "secondary_limit_pct": "5"}


class NullAndZero(unittest.TestCase):
    def test_measured_zero_is_written_as_0(self):
        m = metric_rows(DS, req("max_confirmed_outcomes"), [cand(outs=0, ps="confirmed", rate=0.0, ss="confirmed")])[0]
        print(f"\n  measured zero -> primary.value={m['primary']['value']!r} secondary.value={m['secondary']['value']!r} "
              f"numerator={m['secondary']['numerator']!r}")
        self.assertEqual(m["primary"]["value"], 0)
        self.assertIsNotNone(m["primary"]["value"])
        self.assertEqual(m["secondary"]["value"], 0)
        self.assertEqual((m["secondary"]["numerator"], m["secondary"]["denominator"]), (0, 20))

    def test_pending_is_written_as_null(self):
        m = metric_rows(DS, req("max_confirmed_outcomes"),
                        [cand(outs=3, ps="pending", rate=None, ss="pending", meets=None, sec_num=1, sec_den=10)])[0]
        print(f"  pending -> primary={m['primary']} secondary.value={m['secondary']['value']!r} "
              f"numerator={m['secondary']['numerator']!r}")
        self.assertIsNone(m["primary"]["value"])
        self.assertEqual(m["primary"]["status"], "pending")
        self.assertIsNone(m["secondary"]["value"])
        self.assertIsNone(m["secondary"]["numerator"])
        self.assertIsNone(m["secondary"]["meets_limit"])

    def test_pending_is_never_written_as_0(self):
        for obj in ("max_confirmed_outcomes", "cost_per_outcome", "net_value"):
            m = metric_rows(DS, req(obj), [cand(outs=0, ps="pending", rate=None, ss="pending", meets=None)])[0]
            self.assertIsNone(m["primary"]["value"], obj)
            self.assertIsNot(m["primary"]["value"], 0)
            self.assertIsNone(m["secondary"]["value"], obj)

    def test_d13_zero_outcomes_cost_per_outcome_is_null_confirmed_and_not_fundable(self):
        """D13 (block 5a): zero outcomes under cost_per_outcome -> value null, status confirmed, not fundable."""
        from solver.allocate import fundable
        c = cand(outs=0, ps="confirmed", rate=0.0, ss="confirmed", camp="camp_1", src="campaign",
                 scope_cap=None, ad_cap=None)
        r = dict(req("cost_per_outcome"), campaign_id="camp_1", question="", outcome_value_usd="", case_id="case_x")
        m = metric_rows(DS, r, [c])[0]
        print(f"  D13 zero outcomes, cost_per_outcome -> primary={m['primary']}")
        self.assertIsNone(m["primary"]["value"])
        self.assertEqual(m["primary"]["status"], "confirmed")
        self.assertEqual(fundable(r, [c]), [])
        self.assertEqual(len(fundable(r, [dict(c, outs=2)])), 1)      # the same row with outcomes is fundable


if __name__ == "__main__":
    unittest.main()
