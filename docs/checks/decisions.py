"""Decision impact analysis for docs/DECISIONS.md (output: docs/checks/decisions_output.txt).

Read-only. Reuses the evidence-table code in docs/checks/challenge.py (which opens SQLite with mode=ro URIs).
Derives everything from dataset/ and the request rows; no answer constants.
Exact solver: scipy.optimize.milp (HiGHS MILP), because PuLP and OR-Tools are not installed on this host.
Run from repo root:  py -I docs/checks/decisions.py > docs/checks/decisions_output.txt
"""
import contextlib, importlib.util, io, math, re, sys
from collections import Counter, defaultdict

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")

spec = importlib.util.spec_from_file_location("ch", "docs/checks/challenge.py")
ch = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(ch)
SCORED, SAMPLE, SOUT, LIM, ABT, SC, SC_BY_CASE, D_BY_SC = ch.SCORED, ch.SAMPLE, ch.SOUT, ch.LIM, ch.ABT, ch.SC, ch.SC_BY_CASE, ch.D_BY_SC
fnum, eff_limit, candidates, norm = ch.fnum, ch.eff_limit, ch.candidates, ch.norm
INF = float("inf")
SAMPLE_IDS = {r["case_id"] for r in SAMPLE}


def out(*a):
    print(*a)


def H(t):
    out("\n" + "=" * 78 + "\n" + t + "\n" + "=" * 78)


def num(idv):
    return int(re.search(r"(\d+)$", idv).group(1))


def show(ids, k=5):
    return sorted(ids, key=num)[:k]


# ------------------------------------------------------------------ request typing
ALT_RE = re.compile(r"full-budget alternatives", re.I)
BOOK_RE = re.compile(r"full \$(\d+(?:\.\d+)?) booking", re.I)
CONTRIB_RE = re.compile(r"[Cc]ontribution (?:is )?\$(\d+(?:\.\d+)?)")
TEXTVAL_RE = re.compile(r"\$(\d+(?:\.\d+)?) per qualifying unit for (ad_\d+) and \$(\d+(?:\.\d+)?) for (ad_\d+)")
TEXTEFF_RE = re.compile(r"published and effective on (\d{4}-\d{2}-\d{2})")


def kind(req):
    if req["objective"] == "net_value" and not req["outcome_value_usd"] and ALT_RE.search(req["question"]):
        return "alternatives"
    if req["objective"] == "net_value" and not req["outcome_value_usd"] and TEXTVAL_RE.search(req["question"]):
        return "text_values"
    return "standard"


def text_values(req):
    m = TEXTVAL_RE.search(req["question"])
    e = TEXTEFF_RE.search(req["question"])
    vals = {m.group(2): float(m.group(1)), m.group(4): float(m.group(3))}
    return vals, (e.group(1) if e else None)


def fundable(req, T, null_cap="inf"):
    """Rows the plan may fund, with a per-dollar weight. Same gates as DESIGN §6 / challenge.plan."""
    rows = []
    tv, tv_eff = text_values(req) if kind(req) == "text_values" else ({}, None)
    for c in T:
        if not (c["elig"] == 1 and c["src"] == "campaign" and c["camp"] == req["campaign_id"] and c["meets"] is True):
            continue
        if c["ps"] != "confirmed" or c["spend"] <= 0:
            continue
        if kind(req) == "text_values":
            if c["ad"] not in tv or (tv_eff and tv_eff > req["as_of"]):
                continue
            w = (c["outs"] * tv[c["ad"]] - c["spend"]) / c["spend"]
        elif req["objective"] == "net_value":
            if c["net"] is None:
                continue
            w = c["net"] / c["spend"]
        else:
            if not c["outs"]:
                continue
            w = c["outs"] / c["spend"]
        if c["scope_cap"] is None:
            scap = INF if null_cap == "inf" else 0.0
        else:
            scap = c["scope_cap"]
        rows.append(dict(c, w=w, scap=scap, acap=c["ad_cap"] if c["ad_cap"] is not None else INF))
    return rows


def tie_key(r):
    return (-round(r["w"], 12), num(r["ad"]), num(r["scope"]))


def greedy(req, rows, reverse_ties=False, trace=None):
    budget = fnum(req["budget_usd"])
    key = (lambda r: (-round(r["w"], 12), -num(r["ad"]), -num(r["scope"]))) if reverse_ties else tie_key
    left, room, alloc = budget, {}, []
    for r in sorted(rows, key=key):
        room.setdefault(r["scope"], r["scap"])
        amt = min(r["acap"], room[r["scope"]], left)
        if amt > 0:
            if trace is not None:
                trace.append((r, amt, left))
            alloc.append((r["ad"], r["scope"], round(amt, 2)))
            left -= amt
            room[r["scope"]] -= amt
    return sorted(alloc), round(left, 2)


def solve_milp(req, rows):
    """max sum w_i x_i ; x_i integer dollars; x_i <= ub_i * y_i (y binary funding flag);
    sum over scope x <= stated scope cap; sum x <= budget. Ties: second solve maximises D3 preference
    subject to staying at the optimum."""
    budget = fnum(req["budget_usd"])
    n = len(rows)
    if n == 0:
        return [], round(budget, 2)
    ub = [min(r["acap"], r["scap"], budget) for r in rows]
    nv = 2 * n
    A, lo, hi = [], [], []
    for i in range(n):                      # x_i - ub_i y_i <= 0
        a = np.zeros(nv); a[i] = 1; a[n + i] = -ub[i]; A.append(a); lo.append(-np.inf); hi.append(0)
    a = np.zeros(nv); a[:n] = 1; A.append(a); lo.append(-np.inf); hi.append(budget)
    by_scope = defaultdict(list)
    for i, r in enumerate(rows):
        by_scope[r["scope"]].append(i)
    for s, idx in by_scope.items():
        cap = rows[idx[0]]["scap"]
        if cap != INF:
            a = np.zeros(nv); a[idx] = 1; A.append(a); lo.append(-np.inf); hi.append(cap)
    w = np.array([r["w"] for r in rows])
    integ = np.ones(nv)
    bnds = Bounds(np.zeros(nv), np.array(ub + [1] * n, dtype=float))
    c1 = np.concatenate([-w, np.zeros(n)])
    res = milp(c1, constraints=LinearConstraint(np.array(A), lo, hi), integrality=integ, bounds=bnds)
    if not res.success:
        raise RuntimeError(f"MILP failed {req['case_id']}: {res.message}")
    z = -res.fun
    order = sorted(range(n), key=lambda i: tie_key(rows[i]))
    pref = np.zeros(n)
    for rank, i in enumerate(order):
        pref[i] = n - rank
    a = np.concatenate([w, np.zeros(n)])
    A2 = A + [a]; lo2 = lo + [z - 1e-7 * max(1.0, abs(z))]; hi2 = hi + [np.inf]
    res2 = milp(np.concatenate([-pref, np.zeros(n)]), constraints=LinearConstraint(np.array(A2), lo2, hi2),
                integrality=integ, bounds=bnds)
    x = (res2 if res2.success else res).x[:n]
    alloc = sorted((rows[i]["ad"], rows[i]["scope"], float(round(x[i]))) for i in range(n) if round(x[i]) > 0)
    return alloc, round(budget - sum(a[2] for a in alloc), 2)


# ------------------------------------------------------------------ D2: full-budget alternatives
def alt_options(req, T, incentive_mode="per_order"):
    inc = fnum(req["incentive_cost_usd"]) or 0.0
    opts = []
    for c in T:
        if not (c["elig"] == 1 and c["src"] == "campaign" and c["camp"] == req["campaign_id"]):
            continue
        l = eff_limit(c["scope"], c["ad"], req, "cutoff")
        if not l:
            continue
        mb, mc = BOOK_RE.search(l["reason"]), CONTRIB_RE.search(l["reason"])
        if not (mb and mc):
            continue
        price, contrib = float(mb.group(1)), float(mc.group(1))
        proj = math.floor(price * c["outs"] / c["spend"]) if c["ps"] == "confirmed" and c["spend"] > 0 else None
        if proj is None:
            net = None
        elif incentive_mode == "per_order":
            net = proj * contrib - proj * inc - price
        else:
            net = proj * contrib - inc - price
        opts.append(dict(ad=c["ad"], scope=c["scope"], limit_id=l["limit_id"], price=price, contrib=contrib, proj=proj,
                         net=None if net is None else round(net, 2), rate=c["rate"], ss=c["ss"], meets=c["meets"],
                         outs=c["outs"], spend=c["spend"]))
    return opts


def solve_alternatives(req, opts):
    """Exact 0/1 choice: y_i binary, sum y <= 1, price_i * y_i <= budget, y_i = 0 unless net_i > 0 and secondary passes."""
    budget = fnum(req["budget_usd"])
    ok = [o for o in opts if o["net"] is not None and o["net"] > 0 and o["meets"] is True and o["price"] <= budget]
    if not ok:
        return [], round(budget, 2)
    n = len(ok)
    c = -np.array([o["net"] for o in ok])
    cons = [LinearConstraint(np.ones((1, n)), -np.inf, 1),
            LinearConstraint(np.array([[o["price"] for o in ok]]), -np.inf, budget)]
    res = milp(c, constraints=cons, integrality=np.ones(n), bounds=Bounds(np.zeros(n), np.ones(n)))
    pick = [ok[i] for i in range(n) if round(res.x[i]) == 1]
    alloc = sorted((o["ad"], o["scope"], o["price"]) for o in pick)
    return alloc, round(budget - sum(a[2] for a in alloc), 2)


def final_plan(req, null_cap="inf", solver="milp", incentive_mode="per_order", T=None):
    T = T if T is not None else candidates(req)
    if kind(req) == "alternatives":
        return solve_alternatives(req, alt_options(req, T, incentive_mode))
    rows = fundable(req, T, null_cap)
    return solve_milp(req, rows) if solver == "milp" else greedy(req, rows)


TCACHE = {r["case_id"]: candidates(r) for r in SCORED + SAMPLE}
BASE = {r["case_id"]: final_plan(r, T=TCACHE[r["case_id"]]) for r in SCORED}

H("Request typing (scored)")
kinds = Counter(kind(r) for r in SCORED)
out(dict(kinds))
out("alternatives:", show([r["case_id"] for r in SCORED if kind(r) == "alternatives"], 20))
out("text_values:", show([r["case_id"] for r in SCORED if kind(r) == "text_values"], 20))
out("sample requests typed non-standard:", [r["case_id"] for r in SAMPLE if kind(r) != "standard"])

# ================================================================== D1
H("D1. NULL scope cap: chosen = no stated cap (unbounded), alternative = $0")
ch1 = [r["case_id"] for r in SCORED if final_plan(r, null_cap="zero", T=TCACHE[r["case_id"]]) != BASE[r["case_id"]]]
out(f"plans changed (MILP pipeline): {len(ch1)}; examples: {show(ch1)}")
ch1g = [r["case_id"] for r in SCORED if kind(r) != "alternatives" and
        greedy(r, fundable(r, TCACHE[r["case_id"]], "zero")) != greedy(r, fundable(r, TCACHE[r["case_id"]], "inf"))]
out(f"plans changed (greedy cross-check): {len(ch1g)}")
null_allocs, big_rem, big_bud = [], [], []
for r in SCORED:
    if kind(r) == "alternatives":
        continue
    tr = []
    greedy(r, fundable(r, TCACHE[r["case_id"]]), trace=tr)
    for row, amt, left in tr:
        if SC[row["scope"]]["max_spend_usd"] is None:
            null_allocs.append(r["case_id"])
            if amt >= 0.5 * left:
                big_rem.append(r["case_id"])
            if amt >= 0.5 * fnum(r["budget_usd"]):
                big_bud.append(r["case_id"])
milp_null = sum(1 for r in SCORED for a in BASE[r["case_id"]][0] if SC[a[1]]["max_spend_usd"] is None)
out(f"NULL-cap allocations: greedy trace {len(null_allocs)} in {len(set(null_allocs))} requests; MILP plans {milp_null}")
out(f"NULL-cap allocations taking >=50% of the REMAINING budget at their turn: {len(big_rem)} in {len(set(big_rem))} requests")
out("   case_ids:", show(set(big_rem), 200))
out(f"NULL-cap allocations taking >=50% of the TOTAL budget: {len(big_bud)} in {len(set(big_bud))} requests")

# ================================================================== D2
H("D2. Full-budget alternatives: chosen = literal per-order incentive; alternative = incentive once per plan")
alt_reqs = [r for r in SCORED + SAMPLE if kind(r) == "alternatives"]
amb = []
for r in alt_reqs:
    q = r["question"]
    flags = dict(per_order_incentive=bool(re.search(r"per-order incentive", q, re.I)),
                 round_down=bool(re.search(r"rounding down", q, re.I)),
                 at_most_one=bool(re.search(r"at most one", q, re.I)),
                 subtract_price=bool(re.search(r"subtract the reservation price", q, re.I)))
    if not all(flags.values()):
        amb.append(r["case_id"])
    out(f"{r['case_id']} {r['campaign_id']} budget={r['budget_usd']} incentive={r['incentive_cost_usd']} flags={flags}")
out(f"ambiguous requests (missing any of the four literal instructions): {len(amb)} {amb}")
for cid in amb:
    out("  QUESTION", cid, next(r for r in alt_reqs if r["case_id"] == cid)["question"])
out("samples with incentive_cost_usd or 'full-budget alternatives':",
    [r["case_id"] for r in SAMPLE if r["incentive_cost_usd"] or ALT_RE.search(r["question"])])
ch2 = []
for r in alt_reqs:
    T = TCACHE[r["case_id"]]
    o1, o2 = alt_options(r, T, "per_order"), alt_options(r, T, "once")
    p1, p2 = solve_alternatives(r, o1), solve_alternatives(r, o2)
    for a, b in zip(o1, o2):
        out(f"   {r['case_id']} {a['ad']} {a['scope']} {a['limit_id']} price={a['price']} contrib={a['contrib']} outs={a['outs']} "
            f"spend={a['spend']} proj=floor({a['price']}*{a['outs']}/{a['spend']})={a['proj']} sec={a['rate']} {a['ss']} meets={a['meets']} "
            f"net_per_order={a['net']} net_once={b['net']}")
    out(f"   -> chosen plan {p1} | alternative plan {p2}")
    if p1 != p2:
        ch2.append(r["case_id"])
out(f"plans changed under the alternative: {len(ch2)} {ch2}")
out("alternative-requests funded under chosen rule:", sum(1 for r in alt_reqs if solve_alternatives(r, alt_options(r, TCACHE[r['case_id']]))[0]),
    "of", len(alt_reqs))
H("D2b. Other requests whose limit reasons carry contribution terms (not alternatives)")
for r in SCORED:
    if kind(r) == "alternatives":
        continue
    for s in SC_BY_CASE[r["case_id"]]:
        for l in LIM:
            if l["scope_id"] == s["scope_id"] and re.search(r"contribution", l["reason"], re.I):
                out(f"  {r['case_id']} outcome_value_usd={r['outcome_value_usd']} {l['limit_id']} eff={l['effective_on']} as_of={r['as_of']}: {l['reason'][:170]}")

# ================================================================== D3
H("D3. Ties: chosen = efficiency desc, ad_id asc, scope_id asc (numeric suffix); alternative = creative model picks")
gate_q = re.compile(r"requires the shipped creative|must (show|use|keep)|keep visible|approval requires", re.I)
gate_l = re.compile(r"only if|requires|visible|legible|labeled|labelled|on screen", re.I)
tie_req, tie_funded, tie_creative, tie_matters, tie_matters_creative = [], [], [], [], []
for r in SCORED:
    if kind(r) == "alternatives":
        continue
    rows = fundable(r, TCACHE[r["case_id"]])
    groups = defaultdict(list)
    for x in rows:
        groups[round(x["w"], 12)].append(x)
    ties = [g for g in groups.values() if len(g) > 1]
    if not ties:
        continue
    tie_req.append(r["case_id"])
    funded = {(a[0], a[1]) for a in BASE[r["case_id"]][0]}
    if any((x["ad"], x["scope"]) in funded for g in ties for x in g):
        tie_funded.append(r["case_id"])
    creative = bool(gate_q.search(r["question"])) or any(
        gate_l.search(l["reason"]) for g in ties for x in g for l in LIM if l["scope_id"] == x["scope"] and l["ad_id"] == x["ad"])
    if creative:
        tie_creative.append(r["case_id"])
    if greedy(r, rows) != greedy(r, rows, reverse_ties=True):
        tie_matters.append(r["case_id"])
        if creative:
            tie_matters_creative.append(r["case_id"])
out(f"scored requests with >=1 exact tie among fundable candidates: {len(tie_req)}; examples {show(tie_req)}")
out(f"   ... where a tied candidate is funded: {len(tie_funded)}")
out(f"   ... whose tie involves a creative requirement (question gate or limit-reason condition): {len(tie_creative)}")
out(f"plans that change if the tie is resolved the other way (upper bound for 'creative model picks'): {len(tie_matters)}; examples {show(tie_matters)}")
out(f"   ... of which involve a creative requirement: {len(tie_matters_creative)}")
stable = [r["case_id"] for r in SCORED if kind(r) != "alternatives" and
          greedy(r, fundable(r, TCACHE[r["case_id"]])) != tuple(map(lambda v: v, ch.plan(r, T=TCACHE[r["case_id"]])))
          and sorted(ch.plan(r, T=TCACHE[r["case_id"]])[0]) != greedy(r, fundable(r, TCACHE[r["case_id"]]))[0]]
out(f"(info) plans that differ between D3 tie order and challenge.py's rowid order: {len(stable)} {show(stable)}")
ADS = ch.ADS
for cid in show(tie_matters_creative, 3):
    r = next(x for x in SCORED if x["case_id"] == cid)
    rows = fundable(r, TCACHE[cid]); g = defaultdict(list)
    for x in rows: g[round(x["w"], 12)].append(x)
    for grp in g.values():
        if len(grp) > 1:
            for x in grp:
                out(f"  tied {cid} {x['ad']} {x['scope']} copy: {(ADS[x['ad']]['ad_copy'] or '')[:160]} | media: {(ADS[x['ad']]['media_path'] or '-')[:70]}")
    out(f"  D3 pick {cid}: {BASE[cid][0]}")
for cid in show(tie_matters_creative, 2):
    r = next(x for x in SCORED if x["case_id"] == cid)
    out(f"  example {cid}: Q: {r['question'][:260]}")
    for x in fundable(r, TCACHE[cid]):
        for l in LIM:
            if l["scope_id"] == x["scope"] and l["ad_id"] == x["ad"]:
                out(f"     {x['ad']} {x['scope']} w={round(x['w'],4)} {l['limit_id']}: {l['reason'][:230]}")

# ================================================================== D4
H("D4. A/B assignment_method: distinct values (full text) with counts")
vals = Counter(r["assignment_method"] for r in ABT)
for v, k in sorted(vals.items(), key=lambda x: (-x[1], x[0])):
    out(f"  {k:3d} | {v}")
def tokens(t):
    return set(re.findall(r"[a-z]+", t.lower()))
cls_row = Counter()
comp_cls = defaultdict(set)
for r in ABT:
    tk = tokens(r["assignment_method"])
    c = "random-token" if ({"random", "randomized", "randomised", "randomly", "randomization", "randomisation"} & tk) else "no-random-token"
    cls_row[c] += 1
    comp_cls[r["comparison_id"]].add(c)
out("random-like tokens present:", dict(Counter(w for r in ABT for w in re.findall(r"[a-z]*random[a-z]*", r["assignment_method"].lower()))))
out("rows with a token in {random, randomized, randomised, randomly} only:",
    sum(1 for r in ABT if {"random", "randomized", "randomised", "randomly"} & tokens(r["assignment_method"])))
out("rows by exact-token class (token set includes randomization):", dict(cls_row))
nr_rows = [r for r in ABT if not ({"random", "randomized", "randomised", "randomly", "randomization", "randomisation"} & tokens(r["assignment_method"]))]
issue = {"roster preassignment / reconciliation": r"roster|preassigned", "audience expansion / pool contamination": r"expansion|replenish|pool",
         "late returns adjustment": r"returns team|added .* returns", "session/browser keying": r"keys? completion|browser session"}
for k, pat in issue.items():
    out(f"   no-random-token rows mentioning {k}: {sum(1 for r in nr_rows if re.search(pat, r['assignment_method'], re.I))}")
aff = [c for c, v in comp_cls.items() if "no-random-token" in v]
mixed = [c for c, v in comp_cls.items() if len(v) > 1]
out(f"comparisons with any no-random-token row: {len(aff)} {show(aff, 20)}; mixed-class comparisons: {len(mixed)}")
out("rows in affected comparisons:", sum(1 for r in ABT if r["comparison_id"] in aff))
out("distinct held_fixed texts in affected comparisons (first 3):")
for t in list(dict.fromkeys(r["held_fixed"] for r in ABT if r["comparison_id"] in aff))[:3]:
    out("   ", t[:300])
out("distinct changed_element texts in affected comparisons (first 3):")
for t in list(dict.fromkeys(r["changed_element"] for r in ABT if r["comparison_id"] in aff))[:3]:
    out("   ", t[:300])
deliv_of = defaultdict(set)
for r in ABT:
    deliv_of[r["comparison_id"]].add(r["delivery_id"])
touch = [r["case_id"] for r in SCORED if any(ch.DL[d]["scope_id"] in {s["scope_id"] for s in SC_BY_CASE[r["case_id"]]}
                                             for c in aff for d in deliv_of[c])]
out(f"scored requests whose scopes contain an affected comparison (comparisons_json differs): {len(touch)} {show(touch)}")
out("allocation plans changed by D4 alternative: 0 (the solver does not read A/B results; only comparisons_json and creative_recommendations_json are affected)")

# ================================================================== D5
H("D5. Exact MILP vs greedy (same gates, same D3 tie order)")
dis = defaultdict(list)
for r in SCORED:
    T = TCACHE[r["case_id"]]
    if kind(r) == "alternatives":
        g = ([], fnum(r["budget_usd"]))          # greedy cannot express a 0/1 full-budget choice
        m = BASE[r["case_id"]]
        if g != m:
            dis["alternatives: greedy has no 0/1 mode"].append(r["case_id"])
        continue
    rows = fundable(r, T)
    g, m = greedy(r, rows), BASE[r["case_id"]]
    if g == m:
        continue
    neg = [x for x in rows if x["w"] < 0 and (x["ad"], x["scope"]) in {(a[0], a[1]) for a in g[0]}]
    gv = sum(next(x["w"] for x in rows if (x["ad"], x["scope"]) == (a[0], a[1])) * a[2] for a in g[0])
    mv = sum(next(x["w"] for x in rows if (x["ad"], x["scope"]) == (a[0], a[1])) * a[2] for a in m[0])
    if neg:
        why = "greedy funds negative-net rows"
    elif abs(gv - mv) < 1e-6:
        why = "equal objective (alternative optimum)"
    else:
        why = "MILP objective higher" if mv > gv else "greedy objective higher (MILP error?)"
    dis[why].append(r["case_id"])
    out(f"  {r['case_id']} [{why}] greedy={g} obj={round(gv,3)} | milp={m} obj={round(mv,3)}")
tot = sorted({c for v in dis.values() for c in v}, key=num)
out(f"disagreements: {len(tot)}; by reason: { {k: len(v) for k, v in dis.items()} }")
for k, v in dis.items():
    out(f"   {k}: {show(v, 12)}")
H("D5b. Sample match (37) for the exact pipeline")
hit, miss = 0, []
for r in SAMPLE:
    p = final_plan(r, T=TCACHE[r["case_id"]])
    ok = p[0] == norm(SOUT[r["case_id"]]["allocations_json"]) and abs(p[1] - float(SOUT[r["case_id"]]["unallocated_budget_usd"])) < 0.01
    hit += ok
    if not ok:
        miss.append((r["case_id"], p, norm(SOUT[r["case_id"]]["allocations_json"])))
out(f"MILP pipeline exact allocation+unallocated match: {hit}/37; misses: {miss}")
gh = sum(1 for r in SAMPLE if greedy(r, fundable(r, TCACHE[r['case_id']])) == (norm(SOUT[r['case_id']]['allocations_json']),
                                                                              round(float(SOUT[r['case_id']]['unallocated_budget_usd']), 2)))
out(f"greedy (D3 tie order) exact match: {gh}/37")
H("Invariant check on the 500 MILP plans")
bad = Counter()
for r in SCORED:
    a, u = BASE[r["case_id"]]
    if abs(sum(x[2] for x in a) + u - fnum(r["budget_usd"])) > 0.01: bad["budget"] += 1
    if any(x[2] != int(x[2]) for x in a): bad["non-integer"] += 1
    by = defaultdict(float)
    for ad, s, amt in a:
        by[s] += amt
        S = SC[s]
        if S["case_id"] != r["case_id"] or S["eligible"] != 1: bad["ineligible"] += 1
        l = eff_limit(s, ad, r, "cutoff")
        if l and l["max_spend_usd"] is not None and amt > l["max_spend_usd"] + 1e-9: bad["ad_cap"] += 1
    for s, v in by.items():
        if SC[s]["max_spend_usd"] is not None and v > SC[s]["max_spend_usd"] + 1e-9: bad["scope_cap"] += 1
out("violations:", dict(bad) or 0, "| plans with >=1 allocation:", sum(1 for v in BASE.values() if v[0]), "of", len(BASE))

H("D3b. Does ad_id-ascending pick the creative the gate names? (gate phrase vs ad copy + media filename)")
GATE_PHRASE = re.compile(r"requires the shipped creative to use (.+?)(?:\.|$)", re.I)
STOP = {"the", "a", "an", "and", "of", "to", "with", "creative", "explainer", "version", "use", "its", "for", "in", "on", "that"}
def words(t):
    return {w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in STOP and len(w) > 2}
res = Counter()
for r in SCORED:
    if r["case_id"] not in tie_matters:
        res["tie-dependent, no gate phrase in question"] += 0
    m = GATE_PHRASE.search(r["question"])
    if r["case_id"] not in tie_matters:
        continue
    if not m:
        res["tie-dependent, no 'requires the shipped creative' phrase"] += 1
        continue
    gw = words(m.group(1))
    rows = fundable(r, TCACHE[r["case_id"]]); g = defaultdict(list)
    for x in rows: g[round(x["w"], 12)].append(x)
    picked = {a[0] for a in BASE[r["case_id"]][0]}
    for grp in g.values():
        if len(grp) < 2: continue
        score = {x["ad"]: len(gw & words((ADS[x["ad"]]["ad_copy"] or "") + " " + (ADS[x["ad"]]["media_path"] or ""))) for x in grp}
        best = max(score.values())
        winners = [a for a, v in score.items() if v == best]
        if best == 0 or len(winners) > 1:
            res["gate phrase does not single out one tied ad"] += 1
        elif winners[0] in picked:
            res["D3 pick matches gate"] += 1
        else:
            res["D3 pick CONTRADICTS gate"] += 1
            out(f"  {r['case_id']}: gate '{m.group(1)[:70]}' -> {winners[0]} (scores {score}); D3 funded {sorted(picked)}")
out(dict(res))
out("\nDone.")
