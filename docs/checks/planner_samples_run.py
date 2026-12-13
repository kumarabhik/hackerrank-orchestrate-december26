"""Block 5d: planner (S5) on the 37 sample requests, then the acceptance checks.

  python -B -I docs/checks/planner_samples_run.py --cap 40

Before any call: GROQ_API_KEY and GROQ_TEXT_MODEL set (names only), the text model live-confirmed, and the calls
left today under the daily cap (providers/budget.py) cover the run cap; otherwise the run stops and says so.
Per case: evidence pack -> solver (gate verdicts from gate_verdicts_<latest>.json; the samples have none) -> writer
row -> S4 directives from the cache only (a provider with live_call_cap 0; cache hits are served, nothing is sent)
-> planner context -> one planner call (at most 3 attempts). Calls are paced (LLM_REQUESTS_PER_MINUTE or 30).
Stop rules: the run cap or the daily cap reached (checkpoint: cases done are kept; re-running serves them from the
cache), or a live call failing 3 times for one case.
Checks printed: decision cells unchanged vs the writer row for 37 of 37; validator I1-I11 failures; evaluator
verdicts; sample allocations vs dataset/sample_output.csv; text-field coverage vs the worked samples.
Writes docs/checks/planner_samples_<stamp>.txt and .csv, and one trace per case in code/traces/runs/<stamp>/.
"""
import argparse
import csv
import json
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "code" / "evaluation"))
from evaluator import evaluate  # noqa: E402
from evidence import Dataset, candidates  # noqa: E402
from extract import DirectiveExtractor  # noqa: E402
from planner import Planner, build_context  # noqa: E402
from planner.planner import context_hash  # noqa: E402
from providers import GroqProvider, TokenPacer, default_config, redact_org  # noqa: E402
from providers.budget import Pacer, daily_cap, live_calls_on, requests_per_minute, tokens_per_minute  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from validator import validate_row  # noqa: E402
from writer import build_row, write_rows  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--cap", type=int, required=True, help="live calls for the whole run (S4 plus planner)")
ap.add_argument("--s4-cap", type=int, default=15, help="part of --cap for directive extraction on uncached samples")
ap.add_argument("--cases", nargs="*", default=None, help="only these sample case ids (default: all 37)")
ap.add_argument("--hint", action="append", default=[], help="case_id=text: a case-specific prompt note")
a = ap.parse_args()
HINTS = dict(h.split("=", 1) for h in a.hint)
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT, CSV_OUT = CHK / f"planner_samples_{STAMP}.txt", CHK / f"planner_samples_{STAMP}.csv"
TRACE = ROOT / "code" / "traces" / "runs" / STAMP
for p in (OUT, CSV_OUT, TRACE):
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
lists, checks = sorted(CHK.glob("groq_models_2*.txt")), sorted(CHK.glob("groq_live_check_2*.txt"))
live_ids = {json.loads(l)["id"] for l in lists[-1].read_text(encoding="utf-8").splitlines() if l.startswith("{")}
last = checks[-1].read_text(encoding="utf-8")
if not (model in live_ids and "GROQ_TEXT_MODEL: match" in last and "RESULT text=ok" in last):
    out("Blocked: GROQ_TEXT_MODEL is not a live-confirmed id. No call made.")
    finish(2)
usage = ROOT / "code" / "traces" / "usage.jsonl"
cap_day, cap_src = daily_cap(cfg)
rpm, rpm_src = requests_per_minute(cfg)
today = live_calls_on(usage)
left = cap_day - today
out(f"daily cap {cap_day} ({cap_src}); live calls today so far {today}; left today {left}; pacing {rpm}/min ({rpm_src})")
run_cap = min(a.cap, left)
if run_cap <= 0:
    out("STOP: the daily cap is reached. Resume tomorrow (UTC) with: python -B -I docs/checks/planner_samples_run.py --cap 150")
    finish(3)


class Paced:
    """Waits before a call only when the previous call was live (cache hits are not paced)."""

    def __init__(self, inner, pacer):
        self.inner, self.pacer, self.prev_live = inner, pacer, False

    @property
    def live_calls(self):
        return self.inner.live_calls

    def complete(self, *args, **kw):
        if self.prev_live:
            self.pacer.wait()
        before = self.inner.live_calls
        try:
            return self.inner.complete(*args, **kw)
        finally:
            self.prev_live = self.inner.live_calls > before
            if self.prev_live:
                self.pacer.last = self.pacer.clock()


ds = Dataset()
reqs = ds.requests("sample_marketing_requests.csv")
if a.cases:
    reqs = [r for r in reqs if r["case_id"] in set(a.cases)]
worked = ds.sample_output()
vfiles = sorted(CHK.glob("gate_verdicts_2*.json"))
VER = {(v["case_id"], v["ad_id"]): v["verdict"] for v in json.loads(vfiles[-1].read_text(encoding="utf-8"))} if vfiles else {}
out(f"gate verdicts: {vfiles[-1].name if vfiles else 'none'} ({sum(1 for r in reqs for k in VER if k[0] == r['case_id'])} sample pairs)")
tpm, tpm_src = tokens_per_minute(cfg)
tpacer = TokenPacer(tpm)
s4_cap = min(a.s4_cap, run_cap)
s4_prov = GroqProvider(live_call_cap=s4_cap, max_attempts=1, env_config=cfg)
s4_prov.token_pacer = tpacer
s4 = DirectiveExtractor(provider=s4_prov, model=model, sleep=time.sleep)
pl_prov = GroqProvider(live_call_cap=run_cap - s4_cap, max_attempts=1, env_config=cfg)
pl_prov.token_pacer = tpacer
prov = Paced(pl_prov, Pacer(rpm))
planner = Planner(prov, model, sleep=time.sleep)
out(f"token pacing: {tpm} tokens per minute (GROQ_TPM {tpm_src}); planner max_tokens {planner.max_tokens}")
out(f"live-call cap for this run: {run_cap} (S4 {s4_cap}, planner {run_cap - s4_cap}); planner attempts per case: 3 "
    f"(a 429 is waited out and does not count)")
TRACE.mkdir(parents=True)
rows, results, stopped = [], [], None
for req in reqs:
    cid = req["case_id"]
    t = candidates(ds, req)
    plan = plan_request(req, t, verdicts=VER)
    base = build_row(ds, req, t, plan)
    d = s4.extract(req)
    directives = d.directives if d.status == "ok" else None
    ctx = build_context(ds, req, t, plan, directives=directives, verdicts=VER)
    r = planner.plan(base, ctx, hint=HINTS.get(cid, ""))
    trace = {"case_id": cid, "stamp": STAMP, "context_sha256": context_hash(ctx), "s4_status": d.status,
             "s4_cache_hit": d.cache_hit, "planner_status": r.status, "attempts": r.attempts,
             "live_calls": r.live_calls, "decision": ctx["decision_fixed"], "row": r.row}
    (TRACE / f"{cid}.json").write_text(json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    out(redact_org(f"   {cid:9s} s4={d.status}{'(cache)' if d.cache_hit else ''} planner={r.status} attempts={len(r.attempts)} "
        f"live={r.live_calls} finish={[x.get('finish_reason') for x in r.attempts]} "
        f"reasons={[x['reasons'][:1] or x['error'][:60] for x in r.attempts if x['reasons'] or x['error']]}"))
    if r.status in ("call_failed", "stopped"):
        stopped = (cid, r.status, r.attempts[-1]["error"][:160] if r.attempts else "")
        break
    rows.append((req, t, base, r))
out(f"\nlive calls: S4 {s4_prov.live_calls}, planner {prov.live_calls}, total {s4_prov.live_calls + prov.live_calls} "
    f"(cap {run_cap}); S4: {s4.summary()}")
out(f"429 waits: {len(s4_prov.rate_limit_waits) + len(pl_prov.rate_limit_waits)} "
    f"(seconds requested {s4_prov.rate_limit_waits + pl_prov.rate_limit_waits}); token-window waits: {len(tpacer.waited)} "
    f"(total {round(sum(tpacer.waited), 1)} s)")
cache_hits = sum(1 for *_, r in rows for x in r.attempts if x["cache_hit"])
out(f"planner cache hits: {cache_hits}")
if stopped:
    out(redact_org(f"STOP at {stopped[0]}: {stopped[1]} ({stopped[2]}). Cases done are cached; resume with: "
                   f"python -B -I docs/checks/planner_samples_run.py --cap 150"))
    finish(3)
st = Counter(r.status for *_, r in rows)
att = [x for *_, r in rows for x in r.attempts]
out(f"attempts: {len(att)}; finish reason length: {sum(1 for x in att if x.get('finish_reason') == 'length')} "
    f"(cases {sorted({req['case_id'] for req, t, b, r in rows for x in r.attempts if x.get('finish_reason') == 'length'})}); "
    f"parse failures: {sum(1 for x in att if not x.get('parsed') and not x.get('error'))}; rationale-length retries: "
    f"{sum(1 for x in att if any(str(y).startswith('rationale is ') for y in x.get('reasons', [])))}; evidence refs "
    f"dropped for unknown ids: {sum(len(x.get('dropped_refs') or []) for *_, r in rows if r.status == 'ok' for x in r.attempts[-1:])}")
out(f"planner status: {dict(st)}; failed cases (three-failure rule): "
    f"{[req['case_id'] for req, t, b, r in rows if r.status == 'call_failed']}; fallbacks: "
    f"{[req['case_id'] for req, t, b, r in rows if r.status == 'fallback']}")
same = sum(1 for req, t, base, r in rows
           if all(r.row[k] == base[k] for k in ("allocations_json", "unallocated_budget_usd", "decision_metrics_json")))
out(f"decision cells unchanged vs the writer row: {same}/{len(rows)}")
vfail = Counter()
for req, t, base, r in rows:
    for res in validate_row(req, r.row, ds, t):
        if not res.ok:
            vfail[res.name] += 1
out(f"validator I1-I11 failures: {sum(vfail.values())} {dict(vfail)}")
ev = Counter()
for req, t, base, r in rows:
    v = evaluate(ds, req, r.row, expected=worked.get(req["case_id"]), done_stages=frozenset({"S2a"}))
    ev[v.verdict] += 1
    if v.verdict in ("FAIL", "WARN"):
        out(f"   evaluator {v.verdict} {req['case_id']}: {v.reason[:160]}")
out(f"evaluator verdicts: {dict(ev)}")


def norm(js):
    return sorted((x["ad_variant_id"], x["scope"]["scope_id"], float(x["allocation_usd"])) for x in json.loads(js))


sm = sum(1 for req, t, base, r in rows if norm(r.row["allocations_json"]) == norm(worked[req["case_id"]]["allocations_json"])
         and abs(float(r.row["unallocated_budget_usd"]) - float(worked[req["case_id"]]["unallocated_budget_usd"])) < 0.01)
out(f"sample allocations: {sm}/{len(rows)}")
cov = Counter()
for req, t, base, r in rows:
    w = worked[req["case_id"]]
    for col in ("creative_recommendations_json", "comparisons_json"):
        wn, gn = bool(json.loads(w[col])), bool(json.loads(r.row[col]))
        cov[(col, "worked has, we have")] += wn and gn
        cov[(col, "worked has, we do not")] += wn and not gn
        cov[(col, "worked empty, we have")] += (not wn) and gn
    for c in json.loads(r.row["comparisons_json"]):
        cov[("comparisons", c["status"])] += 1
for k, v in sorted(cov.items()):
    out(f"   {k[0]} | {k[1]}: {v}")
write_rows(CSV_OUT, [r.row for *_, r in rows], header=ds.output_header())
out(f"rows written: {CSV_OUT.name}; traces: {TRACE.relative_to(ROOT).as_posix()} ({len(rows)} files)")
finish(0 if same == len(rows) and not vfail and ev["FAIL"] == 0 and sm == len(rows) else 1)
