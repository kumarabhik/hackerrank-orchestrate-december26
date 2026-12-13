"""Block 5d-finish step 4 (D17): first-attempt planner input size per request, measured with
providers.estimate_tokens (the estimator the token pacer uses) on system + user prompt. Also checks that every id
the planner's check accepts appears in the compact prompt. No call.
Run: python -B -I docs/checks/planner_token_sizes.py [--scored]
"""
import json
import statistics
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from planner import build_context  # noqa: E402
from planner.planner import MAX_INPUT_TOKENS, MAX_TOKENS, PROMPT_VERSION, SYSTEM, _ids, _ids_full, user_prompt  # noqa: E402
from providers import estimate_tokens  # noqa: E402
from solver.allocate import plan_request  # noqa: E402

ds = Dataset()
CHK = ROOT / "docs" / "checks"
vf = sorted(CHK.glob("gate_verdicts_2*.json"))
VER = {(v["case_id"], v["ad_id"]): v["verdict"] for v in json.loads(vf[-1].read_text(encoding="utf-8"))}
sets = [("samples", ds.requests("sample_marketing_requests.csv"))]
if "--scored" in sys.argv:
    sets.append(("scored", ds.requests("marketing_requests.csv")))
print(f"prompt version {PROMPT_VERSION}; max_tokens {MAX_TOKENS}; input limit {MAX_INPUT_TOKENS}; system prompt "
      f"{estimate_tokens(SYSTEM)} tokens (estimate)")
for name, reqs in sets:
    sizes, missing_ids, over, hidden = [], 0, [], 0
    for req in reqs:
        t = candidates(ds, req)
        plan = plan_request(req, t, verdicts=VER)
        ctx = build_context(ds, req, t, plan, directives=None, verdicts=VER)
        up = user_prompt(ctx)
        n = estimate_tokens(SYSTEM + up)
        sizes.append((n, req["case_id"]))
        missing_ids += sum(1 for i in _ids(ctx) if i not in up)
        hidden += len(_ids_full(ctx) - _ids(ctx))
        if n > MAX_INPUT_TOKENS:
            over.append((req["case_id"], n))
        if name == "samples":
            print(f"   {req['case_id']:9s} {n}")
    ns = [n for n, _ in sizes]
    print(f"{name}: {len(ns)} requests; input tokens min {min(ns)}, median {statistics.median(ns)}, max {max(ns)} "
          f"({max(sizes)[1]}); over {MAX_INPUT_TOKENS}: {len(over)} {over[:10]}; ids the check accepts that are missing "
          f"from the prompt: {missing_ids}; record ids of the full context not shown (ineligible-scope records and "
          f"segments the question does not ask about; not citable): {hidden}")
