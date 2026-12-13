"""Block 4 step 4: estimate the live-call budget for the 500-row run. No API call is made.

Counts scored requests per LLM stage from code (no hardcoded counts):
- directive extraction (S4): requests whose question fires a directive signal (code/extract/signals.py)
- creative judgement (gate, S2a): (request, candidate ad) pairs whose requirement is text or mixed (visual-only pairs
  are never sent to the text model)
- planner text (S5): one call per scored request at minimum; DESIGN.md section 7 allows up to 8 tool calls and one
  repair turn per case, so the upper bound is 9 per request
The daily cap is LLM_DAILY_REQUEST_CAP when set (its value is used but not printed), else 200.
Run: python -B -I docs/checks/call_budget.py     Writes docs/checks/call_budget_<stamp>.txt (new file each run).
"""
import hashlib
import math
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from extract.signals import SIGNALS, request_signals  # noqa: E402
from gate import classify_requirement  # noqa: E402
from gate.requirements import extract_requirements  # noqa: E402
from providers import default_config  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"call_budget_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
ds = Dataset()
scored = ds.requests("marketing_requests.csv")
out(f"scored requests: {len(scored)}")

# S4
by_kind = Counter()
s4 = []
for r in scored:
    k = request_signals(r)
    if k:
        s4.append(r["case_id"])
        by_kind.update(k)
out(f"\nS4 directive extraction: {len(s4)} requests with at least one signal (1 call each)")
for k in list(SIGNALS) + ["other_price"]:
    out(f"   {k:14s} {by_kind[k]} requests")

# gate
pairs = Counter()
for r in scored:
    reqs = extract_requirements(r["question"])
    if not reqs:
        continue
    ads = sorted({c["ad"] for c in candidates(ds, r)
                  if c["elig"] == 1 and c["src"] == "campaign" and c["camp"] == r["campaign_id"]})
    for _, phrase in reqs:
        pairs[classify_requirement(phrase)[0]] += len(ads)
gate_calls = pairs["text"] + pairs["mixed"]
out(f"\nS2a creative judgement: {gate_calls} text/mixed (request, ad) pairs (1 call each; gate cap 40); "
    f"visual-only pairs not sent to the text model: {pairs['visual']}")

# planner
p_min, p_max = len(scored), len(scored) * 9
out(f"\nS5 planner text: minimum {p_min} (1 call per request); upper bound {p_max} (8 tool calls + 1 repair per request)")

# vision (context only; the stage is blocked)
media = [p for p in (ROOT / "dataset" / "media").rglob("*") if p.is_file()]
uniq = {hashlib.sha256(p.read_bytes()).hexdigest() for p in media}
kinds = Counter(p.suffix.lower() for p in media)
out(f"\n(context, not in the total) S6 media pre-pass: {len(media)} files, {len(uniq)} unique by sha256, by type "
    f"{dict(kinds)}; at least {len(uniq)} vision calls, more for video frames (stage blocked)")

cfg = default_config()
cap = 200
if cfg.is_set("LLM_DAILY_REQUEST_CAP"):
    try:
        cap = int(cfg.get_value("LLM_DAILY_REQUEST_CAP"))
        out("\nLLM_DAILY_REQUEST_CAP: set (value used, not printed)")
    except ValueError:
        out("\nLLM_DAILY_REQUEST_CAP: set but not a whole number; default 200 used")
else:
    out("\nLLM_DAILY_REQUEST_CAP: not set; default 200 used")
tot_min = len(s4) + gate_calls + p_min
tot_max = len(s4) + gate_calls + p_max
out(f"TOTAL live calls (S4 + S2a + S5): minimum {tot_min}, upper bound {tot_max}")
out(f"days at the daily cap: minimum {math.ceil(tot_min / cap)}, upper bound {math.ceil(tot_max / cap)} "
    f"(cache hits on a re-run cost 0 calls)")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
