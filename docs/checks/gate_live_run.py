"""Block 5c: creative gate live run on every (request, ad) pair with a creative requirement, then the plans.

  python -B -I docs/checks/gate_live_run.py --dry-run      list requirements and pairs; no provider is built
  python -B -I docs/checks/gate_live_run.py --cap 40       live run (at most 40 live calls in total)

Rules: code/gate/creative.py (D3). A pass needs a quote that the code finds verbatim in the ad copy or CTA.
Visual-only requirements are never sent. A pair's verdict is fail if any requirement fails, unknown if any is unknown,
else pass. Keyword coverage only orders the ads; a pair with full keyword coverage that the model does not pass is
reported as a "demoted keyword pass".
Guards before any call: GROQ_API_KEY and GROQ_TEXT_MODEL set (names only); the text model is in the latest saved live
list and the latest live check matched it. Provider: live_call_cap=N, max_attempts=3 (a call that fails 3 times
stops the run: stop rule). Plans: code/solver/allocate.plan_request with the verdict map and shared caps (D11).
Writes docs/checks/gate_live_run_<stamp>.txt and gate_verdicts_<stamp>.json (new files).
"""
import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from gate import CreativeGate, classify_requirement, gate_decision, keyword_coverage  # noqa: E402
from gate.requirements import extract_requirements  # noqa: E402
from providers import GroqProvider, default_config  # noqa: E402
from solver.allocate import plan_request  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--cap", type=int, default=0)
ap.add_argument("--dry-run", action="store_true")
a = ap.parse_args()
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT, VJSON = CHK / f"gate_live_run_{STAMP}.txt", CHK / f"gate_verdicts_{STAMP}.json"
for p in (OUT, VJSON):
    if p.exists():
        sys.exit(f"refusing to overwrite {p.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


def finish(code):
    OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
    sys.exit(code)


def num(cid):
    return int(cid.split("_")[1])


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
ds = Dataset()
scored, sample = ds.requests("marketing_requests.csv"), ds.requests("sample_marketing_requests.csv")
sample_ids = {r["case_id"] for r in sample}
allreq = {r["case_id"]: r for r in scored + sample}
T = {cid: candidates(ds, r) for cid, r in allreq.items()}
REQS = {cid: extract_requirements(r["question"]) for cid, r in allreq.items()}
REQS = {c: v for c, v in REQS.items() if v}


def case_ads(req):
    return sorted({c["ad"] for c in T[req["case_id"]]
                   if c["elig"] == 1 and c["src"] == "campaign" and c["camp"] == req["campaign_id"]}, key=num)


pairs = []
for cid in sorted(REQS, key=num):
    phrases = [p for _, p in REQS[cid]]
    ads = sorted(case_ads(allreq[cid]), key=lambda ad: (-max(keyword_coverage(p, ds.ads[ad]["ad_copy"], ds.ads[ad]["cta"])
                                                             for p in phrases), num(ad)))
    for ad in ads:
        pairs.append((cid, ad, phrases))
types = Counter(classify_requirement(p)[0] for v in REQS.values() for _, p in v)
need = [(c, ad, p) for c, ad, ps in pairs for p in ps if classify_requirement(p)[0] in ("text", "mixed")]
out(f"requests with a creative requirement: {len(REQS)} (scored {sum(1 for c in REQS if c not in sample_ids)}, "
    f"sample {sum(1 for c in REQS if c in sample_ids)})")
out(f"requirements: {sum(len(v) for v in REQS.values())}; by type: {dict(types)}")
out(f"(request, ad) pairs: {len(pairs)}; (pair, requirement) judgements needing the text model: {len(need)}")
if a.dry_run:
    for c, ad, ps in pairs:
        out(f"   {c} {ad}: {[(classify_requirement(p)[0], p) for p in ps]}")
    out("dry run: no provider built, no call made")
    finish(0)

cfg = default_config()
for n in ("GROQ_API_KEY", "GROQ_TEXT_MODEL"):
    out(f"{n}: {' / '.join(cfg.status(n))}")
    if not cfg.is_set(n):
        out(f"Blocked: this step needs {n}. No call made.")
        finish(2)
model = cfg.groq_model("text").strip()
lists, checks = sorted(CHK.glob("groq_models_2*.txt")), sorted(CHK.glob("groq_live_check_2*.txt"))
live_ids = {json.loads(l)["id"] for l in lists[-1].read_text(encoding="utf-8").splitlines() if l.startswith("{")}
last = checks[-1].read_text(encoding="utf-8")
ok_model = model in live_ids and "GROQ_TEXT_MODEL: match" in last and "RESULT text=ok" in last
out(f"text model live-confirmed ({lists[-1].name}, {checks[-1].name}): {ok_model}")
if not ok_model:
    out("Blocked: GROQ_TEXT_MODEL is not a live-confirmed id. No call made.")
    finish(2)
if a.cap <= 0 or a.cap > 40:
    out("cap must be 1 to 40")
    finish(2)
prov = GroqProvider(live_call_cap=a.cap, max_attempts=3, env_config=cfg)
gate = CreativeGate(provider=prov, model=model, max_calls=a.cap)
out(f"live-call cap for this run: {a.cap}; attempts per call: 3")

rows, provider_errors = [], []
for cid, ad, phrases in pairs:
    js = []
    for p in phrases:
        j = gate.judge(p, ds.ads[ad], case_id=cid)
        js.append((p, classify_requirement(p)[0], j))
        if j.reason.startswith("provider error"):
            provider_errors.append((cid, ad, j.reason))
    v = "fail" if any(j.verdict == "fail" for *_, j in js) else \
        "unknown" if any(j.verdict == "unknown" for *_, j in js) else "pass"
    kw = max(keyword_coverage(p, ds.ads[ad]["ad_copy"], ds.ads[ad]["cta"]) for p in phrases)
    rows.append((cid, ad, v, kw, js))
    if len(provider_errors) and any(c == cid for c, _, _ in provider_errors):
        out(f"STOP: a live call failed 3 times for {cid} ({provider_errors[-1][2][:120]})")
        break

out("\n== Verdicts per pair (verdict | keyword coverage | per requirement: type, raw, final, quote found, reason)")
for cid, ad, v, kw, js in rows:
    out(f"   {cid} {ad}: {v} | kw {kw:.2f} | " + " ; ".join(
        f"{t}/{j.raw_verdict}->{j.verdict} quote_found={bool(j.quote) and not j.rejected} ({j.reason[:60]})"
        for p, t, j in js))
s = gate.summary()
out(f"\npairs judged: {len(rows)} of {len(pairs)}")
out(f"verdicts: {dict(Counter(v for _, _, v, _, _ in rows))}; decisions: {dict(Counter(gate_decision(v) for _, _, v, _, _ in rows))}")
out(f"live calls: {s['live_calls']} (cap {a.cap}); cache hits: {s['cache_hits']}; rejections: {s['rejections']} "
    f"(quote not found {s['quote_rejections']}); mixed passes capped: {sum(1 for *_, js in rows for *_, j in js if j.capped)}; "
    f"cap refusals: {s['cap_refusals']}; provider errors: {len(provider_errors)}")
demoted = [(c, ad) for c, ad, v, kw, _ in rows if kw >= 1.0 and v != "pass"]
out(f"demoted keyword passes (keyword coverage 1.00, model verdict not pass): {len(demoted)} {demoted}")
model_pass_low_kw = [(c, ad) for c, ad, v, kw, _ in rows if v == "pass" and kw < 1.0]
out(f"model passes with keyword coverage below 1.00: {len(model_pass_low_kw)} {model_pass_low_kw}")
VER = {(c, ad): v for c, ad, v, _, _ in rows}
VJSON.write_text(json.dumps([{"case_id": c, "ad_id": ad, "verdict": v} for (c, ad), v in VER.items()], indent=1),
                 encoding="utf-8", newline="\n")
out(f"verdicts saved: {VJSON.name}")
if len(rows) < len(pairs):
    out("STOPPED before all pairs were judged; plans not compared")
    finish(1)

out("\n== Plans with the gate (verdict map) vs gate-free")
free = {c: plan_request(r, T[c]) for c, r in allreq.items()}
gated = {c: plan_request(r, T[c], verdicts=VER) for c, r in allreq.items()}
chg = sorted([c for c in allreq if c not in sample_ids and gated[c] != free[c]], key=num)
out(f"scored plans that change: {len(chg)}")
for c in chg:
    out(f"   {c}: {free[c][0]} -> {gated[c][0]} unallocated {gated[c][1]}")
worked = ds.sample_output()


def norm(js):
    return sorted((x["ad_variant_id"], x["scope"]["scope_id"], float(x["allocation_usd"])) for x in json.loads(js))


sm = [c for c in sample_ids if norm(worked[c]["allocations_json"]) == sorted((ad, sc, float(v)) for ad, sc, v in gated[c][0])
      and abs(gated[c][1] - float(worked[c]["unallocated_budget_usd"])) < 0.01]
out(f"sample allocations (gated): {len(sm)}/{len(sample_ids)} {sorted(set(sample_ids) - set(sm), key=num)}")
finish(0 if len(sm) == len(sample_ids) else 1)
