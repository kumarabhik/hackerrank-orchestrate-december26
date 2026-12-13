"""Block 5d-finish step 4 (before compaction): rebuild case_01's first planner prompt with the planner-v1 code and
compare simple size measures with the input_tokens Groq reported for that call (usage.jsonl: case_01, planner, ok,
first line). Read-only; no call. Run: python -B -I docs/checks/token_calibration.py
"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from planner import build_context  # noqa: E402
from planner.planner import SYSTEM, PROMPT_VERSION, context_hash, user_prompt  # noqa: E402
from solver.allocate import plan_request  # noqa: E402

ds = Dataset()
req = next(r for r in ds.requests("sample_marketing_requests.csv") if r["case_id"] == "case_01")
t = candidates(ds, req)
plan = plan_request(req, t)
ctx = build_context(ds, req, t, plan, directives=None, verdicts={})
text = SYSTEM + user_prompt(ctx)
lines = [json.loads(l) for l in (ROOT / "code/traces/usage.jsonl").read_text(encoding="utf-8").splitlines()]
actual = next(l for l in lines if l.get("stage") == "planner" and l.get("case_id") == "case_01" and l.get("status") == "ok")
b, c = len(text.encode("utf-8")), len(text)
print(f"prompt version {PROMPT_VERSION}; context sha256 {context_hash(ctx)[:12]}")
print(f"case_01 first attempt: Groq input_tokens {actual['input_tokens']}; prompt characters {c}; utf-8 bytes {b}")
print(f"bytes per reported token {b / actual['input_tokens']:.3f}; characters per reported token {c / actual['input_tokens']:.3f}")
print("estimator ceil(utf8_bytes / 3) gives", -(-b // 3), "(over-estimates when bytes/token > 3)")
