"""Validator tests with planted errors (Block 3 step 13). Uses one real sample plan, built by the pipeline from
dataset/ (read-only), and plants one error per copy. Each copy must fail exactly the check the error targets.

    python -B -I -m unittest discover -s code/validator -p "test_validator.py" -v      (from the repo root)
"""
import copy
import json
import sys
import unittest
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))

from evidence import Dataset, candidates  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from validator import validate_row  # noqa: E402
from writer import build_row, dumps  # noqa: E402

DS = Dataset()
SAMPLE = DS.requests("sample_marketing_requests.csv")


def pick_case():
    """First sample with a funded row under an ad limit and an ineligible scope holding a campaign ad of the case."""
    for r in SAMPLE:
        T = candidates(DS, r)
        alloc, un = plan_request(r, T)
        by = {(c["ad"], c["scope"]): c for c in T}
        limited = [a for a in alloc if by[(a[0], a[1])]["ad_cap"] is not None]
        inel = [c for c in T if c["elig"] != 1 and c["src"] == "campaign" and c["camp"] == r["campaign_id"]]
        if limited and inel and un >= 2:
            return r, T, (alloc, un), limited[0], inel[0]
    raise AssertionError("no suitable sample found")


REQ, T, PLAN, LIMITED, INELIGIBLE = pick_case()
BASE = build_row(DS, REQ, T, PLAN)


def failing(row):
    return sorted(x.name for x in validate_row(REQ, row, DS, T) if not x.ok)


def failing_for(req, row, t):
    return sorted(x.name for x in validate_row(req, row, DS, t) if not x.ok)


class PlantedErrors(unittest.TestCase):
    def test_clean_plan_passes_all_eleven(self):
        res = validate_row(REQ, BASE, DS, T)
        self.assertEqual(len(res), 13)                  # I1-I11 plus I12 and I13 (D19, block 5d-final)
        self.assertEqual(failing(BASE), [])

    def test_over_shared_cap_fails_i11(self):
        req = next(r for r in DS.requests("marketing_requests.csv") if r["case_id"] == "case_82")
        t = candidates(DS, req)
        good = build_row(DS, req, t, plan_request(req, t))
        al = json.loads(good["allocations_json"])
        print(f"\n  case_82 solved plan: {al} unallocated {good['unallocated_budget_usd']}")
        base = failing_for(req, good, t)
        # D19: case_82 asks for a test and this deterministic row has no planner text, so I13 fails by design
        self.assertEqual(base, ["I13_requested_test_present"])
        # planted: move the $15 left unallocated onto the first funded row (cap $110 in force, budget $125)
        un = int(float(good["unallocated_budget_usd"]))
        al[0]["allocation_usd"] += un
        bad = dict(good, allocations_json=dumps(al), unallocated_budget_usd="0")
        got = failing_for(req, bad, t)
        print(f"  case_82 +${un} over the shared cap -> failing: {got}")
        self.assertIn("I11_within_shared_cap", got)

    def test_budget_off_by_one_cent(self):
        row = dict(BASE, unallocated_budget_usd=f"{float(BASE['unallocated_budget_usd']) + 0.01:.2f}")
        got = failing(row)
        print(f"\n  {REQ['case_id']} unallocated +0.01 -> failing: {got}")
        self.assertEqual(got, ["I1_budget_balance"])

    def test_funded_scope_not_eligible(self):
        al = json.loads(BASE["allocations_json"])
        al.append({"ad_variant_id": INELIGIBLE["ad"], "scope": {"scope_id": INELIGIBLE["scope"]}, "allocation_usd": 1})
        row = dict(BASE, allocations_json=dumps(al),
                   unallocated_budget_usd=str(int(float(BASE["unallocated_budget_usd"]) - 1)))
        got = failing(row)
        print(f"\n  {REQ['case_id']} +$1 to {INELIGIBLE['ad']}/{INELIGIBLE['scope']} (eligible=0) -> failing: {got}")
        self.assertIn("I2_scope_in_case_and_eligible", got)
        self.assertNotIn("I1_budget_balance", got)

    def test_allocation_above_ad_limit(self):
        al = json.loads(BASE["allocations_json"])
        cap = next(c for c in T if (c["ad"], c["scope"]) == LIMITED[:2])["ad_cap"]
        for a in al:
            if (a["ad_variant_id"], a["scope"]["scope_id"]) == LIMITED[:2]:
                delta = int(cap) + 1 - a["allocation_usd"]
                a["allocation_usd"] = int(cap) + 1
        row = dict(BASE, allocations_json=dumps(al),
                   unallocated_budget_usd=str(int(float(BASE["unallocated_budget_usd"]) - delta)))
        got = failing(row)
        print(f"\n  {REQ['case_id']} {LIMITED[0]}/{LIMITED[1]} set to ad limit {cap:g} + 1 -> failing: {got}")
        self.assertEqual(got, ["I5_within_ad_limit_and_scope_cap"])

    def test_pending_written_as_zero(self):
        ms = json.loads(BASE["decision_metrics_json"])
        ms[0]["secondary"] = dict(ms[0]["secondary"], status="pending", value=0)
        self.assertIn("I7_pending_written_as_null", failing(dict(BASE, decision_metrics_json=dumps(ms))))

    def test_cited_record_after_as_of_and_unknown_id(self):
        late = next(o for o in DS.outcomes.values() if o["reported_on"] > REQ["as_of"])
        refs = json.loads(BASE["evidence_refs_json"]) + [{"source_id": late["report_id"], "detail": "x"},
                                                         {"source_id": "outcome-report_999999", "detail": "x"}]
        self.assertEqual(failing(dict(BASE, evidence_refs_json=dumps(refs))), ["I6_cited_records_on_or_before_as_of"])

    def test_non_compact_json_and_fractional_dollars(self):
        spaced = json.dumps(json.loads(BASE["allocations_json"]))
        self.assertIn("I8_json_cells_compact_arrays", failing(dict(BASE, allocations_json=spaced)))
        al = json.loads(BASE["allocations_json"])
        al[0]["allocation_usd"] = al[0]["allocation_usd"] - 0.5
        row = dict(BASE, allocations_json=dumps(al),
                   unallocated_budget_usd=f"{float(BASE['unallocated_budget_usd']) + 0.5:.2f}")
        self.assertEqual(failing(row), ["I10_whole_dollar_allocations"])

    def test_test_cost_subtracted_from_unallocated(self):
        comps = [{"status": "proposed", "comparison_id": None, "arms": ["a", "b"], "varied": ["x"], "held_fixed": ["y"],
                  "decision_rule": "z", "estimated_cost_usd": 1}]
        row = dict(BASE, comparisons_json=dumps(comps),
                   unallocated_budget_usd=str(int(float(BASE["unallocated_budget_usd"]) - 1)))
        got = failing(row)
        self.assertIn("I9_test_cost_not_in_unallocated", got)


if __name__ == "__main__":
    unittest.main()
