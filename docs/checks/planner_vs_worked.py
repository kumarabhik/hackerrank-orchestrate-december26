"""Block 5d-finish step 9 (offline part): the numbers the planner pipeline computes in code for case_01, case_34,
case_636 and case_637, next to the worked samples; and evaluator verdicts on the 37 sample rows as written by the
deterministic writer (no planner text: the live sample run was stopped, see the log). No API call.
S4 directives come from the cache only (a provider with live_call_cap 0).
Run: python -B -I docs/checks/planner_vs_worked.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "code" / "evaluation"))
from evaluator import evaluate  # noqa: E402
from evidence import Dataset, candidates  # noqa: E402
from extract import DirectiveExtractor  # noqa: E402
from planner import build_context  # noqa: E402
from providers import GroqProvider, default_config  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from writer import build_row  # noqa: E402

ds = Dataset()
reqs = {r["case_id"]: r for r in ds.requests("sample_marketing_requests.csv")}
W = ds.sample_output()
cfg = default_config()
s4 = DirectiveExtractor(provider=GroqProvider(live_call_cap=0, max_attempts=1, env_config=cfg),
                        model=(cfg.groq_model("text") or "").strip(), sleep=lambda s: None)


def ctx_for(cid):
    req = reqs[cid]
    t = candidates(ds, req)
    plan = plan_request(req, t)
    d = s4.extract(req)
    return build_context(ds, req, t, plan, directives=d.directives if d.status == "ok" else None), d


ok_all = True
c, _ = ctx_for("case_01")
arms = sorted((a["cost_per_outcome_usd"], a["secondary_rate_pct"]) for x in c["completed_comparisons"]
              if x["comparison_id"] == "ab-test_01" for a in x["arms"])
print(f"case_01 ab-test_01 (cost per outcome, uninstall %): code {arms}; worked finding: video $6 and 12%, text $9 and 4%"
      f" -> {'match' if arms == [(6, 12), (9, 4)] else 'MISMATCH'}")
ok_all &= arms == [(6, 12), (9, 4)]
c, _ = ctx_for("case_34")
s = next(x for x in c["video_segments"] if x["segment_report_id"] == "video-segment_473")
wcr = json.loads(W["case_34"]["creative_recommendations_json"])[0]
got = (f"{s['start']}\u2013{s['end']}", s["cta_clicks"], s["playbacks_at_start"], s["cta_clicks_per_100_starts"])
print(f"case_34 video-segment_473 (window, clicks, starts, per 100): code {got}; worked reference {wcr['reference']}, "
      f"rationale '29 CTA clicks across 549 starts ... (5.28 per 100)' -> "
      f"{'match' if got == (wcr['reference'], 29, 549, 5.28) else 'MISMATCH'}")
ok_all &= got == (wcr["reference"], 29, 549, 5.28)
for cid in ("case_636", "case_637"):
    c, d = ctx_for(cid)
    f = c["test_feasibility"]
    w = next(x for x in json.loads(W[cid]["comparisons_json"]) if "estimated_cost_usd" in x)
    want = (w["estimated_cost_usd"], w["available_for_test_usd"], w["fits_budget"])
    got = None if f is None else (f["estimated_cost_usd"], f["available_for_test_usd"], f["fits_budget"])
    print(f"{cid} test (estimated cost, available, fits): code {got} (S4 {d.status}{', cache' if d.cache_hit else ''}); "
          f"worked {want} -> {'match' if got == want else 'MISMATCH'}")
    ok_all &= got == want
ev = Counter()
for cid, req in reqs.items():
    t = candidates(ds, req)
    row = build_row(ds, req, t, plan_request(req, t))
    ev[evaluate(ds, req, row, expected=W.get(cid), done_stages=frozenset({"S2a"})).verdict] += 1
print(f"evaluator on the 37 sample rows (deterministic writer, no planner text): PASS {ev['PASS']}, PENDING "
      f"{ev['PENDING']}, WARN {ev['WARN']}, FAIL {ev['FAIL']}")
print(f"code numbers match the worked samples: {ok_all}")
