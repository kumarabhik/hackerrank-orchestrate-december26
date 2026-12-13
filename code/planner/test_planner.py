"""Planner tests (block 5d). Context numbers are checked against the worked samples; reply checks and the fallback
are checked with a scripted provider (no API call).

    python -B -I -m unittest discover -s code/planner -p "test_planner.py" -v      (from the repo root)
"""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))

from evidence import Dataset, candidates  # noqa: E402
from planner import FALLBACK_NOTE, Planner, build_context, check_reply, merge  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from writer import build_row  # noqa: E402

DS = Dataset()
SAMPLES = {r["case_id"]: r for r in DS.requests("sample_marketing_requests.csv")}
WORKED = DS.sample_output()


def setup(cid, directives=None):
    req = SAMPLES[cid]
    t = candidates(DS, req)
    plan = plan_request(req, t)
    row = build_row(DS, req, t, plan)
    return req, row, build_context(DS, req, t, plan, directives=directives)


class Scripted:
    def __init__(self, replies):
        self.replies, self.live_calls, self.prompts = list(replies), 0, []

    def complete(self, system, user, **kw):
        self.live_calls += 1
        self.prompts.append(user)
        return SimpleNamespace(text=self.replies.pop(0), usage=SimpleNamespace(cache_hit=False))


class Context(unittest.TestCase):
    def test_brief_and_completed_comparison_case_01(self):
        req, row, ctx = setup("case_01")
        self.assertIn("starbucks", ctx["brief"]["file"])
        cmp = next(c for c in ctx["completed_comparisons"] if c["comparison_id"] == "ab-test_01")
        got = sorted((a["cost_per_outcome_usd"], a["secondary_rate_pct"]) for a in cmp["arms"])
        print(f"\n  case_01 ab-test_01 arms (cost per outcome, uninstall %): {got}")
        self.assertEqual(got, [(6, 12), (9, 4)])            # worked finding: video $6 and 12%, text $9 and 4%

    def test_segment_window_case_34(self):
        req, row, ctx = setup("case_34")
        s = next(s for s in ctx["video_segments"] if s["segment_report_id"] == "video-segment_473")
        print(f"  case_34 video-segment_473: {s['window']} clicks {s['cta_clicks']} starts {s['playbacks_at_start']} "
              f"per 100 {s['cta_clicks_per_100_starts']}")
        self.assertEqual((s["window"], s["cta_clicks"], s["playbacks_at_start"], s["cta_clicks_per_100_starts"]),
                         ("00:04\u201300:07.8", 29, 549, 5.28))

    def test_feasibility_matches_worked_636_and_637(self):
        for cid in ("case_636", "case_637"):
            req, row, ctx = setup(cid, {"test_prices": [{"amount_usd_per_arm": "25"}]})
            f = ctx["test_feasibility"]
            w = next(c for c in json.loads(WORKED[cid]["comparisons_json"]) if "estimated_cost_usd" in c)
            print(f"  {cid} feasibility {f}")
            self.assertEqual((f["estimated_cost_usd"], f["available_for_test_usd"], f["fits_budget"]),
                             (w["estimated_cost_usd"], w["available_for_test_usd"], w["fits_budget"]))


GOOD_636 = {
    "creative_recommendations": [{"ad_variant_id": "ad_139", "element": "second sentence of the copy",
                                  "proposed_change": "Spell out the expected-output check.", "reference": None,
                                  "reason": "Name the check users complete.", "source_id": "ad_139"}],
    "comparisons": [{"status": "proposed", "comparison_id": None, "arms": ["current sentence", "explicit check"],
                     "varied": ["verification sentence"], "held_fixed": ["audience", "video", "CTA"],
                     "decision_rule": "Switch if verified workflows cost less and failures stay at or below 6%.",
                     "estimated_cost_usd": 999}],
    "evidence_refs": [{"source_id": "ad_139", "detail": "current copy"}],
    "rationale": "Keep ad_139 within the 6% limit; the remaining $60 covers two $25 arms."}


class Reply(unittest.TestCase):
    def test_good_reply_accepted_and_decision_cells_unchanged(self):
        req, row, ctx = setup("case_636", {"test_prices": [{"amount_usd_per_arm": "25"}]})
        self.assertEqual(check_reply(GOOD_636, ctx), [])
        out = merge(row, json.loads(json.dumps(GOOD_636)), ctx)
        for k in ("allocations_json", "unallocated_budget_usd", "decision_metrics_json"):
            self.assertEqual(out[k], row[k])
        c = json.loads(out["comparisons_json"])[0]
        print(f"\n  merged proposed test: cost {c['estimated_cost_usd']} available {c['available_for_test_usd']} "
              f"fits {c['fits_budget']}")
        self.assertEqual((c["estimated_cost_usd"], c["available_for_test_usd"], c["fits_budget"]), (50, 60, True))

    def test_invented_number_unknown_id_bad_timestamp_rejected(self):
        req, row, ctx = setup("case_34")
        bad = {"creative_recommendations": [{"ad_variant_id": "ad_13", "element": "opening", "proposed_change": "x",
                                             "reference": "00:05\u201300:09", "source_id": "video-segment_99999"}],
               "comparisons": [{"status": "proposed", "comparison_id": "ab-test_01", "arms": ["a", "b"],
                                "varied": ["x"], "held_fixed": ["y"], "decision_rule": "z"}],
               "evidence_refs": [], "rationale": "Clicks rose 47.3% after the edit."}
        errs = check_reply(bad, ctx)
        print(f"  rejected for: {errs}")
        joined = " | ".join(errs)
        for part in ("not in the context", "00:05", "must be null", "47.3"):
            self.assertIn(part, joined)


class Attempts(unittest.TestCase):
    def test_fallback_after_three_failures_keeps_decision_and_records_it(self):
        req, row, ctx = setup("case_02")
        prov = Scripted(["not json", "{}", json.dumps({"rationale": ""})])
        r = Planner(prov, "fake").plan(row, ctx)
        print(f"\n  fallback -> status {r.status}, calls {r.live_calls}, rationale tail: {r.row['rationale'][-120:]}")
        self.assertEqual((r.status, r.live_calls, len(r.attempts)), ("fallback", 3, 3))
        self.assertIn(FALLBACK_NOTE, r.row["rationale"])
        for k in ("allocations_json", "unallocated_budget_usd", "decision_metrics_json", "comparisons_json"):
            self.assertEqual(r.row[k], row[k])

    def test_three_provider_errors_stop_without_fallback_text(self):
        req, row, ctx = setup("case_02")

        class Failing(Scripted):
            def complete(self, system, user, **kw):
                self.live_calls += 1
                raise RuntimeError("503")
        waits = []
        r = Planner(Failing([]), "fake", sleep=waits.append).plan(row, ctx)
        self.assertEqual((r.status, r.live_calls, waits), ("call_failed", 3, [10.0, 20.0]))
        self.assertEqual(r.row, row)

    def test_retries_never_repeat_a_prompt_and_cutoff_is_named(self):
        req, row, ctx = setup("case_02")

        class Cut(Scripted):
            def complete(self, system, user, **kw):
                self.live_calls += 1
                self.prompts.append(user)
                return SimpleNamespace(text='{"creative_recommendations": [', usage=SimpleNamespace(
                    cache_hit=False, output_tokens=kw["max_tokens"]))
        prov = Cut([])
        r = Planner(prov, "fake").plan(row, ctx)
        self.assertEqual(len(set(prov.prompts)), 3)                     # three different prompts
        self.assertIn("cut off at the output limit", r.attempts[0]["reasons"][0])

    def test_retry_with_reasons_then_success(self):
        req, row, ctx = setup("case_636", {"test_prices": [{"amount_usd_per_arm": "25"}]})
        bad = dict(GOOD_636, rationale="It saves 37.5%.")
        prov = Scripted([json.dumps(bad), json.dumps(GOOD_636)])
        r = Planner(prov, "fake").plan(row, ctx)
        self.assertEqual((r.status, r.live_calls), ("ok", 2))
        self.assertIn("37.5", prov.prompts[1])          # the second prompt carries the rejection reasons


class Per100(unittest.TestCase):
    """Block 5d-finish step 7: '100' is accepted in the unit phrase 'per 100' when the evidence lists a per-100
    measure; a number that is not in the evidence is still rejected."""

    def reply(self, rationale):
        return {"creative_recommendations": [], "comparisons": [], "evidence_refs": [], "rationale": rationale}

    def test_per_100_unit_accepted_when_listed(self):
        from planner.planner import allowed_numbers, per_100_listed
        req, row, ctx = setup("case_01")                       # segments shown; the question has no "per 100"
        self.assertTrue(per_100_listed(ctx))
        self.assertNotIn(100.0, allowed_numbers(ctx))          # 100 is not a value in this case's evidence
        errs = [e for e in check_reply(self.reply("CTA clicks per 100 starts were highest at the phone shot."), ctx)
                if e.startswith("numbers")]               # case_01 also asks for a test (I13); only numbers matter here
        print(f"\n  'per 100' with a listed per-100 measure -> {errs}")
        self.assertEqual(errs, [])

    def test_number_not_in_evidence_still_rejected(self):
        req, row, ctx = setup("case_01")
        errs = check_reply(self.reply("Clicks per 100 starts rose by 100, then 133 more."), ctx)
        print(f"  unlisted numbers -> {errs}")
        self.assertTrue(errs and "100" in errs[0] and "133" in errs[0])


class Truncation(unittest.TestCase):
    """Block 5d-close step 3: finish reason 'length' (or JSON that cannot be parsed) is a failed attempt and is never
    written to the output."""

    def test_length_reply_counts_and_is_not_written(self):
        req, row, ctx = setup("case_636", {"test_prices": [{"amount_usd_per_arm": "25"}]})
        valid = json.dumps(GOOD_636)                         # even a parseable reply is rejected when cut off

        class Len(Scripted):
            def complete(self, system, user, **kw):
                self.live_calls += 1
                self.prompts.append(user)
                return SimpleNamespace(text=valid, finish_reason="length",
                                       usage=SimpleNamespace(cache_hit=False, input_tokens=900, output_tokens=1500))
        prov = Len([])
        r = Planner(prov, "fake").plan(row, ctx)
        print(f"\n  finish_reason length x3 -> status {r.status}, attempts {len(r.attempts)}, "
              f"reason {r.attempts[0]['reasons'][0][:60]}")
        self.assertEqual((r.status, len(r.attempts), prov.live_calls), ("fallback", 3, 3))
        self.assertTrue(all("finish reason length" in a["reasons"][0] for a in r.attempts))
        self.assertEqual(r.row["comparisons_json"], row["comparisons_json"])           # nothing merged
        self.assertEqual(r.row["creative_recommendations_json"], row["creative_recommendations_json"])


class OtherFailures(unittest.TestCase):
    """Block 5d-close step 4: invented comparison ids are rejected; an over-long rationale gets one retry with a
    shorter-length instruction, which counts as one attempt."""

    def test_unknown_evidence_ref_dropped_not_written(self):
        req, row, ctx = setup("case_02")
        reply = {"creative_recommendations": [], "comparisons": [], "rationale": "Keep the plan.",
                 "evidence_refs": [{"source_id": "ad_08_scope_76", "detail": "made-up id"}]}
        self.assertEqual(check_reply(reply, ctx), [])
        out = merge(row, reply, ctx)
        self.assertNotIn("ad_08_scope_76", out["evidence_refs_json"])
        r = Planner(Scripted([json.dumps(reply)]), "fake").plan(row, ctx)
        self.assertEqual(r.attempts[0]["dropped_refs"], ["ad_08_scope_76"])

    def test_planted_comparison_id_rejected(self):
        req, row, ctx = setup("case_02")
        self.assertEqual(ctx["completed_comparisons"], [])
        bad = {"creative_recommendations": [], "evidence_refs": [], "rationale": "Keep the plan.",
               "comparisons": [{"status": "analyzed", "comparison_id": "comp_chi", "varied": ["x"], "held_fixed": ["y"],
                                "finding": "z"}]}
        errs = check_reply(bad, ctx)
        print(f"\n  planted comparison id -> {errs}")
        self.assertTrue(any("comp_chi" in e and "not a completed comparison" in e for e in errs))
        self.assertEqual(check_reply(dict(bad, comparisons=[]), ctx), [])          # empty list accepted

    def test_long_rationale_retried_once_with_length_instruction(self):
        req, row, ctx = setup("case_02")
        long = {"creative_recommendations": [], "comparisons": [], "evidence_refs": [], "rationale": "Keep the plan. " * 44}
        short = dict(long, rationale="Keep the plan.")
        prov = Scripted([json.dumps(long), json.dumps(short)])
        r = Planner(prov, "fake").plan(row, ctx)
        print(f"  long rationale -> status {r.status}, attempts {len(r.attempts)}; second prompt asks: "
              f"{'rewrite the rationale in at most 600 characters' in prov.prompts[1]}")
        self.assertEqual((r.status, len(r.attempts), prov.live_calls), ("ok", 2, 2))
        self.assertIn("rewrite the rationale in at most 600 characters", prov.prompts[1])
        self.assertLessEqual(len(r.row["rationale"]), 600)


if __name__ == "__main__":
    unittest.main()
