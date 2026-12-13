"""D19 tests (block 5d-final): derived values (step 3), claim check I12 (step 4), required test I13 (step 5) and
dropped evidence ids (step 6). No API call.

    python -B -I -m unittest discover -s code/planner -p "test_d19.py" -v      (from the repo root)
"""
import json
import sys
import unittest
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(CODE / "evaluation"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from evaluator import evaluate  # noqa: E402
from evidence import Dataset, candidates  # noqa: E402
from planner import build_context, check_reply  # noqa: E402
from planner.claims import test_required  # noqa: E402
from planner.derived import derived_values, find_value  # noqa: E402
from planner.planner import _ids, _strip_ad_words  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from validator.checks import check_i12, check_i13  # noqa: E402
from writer import build_row, dumps  # noqa: E402

DS = Dataset()
REQS = {r["case_id"]: r for r in DS.requests("sample_marketing_requests.csv")}
W = DS.sample_output()


def setup(cid):
    req = REQS[cid]
    t = candidates(DS, req)
    plan = plan_request(req, t)
    return req, t, build_row(DS, req, t, plan), build_context(DS, req, t, plan)


class Derived(unittest.TestCase):
    def test_143_listed_with_formula_and_87_absent_with_reason(self):
        req, t, row, ctx = setup("case_07")
        hit = find_value(derived_values(ctx), 143)
        print(f"\n  case_07 143 -> {[(d['id'], d['name'], d['formula'], d['value']) for d in hit]}")
        self.assertTrue(hit)
        self.assertEqual(hit[0]["name"], "funded total")
        self.assertEqual(hit[0]["formula"], "78 + 65")
        req, t, row, ctx = setup("case_20")
        miss = find_value(derived_values(ctx), 87)
        ids = _ids(ctx)
        stripped = _strip_ad_words("Ad\u202f87 shows delivery shares", ids)
        print(f"  case_20 87 -> derived entries {miss}; 'ad_87' in the evidence {('ad_87' in ids)}; "
              f"reason: written as 'Ad<U+202F>87', the id ad_87, not a value -> text after id reading: {stripped!r}")
        self.assertEqual(miss, [])
        self.assertIn("ad_87", ids)
        self.assertNotIn("87", stripped)

    def test_case_06_per_ad_totals_listed(self):
        req, t, row, ctx = setup("case_06")
        d = derived_values(ctx)
        h37, h105 = find_value(d, 37), find_value(d, 105)
        print(f"  case_06 37 -> {[(x['name'], x['formula']) for x in h37]}; 105 -> {[(x['name'], x['formula']) for x in h105]}")
        self.assertIn(("ad_27 outcomes across its eligible scopes", "18 + 19"), [(x["name"], x["formula"]) for x in h37])
        self.assertIn(("ad_27 spend across its eligible scopes", "51 + 54"), [(x["name"], x["formula"]) for x in h105])


def with_cmp(row, cmps, rationale=None):
    out = dict(row, comparisons_json=dumps(cmps))
    if rationale is not None:
        out["rationale"] = rationale
    return out


ANALYZED = {"status": "analyzed", "comparison_id": "ab-test_01", "arms": ["arm_01", "arm_02"],
            "varied": ["attachment"], "held_fixed": ["copy"]}
PROPOSED = {"status": "proposed", "comparison_id": None, "arms": ["current opening", "order ahead first"],
            "varied": ["opening"], "held_fixed": ["audience"], "decision_rule": "Switch if cheaper and within 10%."}


class ClaimCheck(unittest.TestCase):
    def test_ad_in_several_scopes_is_narrowed_by_region(self):
        from planner.claims import claim_errors, facts
        req, t, row, ctx = setup("case_03")
        f = facts(ctx)
        chicago = [x for x in f["rows"] if x["ad"] == "ad_08" and x["region"] == "Chicago"]
        good = "Chicago ad_08 can tolerate 0 late orders under the 6% limit."
        errs = claim_errors([("rationale", good, None)], f)
        print(f"\n  case_03 Chicago ad_08 rows {[(x['scope'], x['rate'], x['meets']) for x in chicago]} -> errors {errs}")
        # two Chicago scopes with different results: the subject is ambiguous, so the clause is not checked
        self.assertEqual(len({x["meets"] for x in chicago}), 2)
        self.assertEqual(errs, [])
        wrong = [x for x in f["rows"] if x["ad"] == "ad_08" and x["meets"] is False]
        bad = f"ad_08 in {wrong[0]['scope']} meets the 6% limit."
        self.assertTrue(claim_errors([("rationale", bad, None)], f))

    def test_case_01_false_claim_fails_i12(self):
        req, t, row, ctx = setup("case_01")
        false1 = dict(ANALYZED, finding="The video arm (arm_01) at 12% uninstalls meets the 10% limit.")
        false2 = dict(ANALYZED, finding="Boston control 12 outcomes, CPO $6, secondary uninstall 12%; treatment 8 "
                                        "outcomes, CPO $9, secondary uninstall 4%. Primary lift meets cost target, "
                                        "secondary meets \u226410% rule.")          # the planner's actual reply
        true_ = dict(ANALYZED, finding="Video was cheaper at $6 per order, but 12% uninstalls missed the 10% limit. "
                                       "Text passed at 4% and cost $9.")
        r1 = check_i12(req, with_cmp(row, [false1, PROPOSED]), DS, t)
        r2 = check_i12(req, with_cmp(row, [false2, PROPOSED]), DS, t)
        r3 = check_i12(req, with_cmp(row, [true_, PROPOSED]), DS, t)
        print(f"\n  stated 12% arm meets 10% -> ok={r1.ok}: {r1.detail[:150]}")
        print(f"  planner's actual case_01 finding -> ok={r2.ok}: {r2.detail[:150]}")
        print(f"  worked-sample wording -> ok={r3.ok}")
        self.assertFalse(r1.ok)
        self.assertFalse(r2.ok)
        self.assertTrue(r3.ok)


class RequiredTest(unittest.TestCase):
    def test_case_01_missing_opening_test_fails(self):
        req, t, row, ctx = setup("case_01")
        miss = check_i13(req, with_cmp(row, [dict(ANALYZED, finding="x")]), DS, t)
        ok = check_i13(req, with_cmp(row, [dict(ANALYZED, finding="x"), PROPOSED]), DS, t)
        print(f"\n  case_01 without a proposed test -> ok={miss.ok}: {miss.detail}")
        self.assertFalse(miss.ok)
        self.assertTrue(ok.ok)

    def test_rule_agrees_with_the_worked_samples(self):
        asked = {c for c, r in REQS.items() if test_required(r["question"])}
        has = {c for c, w in W.items() if any(x["status"] == "proposed" for x in json.loads(w["comparisons_json"]))}
        print(f"  questions asking for a test {sorted(asked)}; worked answers with a proposed test {sorted(has)}")
        self.assertEqual(asked - has, set(), "a worked answer without a proposed test would fail I13")
        self.assertEqual(has - asked, set(), "a worked proposed test the rule does not detect")


class DroppedIds(unittest.TestCase):
    def test_dropped_id_counted_warned_and_rationale_rejected(self):
        req, t, row, ctx = setup("case_02")
        reply = {"creative_recommendations": [], "comparisons": [], "rationale": "Keep the plan.",
                 "evidence_refs": [{"source_id": "ad_08_scope_76", "detail": "made-up id"}]}
        self.assertEqual(check_reply(reply, ctx), [])                           # counted and dropped, not rejected
        v = evaluate(DS, req, row, expected=W["case_02"], done_stages=frozenset({"S2a", "S4", "S6"}),
                     dropped_ids=["ad_08_scope_76"])
        print(f"\n  evaluator with a dropped id -> {v.verdict}: {v.reason[:120]}")
        self.assertEqual(v.verdict, "WARN")
        bad = dict(reply, rationale="Per ad_08_scope_76 the plan holds.")
        errs = check_reply(bad, ctx)
        print(f"  rationale citing the dropped id -> {errs}")
        self.assertTrue(any("ad_08_scope_76" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
