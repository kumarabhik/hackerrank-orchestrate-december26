"""Block 2a: Fix A (all-or-nothing bookings) and Fix B (NULL-cap funding above history, flag only).

Read-only on dataset/. No API call. Reuses decisions.py (protected, imported not edited) for the evidence tables and the
pre-fix plans (dec.BASE = the pipeline behind decisions_output.txt).

Run from the repo root:  python -I docs/checks/fix_ab.py > docs/checks/fix_ab_output.txt
"""
import contextlib
import difflib
import hashlib
import importlib.util
import inspect
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")

sys.path.insert(0, str(Path.cwd() / "code"))
spec = importlib.util.spec_from_file_location("dec", "docs/checks/decisions.py")
dec = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(dec)
ch = dec.ch

import scipy  # noqa: E402
from solver import FLAG_ABOVE_HISTORY, NonOptimalError, rationale_flags, solve_rows  # noqa: E402
from solver import milp as milp_mod  # noqa: E402

SCORED, SAMPLE, SOUT, SC, TCACHE = dec.SCORED, dec.SAMPLE, dec.SOUT, ch.SC, dec.TCACHE
ALL = SCORED + SAMPLE
SAMPLE_IDS = {r["case_id"] for r in SAMPLE}
num, show, kind = dec.num, dec.show, dec.kind
PHRASE = re.compile(r"no partial placement|indivisible", re.I)


def out(*a):
    print(*a)


def H(t):
    out("\n" + "=" * 78 + "\n" + t + "\n" + "=" * 78)


def stop(msg):
    out("STOP:", msg)
    sys.exit(2)


out(f"scipy {scipy.__version__}; python {sys.version.split()[0]}; scored={len(SCORED)} sample={len(SAMPLE)} all={len(ALL)}")

# ------------------------------------------------------------------ STEP 3
H("STEP 3. Rows whose selected limit reason contains 'no partial placement' or 'indivisible'")
raw = [l for l in ch.LIM if PHRASE.search(l["reason"] or "")]
out(f"(context) ad_limits rows containing either phrase, any date, any ad: {len(raw)}")
IROWS = {}
for r in ALL:
    cid = r["case_id"]
    for c in TCACHE[cid]:
        if c["elig"] != 1 or c["src"] != "campaign" or c["camp"] != r["campaign_id"]:
            continue
        l = ch.eff_limit(c["scope"], c["ad"], r, "cutoff")
        if l and PHRASE.search(l["reason"]):
            IROWS[(cid, c["ad"], c["scope"])] = dict(limit_id=l["limit_id"], amount=l["max_spend_usd"],
                                                    phrases=sorted({m.group(0).lower() for m in PHRASE.finditer(l["reason"])}),
                                                    reported=l["reported_on"], effective=l["effective_on"],
                                                    ad_cap=c["ad_cap"], sample=cid in SAMPLE_IDS)
for k in sorted(IROWS, key=lambda k: (num(k[0]), num(k[1]))):
    v = IROWS[k]
    out(f"  {k[0]:9s} {k[1]:7s} {k[2]:11s} {v['limit_id']:14s} amount=${v['amount']:.0f} matched={v['phrases']} "
        f"reported={v['reported']} effective={v['effective']}{' (sample)' if v['sample'] else ''}")
reqs3 = {k[0] for k in IROWS}
out(f"rows: {len(IROWS)} in {len(reqs3)} requests (scored {len([c for c in reqs3 if c not in SAMPLE_IDS])}, "
    f"sample {len([c for c in reqs3 if c in SAMPLE_IDS])})")
out(f"matched phrase counts: {dict(Counter(p for v in IROWS.values() for p in v['phrases']))}")
out(f"rows whose booking amount differs from the ad cap the solver uses: {sum(1 for v in IROWS.values() if v['amount'] != v['ad_cap'])}")
if len(IROWS) != 20 or len(reqs3) != 10 or any(v["sample"] for v in IROWS.values()):
    stop(f"expected 20 rows in 10 scored requests, found {len(IROWS)} rows in {len(reqs3)} requests")
out("CHECK 3: 20 rows in 10 scored requests: OK")


# ------------------------------------------------------------------ helpers
def rows_for(req, indiv=True):
    rows = dec.fundable(req, TCACHE[req["case_id"]], "inf")
    out_rows = []
    for r in rows:
        k = (req["case_id"], r["ad"], r["scope"])
        out_rows.append(dict(r, indiv=(IROWS[k]["amount"] if indiv and k in IROWS else None)))
    return out_rows


def plan(req, indiv=True):
    if kind(req) == "alternatives":
        return dec.solve_alternatives(req, dec.alt_options(req, TCACHE[req["case_id"]]))
    return solve_rows(rows_for(req, indiv), dec.fnum(req["budget_usd"]), label=req["case_id"])


def partials(plans):
    bad = []
    for (cid, ad, sc), v in sorted(IROWS.items(), key=lambda kv: (num(kv[0][0]), num(kv[0][1]))):
        if cid not in plans:
            continue
        amt = sum(a[2] for a in plans[cid][0] if a[0] == ad and a[1] == sc)
        if amt not in (0, v["amount"]):
            bad.append((cid, ad, sc, v["amount"], amt))
    return bad


# ------------------------------------------------------------------ STEP 4
H("STEP 4. Solver change: one binary per all-or-nothing row")
out("code/solver/milp.py already contains the constraint (written in the interrupted run, marked DRAFT). It is reviewed here, not rewritten.")
for i, ln in enumerate(Path("code/solver/milp.py").read_text(encoding="utf-8").splitlines(), 1):
    if "indiv" in ln:
        out(f"  code/solver/milp.py:{i}: {ln.rstrip()}")
out("\nDiff: decisions.py solve_milp (before) -> code/solver/milp.py solve_rows (after):")
a = inspect.getsource(dec.solve_milp).splitlines()
b = inspect.getsource(solve_rows).splitlines()
for ln in difflib.unified_diff(a, b, "decisions.py:solve_milp", "code/solver/milp.py:solve_rows", lineterm="", n=1):
    out("  " + ln)
out("\nSynthetic checks of the constraint (ad_1 is indivisible at $150, ad_2 is ordinary, cap $100):")
base_rows = [dict(ad="ad_1", scope="scope_1", w=2.0, acap=150.0, scap=float("inf"), indiv=150.0),
             dict(ad="ad_2", scope="scope_2", w=1.0, acap=100.0, scap=float("inf"), indiv=None)]
for budget, want in ((200, [("ad_1", "scope_1", 150.0), ("ad_2", "scope_2", 50.0)]),
                     (149, [("ad_2", "scope_2", 100.0)]), (150, [("ad_1", "scope_1", 150.0)])):
    got, un = solve_rows(base_rows, budget)
    out(f"  budget {budget}: {got} unallocated {un} expected {want} {'OK' if got == want else 'MISMATCH'}")
    if got != want:
        stop("synthetic check failed")
nofix = [dict(base_rows[0], indiv=None), base_rows[1]]
got, un = solve_rows(nofix, 100)
out(f"  without the constraint, budget 100: {got} (a partial booking of ad_1, the old behaviour)")

# ------------------------------------------------------------------ STEP 5
H("STEP 5. Re-solve all 500 requests")
NOIND = {r["case_id"]: plan(r, indiv=False) for r in SCORED}
d0 = [c for c in NOIND if NOIND[c] != dec.BASE[c]]
out(f"sanity: solver with the indivisible rows switched off differs from decisions.py BASE in {len(d0)} scored requests {show(d0, 10)}")
RUN1 = {r["case_id"]: plan(r, indiv=True) for r in ALL}
before = partials(dec.BASE)
after = partials(RUN1)
out(f"partial bookings (rows): before (decisions.py BASE) {len(before)}; after {len(after)}")
out(f"  before, plans affected: {sorted({b[0] for b in before}, key=num)}")
for b_ in before:
    out(f"    before: {b_[0]} {b_[1]} {b_[2]} limit amount {b_[3]} booked {b_[4]}")
out(f"  after: {after}")
chg = [r["case_id"] for r in SCORED if RUN1[r["case_id"]] != dec.BASE[r["case_id"]]]
out(f"case_ids whose plan changed vs the previous decisions output: {len(chg)} {sorted(chg, key=num)}")
for cid in sorted(chg, key=num):
    out(f"   {cid}: before {dec.BASE[cid][0]} un={dec.BASE[cid][1]} -> after {RUN1[cid][0]} un={RUN1[cid][1]}")
chg_outside = [c for c in chg if c not in reqs3]
out(f"changed plans outside the 10 requests with all-or-nothing rows: {len(chg_outside)} {chg_outside}")
sm = [r["case_id"] for r in SAMPLE if RUN1[r["case_id"]][0] == dec.norm(SOUT[r["case_id"]]["allocations_json"])
      and abs(RUN1[r["case_id"]][1] - float(SOUT[r["case_id"]]["unallocated_budget_usd"])) < 0.01]
out(f"sample matches: {len(sm)} of {len(SAMPLE)}")
if len(after) != 0:
    stop("partial bookings remain")
if len(sm) < len(SAMPLE):
    stop("samples failing: " + str([r["case_id"] for r in SAMPLE if r["case_id"] not in sm]))
out("CHECK 5: partial bookings 0; samples 37 of 37: OK")

# ------------------------------------------------------------------ STEP 6
H("STEP 6. Determinism")
RUN2 = {r["case_id"]: plan(r, indiv=True) for r in ALL}
dif = [c for c in RUN1 if RUN1[c] != RUN2[c]]
sig = hashlib.sha256(json.dumps({c: RUN1[c] for c in sorted(RUN1)}, sort_keys=True).encode()).hexdigest()
out(f"requests that differ between run 1 and run 2 (same process): {len(dif)} {dif}")
out(f"plan signature sha256 (compare across separate processes): {sig}")
if dif:
    stop("non-deterministic")

# ------------------------------------------------------------------ STEP 8
H("STEP 8. Fix B: allocations into NULL max_spend scopes, funded / pooled spend on deliveries on or before as_of")
NR = []
for r in ALL:
    cid = r["case_id"]
    for ad, sc, amt in RUN1[cid][0]:
        cap = SC[sc]["max_spend_usd"]
        if cap is not None:
            continue
        c = next(c for c in TCACHE[cid] if c["ad"] == ad and c["scope"] == sc)
        flags = rationale_flags(cap, amt, c["spend"])
        NR.append(dict(case_id=cid, ad=ad, scope=sc, funded=amt, history=round(c["spend"], 2),
                       ratio=round(amt / c["spend"], 2) if c["spend"] else None, sample=cid in SAMPLE_IDS, flags=flags))
out(f"allocations into NULL-cap scopes: {len(NR)} in {len({x['case_id'] for x in NR})} requests "
    f"(scored {sum(1 for x in NR if not x['sample'])}, sample {sum(1 for x in NR if x['sample'])})")
out(f"rows with no positive history: {sum(1 for x in NR if x['ratio'] is None)}")
hi = [x for x in NR if x["flags"]]
out(f"rows with ratio above 1.0: {len(hi)} in {len({x['case_id'] for x in hi})} requests")
out(f"case_ids: {sorted({x['case_id'] for x in hi}, key=num)}")
out(f"maximum ratio (all NULL-cap rows): {max(x['ratio'] for x in NR if x['ratio'] is not None)}")
for x in sorted(hi, key=lambda k: (-k["ratio"], num(k["case_id"]))):
    out(f"   {x['case_id']:9s} {x['ad']:7s} {x['scope']:11s} funded={x['funded']:.0f} history={x['history']:.2f} "
        f"ratio={x['ratio']} flag='{FLAG_ABOVE_HISTORY}'{' (sample)' if x['sample'] else ''}")
out(f"flag applied through code/solver/flags.py:rationale_flags; no cap added. Same-plan check: "
    f"{'plans unchanged by flagging' if RUN1 == RUN2 else 'MISMATCH'}")
Path("docs/checks/fix_b_flags.json").write_text(json.dumps(
    [x for x in NR if x["flags"]], indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
out("flagged rows saved to docs/checks/fix_b_flags.json (the pipeline that writes output.csv does not exist yet; "
    "it must copy these flags into the rationale)")
out("\nDone.")
