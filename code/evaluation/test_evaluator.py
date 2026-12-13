"""Evaluator tests: a clean sample row passes or warns; planted errors fail with the right reason.

    python -B -I -m unittest discover -s code/evaluation -p "test_evaluator.py" -v      (from the repo root)
"""
import json
import sys
import unittest
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(CODE / "evaluation"))

from evaluator import evaluate  # noqa: E402
from evidence import Dataset, candidates  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from writer import build_row, dumps  # noqa: E402

DS = Dataset()
REQ = next(r for r in DS.requests("sample_marketing_requests.csv") if r["case_id"] == "case_02")
T = candidates(DS, REQ)
ROW = build_row(DS, REQ, T, plan_request(REQ, T))


class Evaluator(unittest.TestCase):
    def test_clean_row_is_not_fail(self):
        self.assertIn(evaluate(DS, REQ, ROW).verdict, ("PASS", "PENDING"))

    def test_no_allocation_matching_sample_is_pass_and_text_stage_is_pending(self):
        worked = DS.sample_output()
        for cid, want in (("case_13", "PASS"), ("case_34", "PENDING")):
            req = next(r for r in DS.requests("sample_marketing_requests.csv") if r["case_id"] == cid)
            t = candidates(DS, req)
            row = build_row(DS, req, t, plan_request(req, t))
            v = evaluate(DS, req, row, expected=worked[cid])
            print(f"\n  {cid} -> {v.verdict}: {v.reason}")
            self.assertEqual(v.verdict, want)
        v = evaluate(DS, req, row)                               # same row, no worked sample given
        self.assertEqual(v.verdict, "WARN")

    def test_no_allocation_against_a_funded_sample_is_warn(self):
        req = next(r for r in DS.requests("sample_marketing_requests.csv") if r["case_id"] == "case_13")
        t = candidates(DS, req)
        row = build_row(DS, req, t, plan_request(req, t))
        self.assertEqual(evaluate(DS, req, row, expected=DS.sample_output()["case_02"]).verdict, "WARN")

    def test_wrong_metric_value_fails(self):
        ms = json.loads(ROW["decision_metrics_json"])
        ms[0]["spend_usd"] = ms[0]["spend_usd"] + 1
        v = evaluate(DS, REQ, dict(ROW, decision_metrics_json=dumps(ms)))
        print("\n  wrong spend ->", v.verdict, v.reason)
        self.assertEqual(v.verdict, "FAIL")
        self.assertIn("spend_usd", v.reason)

    def test_late_and_unknown_citations_fail(self):
        late = next(o for o in DS.outcomes.values() if o["reported_on"] > REQ["as_of"])
        refs = json.loads(ROW["evidence_refs_json"]) + [{"source_id": late["report_id"], "detail": "x"},
                                                        {"source_id": "ad-limit_999999", "detail": "x"}]
        v = evaluate(DS, REQ, dict(ROW, evidence_refs_json=dumps(refs)))
        print("  late + unknown citation ->", v.verdict, v.reason)
        self.assertEqual(v.verdict, "FAIL")
        self.assertIn("unknown ids", v.reason)
        self.assertIn("after as_of", v.reason)

    def test_scope_from_another_case_fails(self):
        other = next(s for s in DS.scopes.values() if s["case_id"] and s["case_id"] != REQ["case_id"])
        al = json.loads(ROW["allocations_json"])
        al[0]["scope"]["scope_id"] = other["scope_id"]
        v = evaluate(DS, REQ, dict(ROW, allocations_json=dumps(al)))
        self.assertEqual(v.verdict, "FAIL")
        self.assertIn("not in the case", v.reason)


def scored_row(cid):
    req = next(r for r in DS.requests("marketing_requests.csv") + DS.requests("sample_marketing_requests.csv")
               if r["case_id"] == cid)
    t = candidates(DS, req)
    return req, t, build_row(DS, req, t, plan_request(req, t))


class NullZero(unittest.TestCase):
    """Block 4f step 2: the evaluator accepts a measured 0, and fails a pending value written as 0."""

    def test_measured_zero_accepted_and_null_for_it_fails(self):
        req, t, row = scored_row("case_170")
        ms = json.loads(row["decision_metrics_json"])
        k = next(i for i, m in enumerate(ms) if m["ad_variant_id"] == "ad_107" and m["scope"]["scope_id"] == "scope_1149")
        self.assertEqual((ms[k]["secondary"]["status"], ms[k]["secondary"]["value"]), ("confirmed", 0.0))
        v = evaluate(DS, req, row)
        print(f"\n  case_170 measured secondary 0 -> {v.verdict}")
        self.assertNotEqual(v.verdict, "FAIL")
        ms[k]["secondary"]["value"] = None
        self.assertEqual(evaluate(DS, req, dict(row, decision_metrics_json=dumps(ms))).verdict, "FAIL")

    def test_pending_written_as_null_accepted_and_as_0_fails(self):
        req, t, row = scored_row("case_58")
        ms = json.loads(row["decision_metrics_json"])
        k = next(i for i, m in enumerate(ms) if m["primary"]["status"] == "pending")
        self.assertIsNone(ms[k]["primary"]["value"])
        self.assertNotEqual(evaluate(DS, req, row).verdict, "FAIL")
        ms[k]["primary"]["value"] = 0
        v = evaluate(DS, req, dict(row, decision_metrics_json=dumps(ms)))
        print(f"  case_58 pending primary written as 0 -> {v.verdict}: {v.reason[:90]}")
        self.assertEqual(v.verdict, "FAIL")


class PlantedErrors(unittest.TestCase):
    """Block 4f steps 4-5: each planted error must FAIL with its own reason."""

    def test_over_shared_cap_fails(self):
        req, t, row = scored_row("case_82")
        self.assertNotEqual(evaluate(DS, req, row).verdict, "FAIL")
        al = json.loads(row["allocations_json"])
        un = int(float(row["unallocated_budget_usd"]))
        al[0]["allocation_usd"] += un                                   # $15 more on a covered ad: total 125 > cap 110
        v = evaluate(DS, req, dict(row, allocations_json=dumps(al), unallocated_budget_usd="0"))
        print(f"\n  case_82 over the shared cap -> {v.verdict}: {v.reason[:140]}")
        self.assertEqual(v.verdict, "FAIL")
        self.assertIn("over the shared cap", v.reason)

    def test_funded_scope_not_eligible_fails(self):
        req, t, row = scored_row("case_16")
        inel = next(c for c in t if c["elig"] != 1 and c["src"] == "campaign" and c["camp"] == req["campaign_id"])
        al = json.loads(row["allocations_json"]) + [{"ad_variant_id": inel["ad"], "scope": {"scope_id": inel["scope"]},
                                                     "allocation_usd": 1}]
        v = evaluate(DS, req, dict(row, allocations_json=dumps(al),
                                   unallocated_budget_usd=str(int(float(row["unallocated_budget_usd"])) - 1)))
        print(f"  case_16 funds {inel['scope']} (eligible=0) -> {v.verdict}: {v.reason[:100]}")
        self.assertEqual(v.verdict, "FAIL")
        self.assertIn("not eligible", v.reason)

    def test_cited_record_after_as_of_fails(self):
        late = next(o for o in DS.outcomes.values() if o["reported_on"] > REQ["as_of"])
        refs = json.loads(ROW["evidence_refs_json"]) + [{"source_id": late["report_id"], "detail": "x"}]
        v = evaluate(DS, REQ, dict(ROW, evidence_refs_json=dumps(refs)))
        self.assertEqual(v.verdict, "FAIL")
        self.assertIn("after as_of", v.reason)

    def test_total_allocation_above_budget_fails(self):
        al = json.loads(ROW["allocations_json"])
        al[0]["allocation_usd"] += 20
        # unallocated lowered by 20 so allocations + unallocated still equals the budget; only E7 can catch it
        un = float(ROW["unallocated_budget_usd"]) - 20
        v = evaluate(DS, REQ, dict(ROW, allocations_json=dumps(al), unallocated_budget_usd=f"{un:g}"))
        print(f"  case_02 allocation +$20 with unallocated {un:g} -> {v.verdict}: {v.reason[:100]}")
        self.assertEqual(v.verdict, "FAIL")
        self.assertIn("above the budget", v.reason)


class StageDependency(unittest.TestCase):
    """Block 5a, E70: PASS only when the case depends on no unfinished stage."""

    def test_case_depending_on_unfinished_stage_is_pending_until_stage_done(self):
        from evaluator import ASKS_TEXT, stage_dependencies
        req = next(r for r in DS.requests("marketing_requests.csv")
                   if stage_dependencies(r) == ["S4"] and not ASKS_TEXT.search(r["question"]))
        t = candidates(DS, req)
        row = build_row(DS, req, t, plan_request(req, t))
        self.assertTrue(json.loads(row["allocations_json"]))
        v = evaluate(DS, req, row)
        print(f"\n  {req['case_id']} depends on S4 only, stage not done -> {v.verdict}: {v.reason}")
        self.assertEqual(v.verdict, "PENDING")
        self.assertIn("S4", v.reason)
        v2 = evaluate(DS, req, row, done_stages=frozenset({"S4"}))
        print(f"  {req['case_id']} with S4 done -> {v2.verdict}")
        self.assertEqual(v2.verdict, "PASS")

    def test_case_with_no_dependency_still_passes(self):
        from evaluator import ASKS_TEXT, stage_dependencies
        req = next(r for r in DS.requests("marketing_requests.csv")
                   if not stage_dependencies(r) and not ASKS_TEXT.search(r["question"])
                   and json.loads(scored_row(r["case_id"])[2]["allocations_json"]))
        v = evaluate(DS, req, scored_row(req["case_id"])[2])
        print(f"  {req['case_id']} no dependency -> {v.verdict}")
        self.assertEqual(v.verdict, "PASS")


if __name__ == "__main__":
    unittest.main()
