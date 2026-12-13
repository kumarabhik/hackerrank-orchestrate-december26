"""Fixes 1-3 for DECISIONS_v2.md (output: docs/checks/fixes_v2_output.txt).

Fix 1  all-or-nothing bookings in the MILP (code/solver)
Fix 2  creative gate v2: LLM text judgments with verbatim-quote check (code/gate)
Fix 3  NULL-cap allocations funded above observed historical spend (flag only, no cap)

Read-only on dataset/ (SQLite via mode=ro URIs inside challenge.py). Reuses finalise.py -> decisions.py -> challenge.py.
Calls Groq only when GROQ_API_KEY is set (max 40 live calls). Never prints a key.
Run from the repo root:  python -I docs/checks/fixes_v2.py > docs/checks/fixes_v2_output.txt
"""
import contextlib, importlib.util, io, math, os, sys
from collections import Counter
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / "code"))
spec = importlib.util.spec_from_file_location("fin", "docs/checks/finalise.py")
fin = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(fin)
dec, ch = fin.dec, fin.ch

from solver import NonOptimalError, solve_rows  # noqa: E402
from gate import CreativeGate, classify_requirement, gate_decision, keyword_coverage, validate  # noqa: E402

SCORED, SAMPLE, SOUT, ADS, SC, TCACHE = dec.SCORED, dec.SAMPLE, dec.SOUT, ch.ADS, ch.SC, dec.TCACHE
ALL, REQ_BY, SAMPLE_IDS, num, show, kind = fin.ALL, fin.REQ_BY, fin.SAMPLE_IDS, dec.num, dec.show, dec.kind
INDIV = fin.INDIV
STATUS = Counter()


def out(*a):
    print(*a)


def H(t):
    out("\n" + "=" * 78 + "\n" + t + "\n" + "=" * 78)


def status_log(code, msg):
    STATUS[(code, msg.split(".")[0][:60])] += 1


def indiv_limit(req, ad, scope):
    l = ch.eff_limit(scope, ad, req, "cutoff")
    if l and INDIV.search(l["reason"]):
        return l
    return None


def rows_for(req, indiv=True, verdicts=None):
    rows = dec.fundable(req, TCACHE[req["case_id"]], "inf")
    keep = []
    for r in rows:
        l = indiv_limit(req, r["ad"], r["scope"]) if indiv else None
        r = dict(r, indiv=l["max_spend_usd"] if l else None)
        if verdicts is not None and verdicts.get((req["case_id"], r["ad"]), "pass") != "pass":
            continue
        keep.append(r)
    return keep


def plan(req, indiv=True, verdicts=None):
    if kind(req) == "alternatives":
        return dec.solve_alternatives(req, dec.alt_options(req, TCACHE[req["case_id"]]))
    return solve_rows(rows_for(req, indiv, verdicts), dec.fnum(req["budget_usd"]), label=req["case_id"],
                      status_log=status_log)


def sample_ok(r, p):
    s = SOUT[r["case_id"]]
    return p[0] == dec.norm(s["allocations_json"]) and abs(p[1] - float(s["unallocated_budget_usd"])) < 0.01


def partial_rows(plans):
    bad = []
    for r in ALL:
        cid = r["case_id"]
        if cid not in plans:
            continue
        for c in TCACHE[cid]:
            if c["elig"] != 1 or c["src"] != "campaign":
                continue
            l = indiv_limit(r, c["ad"], c["scope"])
            if not l:
                continue
            amt = sum(a[2] for a in plans[cid][0] if a[0] == c["ad"] and a[1] == c["scope"])
            if amt not in (0, l["max_spend_usd"]):
                bad.append((cid, c["ad"], c["scope"], l["limit_id"], l["max_spend_usd"], amt))
    return bad


# ================================================================== sanity: new solver module == old solver
H("0. code/solver reproduces the decisions.py MILP when indivisible rows are off")
NOIND = {r["case_id"]: plan(r, indiv=False) for r in SCORED}
diff0 = [c for c in NOIND if NOIND[c] != dec.BASE[c]]
out(f"scored plans differing from decisions.py BASE (pipeline behind decisions_output.txt): {len(diff0)} {show(diff0, 20)}")

# ================================================================== FIX 1
H("1a. Rows whose date-selected limit reason says 'no partial placement' or 'indivisible'")
IROWS = []
for r in ALL:
    for c in TCACHE[r["case_id"]]:
        if c["elig"] != 1 or c["src"] != "campaign":
            continue
        l = indiv_limit(r, c["ad"], c["scope"])
        if l:
            IROWS.append((r["case_id"], c["ad"], c["scope"], l["limit_id"], l["max_spend_usd"], INDIV.search(l["reason"]).group(0),
                          c["ad_cap"]))
for x in sorted(IROWS, key=lambda k: (num(k[0]), num(k[1]))):
    out(f"  {x[0]:9s} {x[1]:7s} {x[2]:11s} {x[3]:14s} booking=${x[4]:.0f} ad_cap_in_table={x[6]} matched='{x[5]}'"
        f"{'  (sample)' if x[0] in SAMPLE_IDS else ''}")
ireq = {x[0] for x in IROWS}
out(f"rows: {len(IROWS)} in {len(ireq)} requests (scored {len([c for c in ireq if c not in SAMPLE_IDS])}, sample {len([c for c in ireq if c in SAMPLE_IDS])})")
out(f"matched phrases: {dict(Counter(x[5].lower() for x in IROWS))}")
out(f"rows where booking amount != ad cap used by the solver: {sum(1 for x in IROWS if x[4] != x[6])}")
ex = ch.eff_limit(IROWS[0][2], IROWS[0][1], REQ_BY[IROWS[0][0]], "cutoff")
out(f"example reason ({ex['limit_id']}): {ex['reason']}")

H("1c. Re-solve all 500 with all-or-nothing rows (ungated, as in decisions_output.txt)")
F1 = {r["case_id"]: plan(r, indiv=True) for r in ALL}
before = partial_rows({c: dec.BASE[c] for c in dec.BASE})
after = partial_rows(F1)
out(f"plans booking a partial amount of an indivisible row: before (decisions.py BASE) {len(before)}; after {len(after)}")
chg1 = [r["case_id"] for r in SCORED if F1[r["case_id"]] != dec.BASE[r["case_id"]]]
out(f"scored plans changed vs decisions.py BASE: {len(chg1)} {show(chg1, 30)}")
for cid in sorted(chg1, key=num):
    out(f"   {cid}: before {dec.BASE[cid][0]} un={dec.BASE[cid][1]} -> after {F1[cid][0]} un={F1[cid][1]}")
sm1 = [r["case_id"] for r in SAMPLE if sample_ok(r, F1[r["case_id"]])]
out(f"samples matching sample_output.csv: {len(sm1)}/37")

# ================================================================== FIX 2
H("2. Creative gate v2 (LLM text judgment; keyword coverage only orders candidates)")
gate = CreativeGate.from_environment(max_calls=40)
out(f"gate model: {'configured' if gate.provider else 'none'}; skip reason: {gate.skip_reason or '-'}")
if gate.provider is None:
    out(f"2b skipped: {gate.skip_reason}. Every text and mixed pair is marked unknown; visual-only pairs are unknown by rule.")
PAIRS = []
for cid in sorted(fin.REQS, key=num):
    req = REQ_BY[cid]
    ads = fin.case_ads(req)
    phrases = [p for _, p in fin.REQS[cid]]
    ads = sorted(ads, key=lambda a: -max(keyword_coverage(p, ADS[a]["ad_copy"], ADS[a]["cta"]) for p in phrases))  # order only
    for ad_id in ads:
        js = [(p, classify_requirement(p)[0], gate.judge(p, ADS[ad_id], case_id=cid)) for p in phrases]
        v = "fail" if any(j.verdict == "fail" for _, _, j in js) else "unknown" if any(j.verdict == "unknown" for _, _, j in js) else "pass"
        PAIRS.append((cid, ad_id, v, js))
VER2 = {(c, a): v for c, a, v, _ in PAIRS}
out(f"requirements reused: {sum(len(v) for v in fin.REQS.values())} in {len(fin.REQS)} requests; (request, ad) pairs: {len(PAIRS)}")
for cid, ad_id, v, js in sorted(PAIRS, key=lambda x: (num(x[0]), num(x[1]))):
    for p, t, j in js:
        kw = keyword_coverage(p, ADS[ad_id]["ad_copy"], ADS[ad_id]["cta"])
        out(f"  {cid:9s} {ad_id:7s} {v:7s} [{t}] req=\"{p}\" quote=\"{j.quote}\" | {j.reason} | keyword_cov={kw:.2f} "
            f"(order only) | old keyword verdict={fin.VERD.get((cid, ad_id))} | gate={gate_decision(v)}")
tot = Counter(v for _, _, v, _ in PAIRS)
out(f"verdict totals: pass={tot['pass']} fail={tot['fail']} unknown={tot['unknown']}")
out(f"requirement types: {dict(Counter(classify_requirement(p)[0] for v in fin.REQS.values() for _, p in v))}")
out(f"Groq live calls used: {gate.calls} (cap {gate.max_calls}); cache hits: "
    f"{sum(1 for _, _, _, js in PAIRS for _, _, j in js if j.cache_hit)}; quote rejections: {gate.rejections}; "
    f"mixed passes capped to unknown: {sum(1 for _, _, _, js in PAIRS for _, _, j in js if j.capped)}")
demoted = [(c, a) for c, a, v, _ in PAIRS if fin.VERD.get((c, a)) == "pass" and v != "pass"]
out(f"keyword-only passes demoted: {len(demoted)} {demoted}")
kwfail = [(c, a) for c, a, v, _ in PAIRS if fin.VERD.get((c, a)) == "fail" and v != "fail"]
out(f"keyword-only fails no longer fail (keywords cannot decide): {len(kwfail)} {kwfail}")
out("review list (unknown -> excluded from funding, listed in the rationale):")
for cid in sorted(fin.REQS, key=num):
    u = [a for c, a, v, _ in PAIRS if c == cid and v == "unknown"]
    if u:
        out(f"   {cid}: {u}")

H("2. Offline self-test of the reply validation rules (fake replies, no API call)")
a = ADS["ad_47"]
words = (a["ad_copy"] or "").split()
verbatim = " ".join(words[:4])
cases = [
    ("text pass, verbatim quote", '{"verdict":"pass","quote":"%s"}' % verbatim, "text", "pass"),
    ("text pass, paraphrased quote", '{"verdict":"pass","quote":"%s"}' % verbatim.upper(), "text", "unknown"),
    ("text fail, empty quote", '{"verdict":"fail","quote":""}', "text", "unknown"),
    ("mixed pass, verbatim quote", '{"verdict":"pass","quote":"%s"}' % verbatim, "mixed", "unknown"),
    ("mixed fail, verbatim quote", '{"verdict":"fail","quote":"%s"}' % verbatim, "mixed", "fail"),
    ("not JSON", "PASS", "text", "unknown"),
]
ok = 0
for name, reply, t, want in cases:
    j = validate(reply, t, a["ad_copy"], a["cta"])
    ok += j.verdict == want
    out(f"  {name:32s} -> {j.verdict:7s} rejected={j.rejected} capped={j.capped} expected={want} {'OK' if j.verdict == want else 'MISMATCH'}")
out(f"self-test: {ok}/{len(cases)} as expected")

H("2h. Full pipeline: indivisible rows + gate v2, then tie rule")
FULL = {r["case_id"]: plan(r, indiv=True, verdicts=VER2) for r in ALL}
PREV_IND = {r["case_id"]: plan(r, indiv=True, verdicts=fin.VERD) for r in SCORED}
smf = [r["case_id"] for r in SAMPLE if sample_ok(r, FULL[r["case_id"]])]
out(f"samples matching sample_output.csv: {len(smf)}/37")
chg_gate = [r["case_id"] for r in SCORED if FULL[r["case_id"]] != PREV_IND[r["case_id"]]]
out(f"scored plans changed vs previous (keyword) gate, both with all-or-nothing rows: {len(chg_gate)} {show(chg_gate, 30)}")
for cid in sorted(chg_gate, key=num):
    out(f"   {cid}: previous gate {PREV_IND[cid][0]} -> gate v2 {FULL[cid][0]}")
chg_fin = [r["case_id"] for r in SCORED if FULL[r["case_id"]] != fin.GAT[r["case_id"]]]
out(f"scored plans changed vs finalise.py gated plans (keyword gate, no all-or-nothing): {len(chg_fin)}")
nof = [r["case_id"] for r in SCORED if not FULL[r["case_id"]][0]]
nof_g = [c for c in nof if c in fin.REQS]
out(f"scored requests with no allocation: {len(nof)} total; of which gated requirement requests: {len(nof_g)} {show(nof_g, 30)}")
out(f"scored requests with no allocation for other reasons: {len(nof) - len(nof_g)} {show([c for c in nof if c not in fin.REQS], 30)}")
chg_vs_base = [r["case_id"] for r in SCORED if FULL[r["case_id"]] != dec.BASE[r["case_id"]]]
out(f"scored plans changed vs decisions.py BASE (all fixes together): {len(chg_vs_base)}")

# invariants on the full plans
viol = Counter()
for r in SCORED:
    cid = r["case_id"]
    alloc, un = FULL[cid]
    if abs(sum(a[2] for a in alloc) + un - dec.fnum(r["budget_usd"])) > 0.005:
        viol["budget"] += 1
    if any(a[2] != int(a[2]) for a in alloc):
        viol["integer"] += 1
    if kind(r) == "alternatives":
        continue
    rows = {(x["ad"], x["scope"]): x for x in rows_for(r, True, VER2)}
    for a in alloc:
        x = rows.get((a[0], a[1]))
        if x is None:
            viol["not_fundable_or_gated_out"] += 1
            continue
        if a[2] > x["acap"] + 1e-9:
            viol["ad_cap"] += 1
        if x["indiv"] is not None and a[2] != x["indiv"]:
            viol["partial_indivisible"] += 1
    for s in {a[1] for a in alloc}:
        cap = SC[s]["max_spend_usd"]
        if cap is not None and sum(a[2] for a in alloc if a[1] == s) > cap + 1e-9:
            viol["scope_cap"] += 1
out(f"invariant violations on 500 full plans: {sum(viol.values())} {dict(viol)}")
out(f"partial indivisible bookings in full plans: {len(partial_rows(FULL))}")

# ================================================================== FIX 3
H("3. NULL-cap allocations: funded amount / historical pooled spend of the (ad, scope) pair")


def above_history(plans):
    rows = []
    for r in SCORED:
        cid = r["case_id"]
        for ad, sc, amt in plans[cid][0]:
            if SC[sc]["max_spend_usd"] is not None:
                continue
            c = next(c for c in TCACHE[cid] if c["ad"] == ad and c["scope"] == sc)
            rows.append((cid, ad, sc, amt, c["spend"], round(amt / c["spend"], 2)))
    return rows


NR = above_history(FULL)
hi = [x for x in NR if x[5] > 1.0]
out(f"NULL-cap allocations in full plans: {len(NR)} in {len({x[0] for x in NR})} requests")
out(f"ratio > 1.0: {len(hi)} allocations in {len({x[0] for x in hi})} requests; max ratio: {max(x[5] for x in NR) if NR else None}")
out(f"   case_ids: {sorted({x[0] for x in hi}, key=num)}")
for x in sorted(hi, key=lambda k: (-k[5], num(k[0]))):
    out(f"   {x[0]:9s} {x[1]:7s} {x[2]:11s} funded={x[3]:.0f} historical_spend={x[4]:.2f} ratio={x[5]} "
        f"rationale_flag='funded above observed historical spend'")
NRb = above_history(dec.BASE)
out(f"(reference) same measure on decisions.py BASE plans: {len(NRb)} NULL-cap allocations; ratio>1.0: "
    f"{sum(1 for x in NRb if x[5] > 1.0)}; max ratio {max(x[5] for x in NRb)}")

H("MILP statuses (code/solver raises on anything but 0)")
out(dict(STATUS))
out("\nDone.")
