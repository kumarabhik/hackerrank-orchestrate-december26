"""Block 5d-close step 5: one live planner call per named sample case (no retry), with D18 reasoning_effort "low".
Prints a table: case, finish reason, input and output tokens, JSON parsed, check result.

  python -B -I docs/checks/planner_probe.py --cap 3 [--max-tokens 1500] case_01 case_02 case_03

Same guards as planner_samples_run.py (key and model by name, live-confirmed model, daily cap). S4 directives from
the cache only. Writes docs/checks/planner_probe_<stamp>.txt and one trace per case in code/traces/runs/probe_<stamp>/.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from extract import DirectiveExtractor  # noqa: E402
from planner import Planner, build_context  # noqa: E402
from planner.planner import context_hash  # noqa: E402
from providers import GroqProvider, TokenPacer, default_config, redact_org  # noqa: E402
from providers.budget import daily_cap, live_calls_on, tokens_per_minute  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from writer import build_row  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--cap", type=int, required=True)
ap.add_argument("--max-tokens", type=int, default=None)
ap.add_argument("cases", nargs="+")
a = ap.parse_args()
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT, TRACE = CHK / f"planner_probe_{STAMP}.txt", ROOT / "code" / "traces" / "runs" / f"probe_{STAMP}"
for p in (OUT, TRACE):
    if p.exists():
        sys.exit(f"refusing to overwrite {p}")
LINES = []


def out(s=""):
    print(s, flush=True)
    LINES.append(str(s))


def finish(code):
    OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
    sys.exit(code)


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
cfg = default_config()
for n in ("GROQ_API_KEY", "GROQ_TEXT_MODEL"):
    out(f"{n}: {' / '.join(cfg.status(n))}")
    if not cfg.is_set(n):
        out(f"Blocked: this step needs {n}. Please set it in .env on your machine and tell me when it is set. "
            f"I will not ask you to paste the value.")
        finish(2)
model = cfg.groq_model("text").strip()
cap_day, _ = daily_cap(cfg)
today = live_calls_on(ROOT / "code" / "traces" / "usage.jsonl")
run_cap = min(a.cap, cap_day - today)
out(f"model is GPT-OSS (reasoning_effort sent): {model in ('openai/gpt-oss-120b', 'openai/gpt-oss-20b')}; "
    f"live calls today {today} of {cap_day}; run cap {run_cap}")
if run_cap <= 0:
    out("STOP: the daily cap is reached.")
    finish(3)
tpm, _ = tokens_per_minute(cfg)
prov = GroqProvider(live_call_cap=run_cap, max_attempts=1, env_config=cfg)
prov.token_pacer = TokenPacer(tpm)
s4 = DirectiveExtractor(provider=GroqProvider(live_call_cap=0, max_attempts=1, env_config=cfg), model=model,
                        sleep=lambda s: None)
pl = Planner(prov, model, max_attempts=1, **({"max_tokens": a.max_tokens} if a.max_tokens else {}))
out(f"planner max_tokens {pl.max_tokens}; attempts per case 1")
ds = Dataset()
reqs = {r["case_id"]: r for r in ds.requests("sample_marketing_requests.csv")}
TRACE.mkdir(parents=True)
out(f"{'case':9s} {'finish':8s} {'in_tok':>6s} {'out_tok':>7s} {'parsed':6s} {'cache':5s} check")
cut = []
for cid in a.cases:
    req = reqs[cid]
    t = candidates(ds, req)
    plan = plan_request(req, t)
    d = s4.extract(req)
    ctx = build_context(ds, req, t, plan, directives=d.directives if d.status == "ok" else None)
    r = pl.plan(build_row(ds, req, t, plan), ctx)
    x = r.attempts[-1] if r.attempts else {}
    if x.get("finish_reason") == "length" or not x.get("parsed"):
        cut.append(cid)
    out(redact_org(f"{cid:9s} {x.get('finish_reason') or '-':8s} {x.get('input_tokens', 0):6d} {x.get('output_tokens', 0):7d} "
                   f"{str(x.get('parsed')):6s} {str(x.get('cache_hit')):5s} {r.status}: "
                   f"{(x.get('reasons') or [x.get('error') or 'accepted'])[0][:110]}"))
    (TRACE / f"{cid}.json").write_text(json.dumps({"case_id": cid, "context_sha256": context_hash(ctx),
                                                    "planner_status": r.status, "attempts": r.attempts, "row": r.row},
                                                   ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    if r.status in ("stopped", "call_failed"):
        out("STOP: provider refused or failed")
        break
out(f"live calls: {prov.live_calls}; 429 waits: {len(prov.rate_limit_waits)}; cut off or not parsed: {cut}")
finish(0 if not cut else 1)
