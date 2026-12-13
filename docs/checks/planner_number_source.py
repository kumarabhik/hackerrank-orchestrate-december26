"""Block 5d-final: for a case run with the current planner prompt, read its first cached reply (no live call) and
print the sentences holding the named numbers, plus the case's candidate numbers that could produce them.
Run: python -B -I docs/checks/planner_number_source.py case_06 37,105
"""
import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from planner.planner import MAX_TOKENS, SYSTEM, user_prompt  # noqa: E402
from planner.replay import case_context, s4_directives  # noqa: E402
from providers import GroqProvider, default_config  # noqa: E402

cid, nums = sys.argv[1], sys.argv[2].split(",")
cfg = default_config()
prov = GroqProvider(live_call_cap=0, max_attempts=1, env_config=cfg)
model = (cfg.groq_model("text") or "").strip()
req, t, plan, _ = case_context(cid)
ctx = case_context(cid, s4_directives(req, prov, model))[3]
r = prov.complete(SYSTEM, user_prompt(ctx), model=model, temperature=0, max_tokens=MAX_TOKENS, stage="planner_replay",
                  case_id=cid, low_reasoning=True)
print(f"{cid} first attempt: cache hit {r.usage.cache_hit}")
for n in nums:
    for s in re.split(r"(?<=[.;])\s+", r.text):
        if re.search(rf"(?<![\w.]){re.escape(n)}(?!\d)", s):
            print(f"   [{n}] {s.strip()[:260]}")
rows = [(c["ad"], c["scope"], c["spend_usd"], c["qualifying_outcomes"], c["eligible"]) for c in ctx["candidates"]]
print("candidates (ad, scope, spend, outcomes, eligible):", rows)
print("fixed plan:", ctx["decision_fixed"], "budget", req["budget_usd"])
