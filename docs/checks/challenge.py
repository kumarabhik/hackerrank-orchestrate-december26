"""Adversarial checks of docs/DESIGN.md (output: docs/checks/challenge_output.txt).

Read-only (sqlite URIs with mode=ro). Derives everything from dataset/ and the request rows; no answer constants.
Run from repo root:  py -I docs/checks/challenge.py > docs/checks/challenge_output.txt
"""
import csv, hashlib, json, os, re, sqlite3, sys
from collections import Counter, defaultdict

csv.field_size_limit(10**9)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
DS = "dataset"
INF = float("inf")


def out(*a):
    print(*a)


def H(t):
    out("\n" + "=" * 78 + "\n" + t + "\n" + "=" * 78)


def rows(name):
    uri = "file:" + os.path.abspath(os.path.join(DS, name + ".sqlite")).replace("\\", "/") + "?mode=ro"
    c = sqlite3.connect(uri, uri=True)
    cur = c.execute(f"select * from {name} order by rowid")
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur]


def read_csv(fn):
    with open(os.path.join(DS, fn), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


SC = {r["scope_id"]: r for r in rows("case_scopes")}
ADS = {r["ad_id"]: r for r in rows("ads")}
DL = {r["delivery_id"]: r for r in rows("delivery_report")}
OUTC, SEC, LIM, ABT, SEG = rows("outcome_reports"), rows("secondary_reports"), rows("ad_limits"), rows("ab_tests"), rows("video_segment_metrics")
SCORED, SAMPLE = read_csv("marketing_requests.csv"), read_csv("sample_marketing_requests.csv")
SOUT = {r["case_id"]: r for r in read_csv("sample_output.csv")}
O_BY, S_BY, D_BY_SC, SC_BY_CASE, L_BY = defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list), defaultdict(list)
for r in OUTC: O_BY[r["delivery_id"]].append(r)
for r in SEC: S_BY[r["delivery_id"]].append(r)
for d in DL.values(): D_BY_SC[d["scope_id"]].append(d)
for s in SC.values():
    if s["case_id"]: SC_BY_CASE[s["case_id"]].append(s)
for l in LIM: L_BY[(l["scope_id"], l["ad_id"])].append(l)
SEG_BY = defaultdict(list)
for s in SEG: SEG_BY[s["delivery_id"]].append(s)


# ------------------------------------------------------------------ parameterised baseline
def pick(snaps, as_of, mode):
    if mode == "cutoff":
        vis = [x for x in snaps if x["reported_on"] <= as_of]
    else:  # "ignore": naive agent that uses every snapshot
        vis = list(snaps)
    return max(vis, key=lambda x: (x["reported_on"], x["report_id"])) if vis else None


def eff_limit(scope_id, ad_id, req, mode):
    a, dl = req["as_of"], req["decision_deadline"]
    ls = L_BY.get((scope_id, ad_id), [])
    if mode == "cutoff":
        vis = [l for l in ls if l["reported_on"] <= a and l["effective_on"] <= a]
    elif mode == "deadline":
        vis = [l for l in ls if l["reported_on"] <= a and l["effective_on"] <= dl]
    elif mode == "ignore":
        vis = list(ls)
    elif mode == "reported_only":
        vis = [l for l in ls if l["reported_on"] <= a]
    return max(vis, key=lambda l: (l["effective_on"], l["reported_on"], l["limit_id"])) if vis else None


def candidates(req, snap="cutoff", lim="cutoff", deliv_filter=True, secondary_metric=None):
    a = req["as_of"]
    ov, ic = fnum(req["outcome_value_usd"]), fnum(req["incentive_cost_usd"]) or 0.0
    L, op = fnum(req["secondary_limit_pct"]), req["secondary_operator"]
    metric = secondary_metric or req["secondary_metric"]
    T = []
    for s in SC_BY_CASE[req["case_id"]]:
        by_ad = defaultdict(list)
        for d in D_BY_SC[s["scope_id"]]:
            if not deliv_filter or d["delivery_date"] <= a:
                by_ad[d["ad_id"]].append(d)
        for ad_id, ds in by_ad.items():
            spend = sum(d["spend_usd"] for d in ds)
            outs, ps, num, den, ss, windows = 0, "confirmed", 0, 0, "confirmed", set()
            for d in ds:
                o = pick([x for x in O_BY[d["delivery_id"]] if x["event"] == req["success_event"]], a, snap)
                if o is None: ps = "unavailable"
                elif o["count"] is None: ps = "pending" if ps == "confirmed" else ps
                else: outs += o["count"]
                r2 = pick([x for x in S_BY[d["delivery_id"]] if x["metric"] == metric], a, snap)
                if r2 is None: ss = "unavailable"
                elif r2["numerator"] is None: ss = "pending" if ss == "confirmed" else ss
                elif not r2["denominator"]: ss = "unavailable"
                else:
                    num += r2["numerator"]; den += r2["denominator"]; windows.add(r2["window_days"])
            rate = round(num / den * 100, 2) if den and ss == "confirmed" else None
            meets = None if rate is None else (rate <= L if op == "<=" else rate >= L)
            lm = eff_limit(s["scope_id"], ad_id, req, lim)
            T.append(dict(ad=ad_id, scope=s["scope_id"], elig=s["eligible"], src=ADS[ad_id]["ad_source"],
                          camp=ADS[ad_id]["campaign_id"], spend=spend, outs=outs, ps=ps, ss=ss, rate=rate, meets=meets,
                          cpo=round(spend / outs, 2) if outs and ps == "confirmed" else None,
                          net=round(outs * ov - spend - ic, 2) if ov is not None and ps == "confirmed" else None,
                          scope_cap=s["max_spend_usd"], ad_cap=lm["max_spend_usd"] if lm else None,
                          cap_units=lm["remaining_capacity"] if lm else None, limit_id=lm["limit_id"] if lm else None,
                          n_deliv=len(ds), windows=windows))
    return T


def eff(c, obj):
    if c["spend"] <= 0: return None
    if obj == "net_value": return None if c["net"] is None else c["net"] / c["spend"]
    return c["outs"] / c["spend"] if c["ps"] == "confirmed" and c["outs"] else None


def plan(req, variant="v2", null_cap="inf", T=None, trace=None, **kw):
    """v1: best single ad per scope, cap=min(scope cap, ad cap). v2: scope cap is a shared pool, ad cap a sub-cap.
    Ranking: efficiency descending; ties keep table order (case_scopes rowid order, then first-delivery order),
    because Python's sort is stable. null_cap: 'inf' (NULL scope cap = uncapped) or 'zero'."""
    T = T if T is not None else candidates(req, **kw)
    budget = fnum(req["budget_usd"])
    def scap(c):
        if c["scope_cap"] is not None: return c["scope_cap"]
        if null_cap == "inf": return INF
        if null_cap == "zero_unless_adcap": return INF if c["ad_cap"] is not None else 0.0
        return 0.0
    ok = [c for c in T if c["elig"] == 1 and c["src"] == "campaign" and c["camp"] == req["campaign_id"]
          and c["meets"] is True and eff(c, req["objective"]) is not None]
    left, alloc = budget, []
    if variant == "v1b":
        ok = [c for c in ok if min(scap(c), c["ad_cap"] if c["ad_cap"] is not None else INF) > 0]
        variant = "v1"
    if variant == "v1":
        best = {}
        for c in ok:
            if c["scope"] not in best or eff(c, req["objective"]) > eff(best[c["scope"]], req["objective"]):
                best[c["scope"]] = c
        seq = sorted(best.values(), key=lambda c: -eff(c, req["objective"]))
        for c in seq:
            cap = min(scap(c), c["ad_cap"] if c["ad_cap"] is not None else INF)
            amt = min(cap, left)
            if amt > 0:
                alloc.append((c["ad"], c["scope"], round(amt, 2))); left -= amt
                if trace is not None: trace.append((c, amt, "budget" if amt == left + amt and amt < cap else "cap"))
        return alloc, round(left, 2)
    room = {}
    for c in sorted(ok, key=lambda c: -eff(c, req["objective"])):
        room.setdefault(c["scope"], scap(c))
        acap = c["ad_cap"] if c["ad_cap"] is not None else INF
        amt = min(acap, room[c["scope"]], left)
        if amt > 0:
            binding = ("ad_limit=budget(tie)" if amt == acap == left else
                       "ad_limit" if amt == acap and acap < left else
                       "budget" if amt == left else "scope_cap")
            if trace is not None: trace.append((c, amt, binding, left))
            alloc.append((c["ad"], c["scope"], round(amt, 2))); left -= amt; room[c["scope"]] -= amt
    return alloc, round(left, 2)


def norm(js):
    return sorted((x["ad_variant_id"], x["scope"]["scope_id"], round(float(x["allocation_usd"]), 2)) for x in json.loads(js))


def matches(req, **kw):
    a, u = plan(req, **kw)
    return sorted(a) == norm(SOUT[req["case_id"]]["allocations_json"]) and abs(u - float(SOUT[req["case_id"]]["unallocated_budget_usd"])) < 0.01


# per-case trap exposure ------------------------------------------------
def case_traps(req):
    a = req["as_of"]
    t = Counter()
    sids = {s["scope_id"] for s in SC_BY_CASE[req["case_id"]]}
    for sid in sids:
        for d in D_BY_SC[sid]:
            for tbl, key, val in ((O_BY, "event", "count"), (S_BY, "metric", "numerator")):
                g = defaultdict(list)
                for x in tbl[d["delivery_id"]]: g[x[key]].append(x)
                for k, v in g.items():
                    vs = sorted(v, key=lambda x: x["reported_on"])
                    vis = [x for x in vs if x["reported_on"] <= a]
                    tag = "out" if tbl is O_BY else "sec"
                    if len(vs) > 1 and vis and vis[-1][val] != vs[0][val]: t[f"{tag}_series_latestvis_ne_earliest"] += 1
                    if vis and vis[-1][val] != vs[-1][val]: t[f"{tag}_series_latestvis_ne_latest_overall"] += 1
                    if any(x["reported_on"] > a for x in vs): t[f"{tag}_series_with_snapshot_after_asof"] += 1
                    if d["delivery_date"] > a and vis: t["deliv_after_asof_with_visible_snapshot"] += 1
            for s in SEG_BY[d["delivery_id"]]:
                if s["reported_on"] > a: t["segment_rows_after_asof"] += 1
        for l in LIM:
            if l["scope_id"] == sid:
                if l["effective_on"] > a: t["limit_rows_effective_after_asof"] += 1
                if l["reported_on"] > a: t["limit_rows_reported_after_asof"] += 1
                if l["effective_on"] <= a < l["reported_on"]: t["limit_rows_effective_before_but_reported_after"] += 1
        S = SC[sid]
        if S["eligible"] == 1 and S["max_spend_usd"] is None: t["eligible_null_cap_scopes"] += 1
    if req["incentive_cost_usd"]: t["incentive_set"] += 1
    return t


TR = {r["case_id"]: case_traps(r) for r in SCORED + SAMPLE}

# ================================================================== P1
H("P1. v1 vs v2: rule, generalisation, scored differences, sample coverage")
out("Rule v2 (as implemented here and in verify_dataset.py): fundable = eligible client scope of this case AND campaign ad of this")
out("  campaign AND primary confirmed with >0 outcomes AND secondary confirmed and meets_limit. Sort by efficiency desc")
out("  (outcomes/spend; net/spend for net_value). Ties: stable sort -> case_scopes rowid order, then first-delivery order.")
out("  Each row gets min(ad cap, remaining scope room, remaining budget). NULL scope cap = +inf (assumption).")
for v in ("v1", "v1b", "v2"):
    miss = [r["case_id"] for r in SAMPLE if not matches(r, variant=v)]
    out(f"samples exact match {v}: {37-len(miss)}/37 misses={miss}")
# ties
tie_cases = []
for req in SCORED + SAMPLE:
    T = candidates(req)
    ok = [eff(c, req["objective"]) for c in T if c["elig"] == 1 and c["src"] == "campaign" and c["meets"] is True and eff(c, req["objective"]) is not None]
    if len(ok) != len(set(round(x, 12) for x in ok)):
        tie_cases.append(req["case_id"])
out(f"requests with exact efficiency ties among fundable rows: {len(tie_cases)} {tie_cases[:20]}")
tie_matter = []
for cid in tie_cases:
    req = next(r for r in SCORED + SAMPLE if r["case_id"] == cid)
    T = candidates(req)
    a1 = sorted(plan(req, T=T)[0])
    a2 = sorted(plan(req, T=list(reversed(T)))[0])
    if a1 != a2: tie_matter.append(cid)
out(f"   of which the allocation changes if tie order is reversed: {len(tie_matter)} {tie_matter}")
out("   sample cases with ties:", [c for c in tie_cases if c in {r['case_id'] for r in SAMPLE}],
    "| sample cases whose allocation changes on reversal:", [c for c in tie_matter if c in {r['case_id'] for r in SAMPLE}])
for cid in tie_matter[:3]:
    req = next(r for r in SCORED + SAMPLE if r["case_id"] == cid)
    T = candidates(req)
    tied = Counter(round(eff(c, req["objective"]), 12) for c in T if c["elig"] == 1 and c["src"] == "campaign" and c["meets"] is True and eff(c, req["objective"]) is not None)
    for c in T:
        e = eff(c, req["objective"]) if c["elig"] == 1 and c["meets"] is True else None
        if e is not None and tied[round(e, 12)] > 1:
            out(f"     {cid} tie: {c['ad']} {c['scope']} spend={c['spend']} outs={c['outs']} eff={round(e,4)} scope_cap={c['scope_cap']} ad_cap={c['ad_cap']}")
    out(f"     {cid} forward={sorted(plan(req, T=T)[0])} reversed={sorted(plan(req, T=list(reversed(T)))[0])} budget={req['budget_usd']}")
diff = []
for req in SCORED:
    T = candidates(req)
    p1, p2 = plan(req, "v1", T=T), plan(req, "v2", T=T)
    if sorted(p1[0]) != sorted(p2[0]) or abs(p1[1] - p2[1]) > 0.01:
        diff.append((req["case_id"], p1, p2))
out(f"(b) scored requests whose allocation differs v1 vs v2: {len(diff)}")
for cid, p1, p2 in diff:
    out(f"   {cid}: v1={sorted(p1[0])} un={p1[1]} | v2={sorted(p2[0])} un={p2[1]}")
# generalisation: how many scored requests have an ad cap below the scope cap on the top-ranked fundable ad
gen = 0
for req in SCORED:
    T = candidates(req)
    for c in T:
        if c["elig"] == 1 and c["meets"] is True and c["ad_cap"] is not None and (c["scope_cap"] is None or c["ad_cap"] < c["scope_cap"]):
            gen += 1; break
out(f"scored requests with at least one fundable (ad,scope) whose ad cap < scope cap (where v1/v2 can diverge): {gen}")
H("P1c / P11. Trap exposure per request (computed, distinct case_ids)")
keys = sorted({k for t in TR.values() for k in t})
for k in keys:
    sc = [c for c in (r["case_id"] for r in SCORED) if TR[c][k]]
    sa = [c for c in (r["case_id"] for r in SAMPLE) if TR[c][k]]
    out(f"{k:50s} scored: cases={len(sc):3d} units={sum(TR[c][k] for c in sc):4d} | sample: cases={len(sa)} units={sum(TR[c][k] for c in sa)}")

# ================================================================== P2: decision impact
H("P2/N. Decision impact: scored requests whose v2 allocation changes under an alternative reading")
alts = {
    "ignore cutoff for snapshots (naive)": dict(snap="ignore"),
    "include deliveries after as_of": dict(deliv_filter=False),
    "limits: ignore effective_on/reported_on (latest row)": dict(lim="ignore"),
    "limits: effective_on <= decision_deadline": dict(lim="deadline"),
    "limits: reported_on <= as_of only": dict(lim="reported_only"),
}
base = {r["case_id"]: plan(r) for r in SCORED}
for name, kw in alts.items():
    ch = [r["case_id"] for r in SCORED if plan(r, **kw) != base[r["case_id"]]]
    out(f"{name:55s}: {len(ch):3d} {ch[:12]}")
    if name.startswith("ignore cutoff"):
        out("   samples changed by the same alternative:", sum(plan(r, **kw) != plan(r) for r in SAMPLE))
ch0 = [r["case_id"] for r in SCORED if plan(r, null_cap="zero") != base[r["case_id"]]]
out(f"{'NULL scope cap read as $0':55s}: {len(ch0):3d}")

# ================================================================== P3
H("P3. case_429")
req = next(r for r in SCORED if r["case_id"] == "case_429")
out("question:", req["question"])
out("request secondary:", req["secondary_metric"], req["secondary_operator"], req["secondary_limit_pct"])
src = open("docs/checks/verify_dataset.py", encoding="utf-8").read()
out("verify_dataset.py mentions 'live_mode' or a second metric:", "live_mode" in src, "| reads question text in baseline_plan:",
    "question" in src[src.find("def baseline_plan"):src.find("def norm_alloc")])
T = candidates(req)
T2 = {(c["ad"], c["scope"]): c for c in candidates(req, secondary_metric="live_mode_misrouting_rate")}
for c in T:
    o = T2.get((c["ad"], c["scope"]), {})
    out(f"  {c['ad']} {c['scope']} elig={c['elig']} cap={c['scope_cap']} cpo={c['cpo']} first_attempt={c['rate']} {c['ss']} meets={c['meets']} | live_mode_misrouting={o.get('rate')} {o.get('ss')}")
out("baseline v2 plan:", plan(req))

# ================================================================== P4
H("P4. A/B assignment_method")
def cls(t):
    t = t.lower()
    if re.search(r"non-?random|not random|not randomi[sz]ed|without random", t): return "non-random"
    if "random" in t: return "random"
    return "other"
norm_text = Counter(re.sub(r"“[^”]*”|\"[^\"]*\"|\b[A-Z][\w&'’.-]*\b|\d{4}-\d{2}-\d{2}", "_", r["assignment_method"]) for r in ABT)
out("distinct raw assignment_method strings:", len({r["assignment_method"] for r in ABT}))
out("distinct templates after masking names/quotes/dates (top 12):")
for k, v in norm_text.most_common(12):
    out(f"   {v:3d}  {k[:150]}")
rc = Counter(cls(r["assignment_method"]) for r in ABT)
out("rows by class:", dict(rc), "| naive 'random' in text:", sum("random" in r["assignment_method"].lower() for r in ABT))
comp = defaultdict(set)
for r in ABT: comp[r["comparison_id"]].add(cls(r["assignment_method"]))
out("comparisons by class set:", dict(Counter(tuple(sorted(v)) for v in comp.values())))
for k in ("non-random", "other"):
    ex = [r for r in ABT if cls(r["assignment_method"]) == k][:3]
    for r in ex: out(f"   example {k}: {r['comparison_id']} {r['arm_id']}: {r['assignment_method'][:200]}")

# ================================================================== P5
H("P5a. NULL scope cap read as $0")
nf_inf = [r["case_id"] for r in SCORED if not plan(r)[0]]
nf_zero = [r["case_id"] for r in SCORED if not plan(r, null_cap="zero")[0]]
null_allocs = [(r["case_id"], a) for r in SCORED for a in plan(r)[0] if SC[a[1]]["max_spend_usd"] is None]
nf_zu = [r["case_id"] for r in SCORED if not plan(r, null_cap="zero_unless_adcap")[0]]
out(f"no-allocation requests: NULL=inf -> {len(nf_inf)}; NULL=0 -> {len(nf_zero)}; NULL=0 unless an ad limit exists -> {len(nf_zu)}")
out(f"allocations into NULL-cap scopes under NULL=inf: {len(null_allocs)} (all lost under NULL=0: "
    f"{sum(1 for cid, a in null_allocs if a not in plan(next(r for r in SCORED if r['case_id']==cid), null_cap='zero')[0])})")
out(f"requests with >=1 NULL-cap allocation: {len({c for c, _ in null_allocs})}")

H("P5b. Status agreement sample vs derived")
agree = Counter()
for req in SAMPLE:
    tix = {(c["ad"], c["scope"]): c for c in candidates(req)}
    for m in json.loads(SOUT[req["case_id"]]["decision_metrics_json"]):
        c = tix.get((m.get("ad_variant_id"), (m.get("scope") or {}).get("scope_id")))
        for part, key in (("primary", "ps"), ("secondary", "ss")):
            st = (m.get(part) or {}).get("status")
            if st is None: agree[f"{part}_no_status"] += 1; continue
            agree[f"{part}_rows"] += 1
            agree[f"{part}_agree"] += bool(c and c[key] == st)
        sm = m.get("secondary") or {}
        if "meets_limit" in sm:
            agree["meets_rows"] += 1
            agree["meets_agree"] += bool(c and c["meets"] == sm["meets_limit"])
out(dict(agree))

H("P5c/d. Rows behind quoted numbers")
for l in LIM:
    if l["limit_id"] in ("ad-limit_05", "ad-limit_06", "ad-limit_01", "ad-limit_69", "ad-limit_70"): out(" ", l)
for s in ("scope_93", "scope_70", "scope_327", "scope_328", "scope_35", "scope_40"): out(" ", SC[s])
for r in SEC:
    if r["report_id"] in ("secondary-report_04", "secondary-report_05"): out(" ", r)
r01 = next(r for r in SAMPLE if r["case_id"] == "case_01")
out("  case_01 as_of/deadline:", r01["as_of"], r01["decision_deadline"])

H("P5e. net_value requests with blank outcome_value_usd: values in question text")
for req in SCORED:
    if req["objective"] == "net_value" and not req["outcome_value_usd"]:
        money = re.findall(r"\$\s?(\d+(?:\.\d+)?)", req["question"])
        per_ad = re.findall(r"\$(\d+(?:\.\d+)?)[^.;]*?\b(ad_\d+)|\b(ad_\d+)[^.;$]*?\$(\d+(?:\.\d+)?)", req["question"])
        ads_named = sorted(set(re.findall(r"\bad_\d+\b", req["question"])))
        out(f"  {req['case_id']} budget={req['budget_usd']} $amounts={money} ads_named={ads_named} incentive={req['incentive_cost_usd'] or '-'}")
out("  (blank outcome_value with NO $ amount besides the budget):",
    [r["case_id"] for r in SCORED if r["objective"] == "net_value" and not r["outcome_value_usd"]
     and not [m for m in re.findall(r"\$\s?(\d+(?:\.\d+)?)", r["question"]) if fnum(m) != fnum(r["budget_usd"])]])
out("  net_value requests total:", sum(r["objective"] == "net_value" for r in SCORED),
    "| with outcome_value_usd:", sum(r["objective"] == "net_value" and bool(r["outcome_value_usd"]) for r in SCORED),
    "| outcome_value_usd set on non-net_value requests:", sum(r["objective"] != "net_value" and bool(r["outcome_value_usd"]) for r in SCORED))
for r in SCORED:
    if r["objective"] == "net_value" and not r["outcome_value_usd"] and not re.search(r"ad_\d+", r["question"]):
        out(f"  Q {r['case_id']} ({r['campaign_id']}): {r['question']}")
out("  incentive_cost_usd requests by campaign:", dict(Counter(r["campaign_id"] for r in SCORED if r["incentive_cost_usd"])),
    "| objectives:", dict(Counter(r["objective"] for r in SCORED if r["incentive_cost_usd"])))
out("  net_value requests in cost-per campaigns (07,18,20,22,27):",
    [(r["case_id"], r["campaign_id"], bool(r["outcome_value_usd"]), r["incentive_cost_usd"] or "-") for r in SCORED + SAMPLE
     if r["objective"] == "net_value" and r["campaign_id"] in ("campaign_07", "campaign_18", "campaign_20", "campaign_22", "campaign_27")])
# does per-ad value change ranking vs outcomes/spend? test on samples' constant-value form
H("P5e-b. With a constant per-outcome value, net/spend ranks identically to outcomes/spend (check on scored net_value w/ value)")
same = diffr = 0
for req in SCORED:
    if req["objective"] == "net_value" and req["outcome_value_usd"]:
        T = [c for c in candidates(req) if c["net"] is not None and c["spend"] > 0]
        r1 = [ (c["ad"], c["scope"]) for c in sorted(T, key=lambda c: -c["net"] / c["spend"])]
        r2 = [ (c["ad"], c["scope"]) for c in sorted(T, key=lambda c: -c["outs"] / c["spend"])]
        same += r1 == r2; diffr += r1 != r2
out(f"ranking identical: {same}; differs: {diffr}")

# ================================================================== P6
H("P6. Brief wording")
briefs = {}
for fn in sorted(os.listdir(os.path.join(DS, "campaign_briefs"))):
    t = open(os.path.join(DS, "campaign_briefs", fn), encoding="utf-8").read()
    briefs[re.search(r"campaign_\d+", t).group(0)] = (fn, t)
r02 = next(r for r in SAMPLE if r["case_id"] == "case_02")
fn, t = briefs[r02["campaign_id"]]
out(f"case_02 campaign_id={r02['campaign_id']} -> {fn}")
for sent in re.split(r"(?<=[.!?])\s+|\n", t):
    if re.search(r"chicago|scope|eligib", sent, re.I): out("   QUOTE:", sent.strip())
refs = Counter()
for cid, (fn, t) in briefs.items():
    for m in re.findall(r"\b(scope_\d+|ad_\d+|case_\d+|delivery_\d+|ad-limit_\d+)\b", t): refs[(fn, m)] += 1
out("ID references (scope_/ad_/case_/delivery_/ad-limit_) inside briefs:", dict(refs) or 0)
out("brief text containing 'scope_40':", [fn for fn, t in briefs.values() if "scope_40" in t])

# ================================================================== P7
H("P7. Brief primary vs request objectives")
objs = defaultdict(Counter)
for r in SCORED + SAMPLE: objs[r["campaign_id"]][r["objective"]] += 1
for cid in sorted(briefs):
    fn, t = briefs[cid]
    m = re.search(r"\*\*Primary metric\*\*\s*(.+)", t)
    prim = m.group(1).strip() if m else "?"
    kind = "net" if re.match(r"net\b", prim, re.I) else "cost_per" if re.match(r"cost per", prim, re.I) else "other"
    out(f"{cid} {fn:22s} brief_kind={kind:8s} objectives={dict(objs[cid])} | {prim[:95]}")

# ================================================================== P8
H("P8. Allocations into NULL-cap scopes: binding constraint")
bind, big = Counter(), []
for req in SCORED:
    tr = []
    plan(req, trace=tr)
    b = fnum(req["budget_usd"])
    for c, amt, binding, left_before in tr:
        if c["scope_cap"] is None:
            bind[binding] += 1
            bind["takes_all_remaining_budget"] += amt == left_before
            if amt >= 0.5 * b: big.append((req["case_id"], c["ad"], c["scope"], amt, b, binding))
out(dict(bind))
out(f"NULL-cap allocations taking >=50% of the budget: {len(big)} in {len({x[0] for x in big})} requests")
for x in big: out("  ", x)
# compare to how large historical spend was
ratios = []
for req in SCORED:
    tr = []
    plan(req, trace=tr)
    for c, amt, binding, lb in tr:
        if c["scope_cap"] is None: ratios.append(round(amt / c["spend"], 2))
if ratios:
    ratios.sort()
    out(f"funded amount / historical spend for NULL-cap allocations: min={ratios[0]} median={ratios[len(ratios)//2]} max={ratios[-1]}")

# ================================================================== P9
H("P9. Tag inventory in docs/DESIGN.md")
D = open("docs/DESIGN.md", encoding="utf-8").read().splitlines()
legend = range(3, 7)  # 0-based lines 4..7 hold the legend bullets
tags = []
for i, line in enumerate(D):
    for m in re.finditer(r"\[(verified|assumption|open)([^\]]*)\]", line):
        tags.append((i + 1, m.group(1), m.group(0), i in legend))
cnt = Counter((t[1], t[3]) for t in tags)
out("tags (type, in_legend):", dict(cnt))
out("substantive:", {k: sum(1 for t in tags if t[1] == k and not t[3]) for k in ("verified", "assumption", "open")})
doc_re = re.compile(r"problem_statement|README|SUBMISSION|output_json|challenge page|dataset/output\.csv|samples ab-test", re.I)
sec_re = re.compile(r"\b(A[1-7]|B[1-5]?|C[1-5][a-c]?|D[1-3][b]?|C5[bc])\b")
doc_only = [t for t in tags if t[1] == "verified" and not t[3] and doc_re.search(t[2]) and not sec_re.search(t[2])]
mixed = [t for t in tags if t[1] == "verified" and not t[3] and doc_re.search(t[2]) and sec_re.search(t[2])]
out(f"[verified] tags citing only a document: {len(doc_only)}")
for t in doc_only: out(f"   L{t[0]}: {t[2]}")
out(f"[verified] tags citing a document AND a script section: {len(mixed)}")
for t in mixed: out(f"   L{t[0]}: {t[2]}")
nosec = [t for t in tags if t[1] == "verified" and not t[3] and not sec_re.search(t[2]) and not doc_re.search(t[2])]
out(f"[verified] tags citing neither a section nor a document: {len(nosec)}")
for t in nosec: out(f"   L{t[0]}: {t[2]}")

# ================================================================== P12
H("P12. Other ways a scored request could go wrong")
peer_only_ev = peer_only_met = 0
for req in SCORED:
    own_e, own_m, peer_e, peer_m = set(), set(), set(), set()
    for s in SC.values():
        tgt = (own_e, own_m) if s["case_id"] == req["case_id"] else (peer_e, peer_m) if s["case_id"] is None else None
        if not tgt: continue
        for d in D_BY_SC[s["scope_id"]]:
            tgt[0].update(o["event"] for o in O_BY[d["delivery_id"]] if o["reported_on"] <= req["as_of"])
            tgt[1].update(o["metric"] for o in S_BY[d["delivery_id"]] if o["reported_on"] <= req["as_of"])
    peer_only_ev += req["success_event"] not in own_e and req["success_event"] in peer_e
    peer_only_met += req["secondary_metric"] not in own_m and req["secondary_metric"] in peer_m
out("success_event visible only on peer deliveries:", peer_only_ev, "| secondary_metric only on peer:", peer_only_met)
no_elig_deliv = [r["case_id"] for r in SCORED if not any(d["delivery_date"] <= r["as_of"] for s in SC_BY_CASE[r["case_id"]] if s["eligible"] == 1 for d in D_BY_SC[s["scope_id"]])]
out("requests with no eligible-scope delivery on/before as_of:", len(no_elig_deliv), no_elig_deliv[:10])
out("deliveries after as_of with visible snapshots (request-scoped units):", sum(TR[r["case_id"]]["deliv_after_asof_with_visible_snapshot"] for r in SCORED))
out("deliveries in request scopes with delivery_date > as_of:",
    sum(1 for r in SCORED for s in SC_BY_CASE[r["case_id"]] for d in D_BY_SC[s["scope_id"]] if d["delivery_date"] > r["as_of"]))
out("limit rows effective<=as_of but reported>as_of (scored, units):", sum(TR[r["case_id"]]["limit_rows_effective_before_but_reported_after"] for r in SCORED))
out("video segment rows reported after as_of (scored units / cases):", sum(TR[r["case_id"]]["segment_rows_after_asof"] for r in SCORED),
    "/", sum(1 for r in SCORED if TR[r["case_id"]]["segment_rows_after_asof"]))
# cross-campaign media sharing
by_path, by_hash = defaultdict(set), defaultdict(set)
for a in ADS.values():
    for p in (a["media_path"] or "").splitlines():
        p = p.strip()
        if not p: continue
        by_path[p].add(a["campaign_id"])
        fp = os.path.join(DS, p)
        if os.path.exists(fp): by_hash[hashlib.sha256(open(fp, "rb").read()).hexdigest()].add((a["campaign_id"], a["ad_source"]))
out("media paths used by >1 campaign_id:", [(p, sorted(c)) for p, c in by_path.items() if len(c) > 1])
out("media hashes shared across campaign_ids:", [sorted(v) for v in by_hash.values() if len({x[0] for x in v}) > 1])
out("peer ads: campaign_id values:", dict(Counter(a["campaign_id"] for a in ADS.values() if a["ad_source"] == "peer")))
mixw = [(r["case_id"], c["ad"], c["scope"], sorted(c["windows"])) for r in SCORED for c in candidates(r) if len(c["windows"]) > 1]
out("pooled (ad,scope) secondary rates mixing different window_days (scored):", len(mixw), mixw[:8])
multi = sum(1 for r in SCORED for c in candidates(r) if c["n_deliv"] > 1 and c["elig"] == 1)
out("eligible scored (ad,scope) rows pooling >1 delivery:", multi)
# pooled vs unweighted mean of rates for those
dif = 0
for r in SCORED:
    for c in candidates(r):
        if c["n_deliv"] > 1 and c["elig"] == 1 and c["meets"] is not None:
            rates = []
            for d in D_BY_SC[c["scope"]]:
                if d["ad_id"] == c["ad"] and d["delivery_date"] <= r["as_of"]:
                    x = pick([s for s in S_BY[d["delivery_id"]] if s["metric"] == r["secondary_metric"]], r["as_of"], "cutoff")
                    if x and x["numerator"] is not None and x["denominator"]: rates.append(x["numerator"] / x["denominator"] * 100)
            if rates:
                m = sum(rates) / len(rates)
                L = fnum(r["secondary_limit_pct"])
                if ((m <= L) if r["secondary_operator"] == "<=" else (m >= L)) != c["meets"]: dif += 1
out("pooled rows whose meets_limit flips if rates are averaged unweighted:", dif)
# capacity units
H("N. remaining_capacity: would capacity x cpo bind below max_spend?")
for r in SCORED + SAMPLE:
    for c in candidates(r):
        if c["cap_units"] is not None and c["elig"] == 1:
            cap_d = c["cap_units"] * c["cpo"] if c["cpo"] else None
            out(f"  {r['case_id']} {c['ad']} {c['scope']} {c['limit_id']} max_spend={c['ad_cap']} units={c['cap_units']} cpo={c['cpo']} "
                f"units*cpo={round(cap_d,2) if cap_d else None} binds={cap_d is not None and c['ad_cap'] is not None and cap_d < c['ad_cap']} meets={c['meets']}")
H("N. Whole-dollar assumption")
out("non-integer budgets (scored):", sum(fnum(r["budget_usd"]) != int(fnum(r["budget_usd"])) for r in SCORED),
    "| non-integer scope caps:", sum(1 for s in SC.values() if s["max_spend_usd"] is not None and s["max_spend_usd"] != int(s["max_spend_usd"])),
    "| non-integer ad limits:", sum(1 for l in LIM if l["max_spend_usd"] is not None and l["max_spend_usd"] != int(l["max_spend_usd"])),
    "| non-integer v2 allocations (scored):", sum(1 for r in SCORED for a in plan(r)[0] if a[2] != int(a[2])))
H("N. Pending primary on otherwise fundable rows (scored)")
pp = [(r["case_id"], c["ad"], c["scope"]) for r in SCORED for c in candidates(r) if c["elig"] == 1 and c["ps"] == "pending" and c["meets"] is True]
out(len(pp), pp[:10])
H("N. Sample decision_metrics rows: which (ad,scope) rows are reported (eligible only? all?)")
rep = Counter()
for req in SAMPLE:
    tix = {(c["ad"], c["scope"]): c for c in candidates(req)}
    reported = {(m.get("ad_variant_id"), (m.get("scope") or {}).get("scope_id")) for m in json.loads(SOUT[req["case_id"]]["decision_metrics_json"])}
    for k, c in tix.items():
        rep[("reported" if k in reported else "omitted", "eligible" if c["elig"] == 1 else "ineligible")] += 1
out(dict(rep))

H("N. Business terms hidden in ad_limits.reason")
kw = {"contribution": r"contribution", "reservation/price": r"reservation|price", "creative condition (only if / requires / visible / legible / label)": r"only if|requires|visible|legible|labeled|labelled|on screen",
      "future window": r"next allocation|next release|after the current", "provisional/earlier": r"provisional|earlier"}
for k, pat in kw.items():
    out(f"ad_limits rows whose reason matches {k}: {sum(1 for l in LIM if re.search(pat, l['reason'], re.I))}")
c59 = next(r for r in SCORED if r["case_id"] == "case_59")
for s in SC_BY_CASE["case_59"]:
    for l in LIM:
        if l["scope_id"] == s["scope_id"]: out("  case_59 limit:", l["limit_id"], l["ad_id"], l["max_spend_usd"], l["effective_on"], l["reported_on"], "|", l["reason"])
contrib_cases = sorted({r["case_id"] for r in SCORED + SAMPLE for s in SC_BY_CASE[r["case_id"]] for l in LIM
                        if l["scope_id"] == s["scope_id"] and re.search("contribution", l["reason"], re.I)})
out("requests whose scopes carry contribution terms in ad_limits.reason:", len(contrib_cases), contrib_cases)
H("N. Creative gates vs tie-dependent allocations")
gate_q = re.compile(r"requires the shipped creative|must (show|use|keep)|keep visible|approval requires", re.I)
gq = [r["case_id"] for r in SCORED if gate_q.search(r["question"])]
gl = sorted({r["case_id"] for r in SCORED for s in SC_BY_CASE[r["case_id"]] for l in LIM
             if l["scope_id"] == s["scope_id"] and re.search(kw["creative condition (only if / requires / visible / legible / label)"], l["reason"], re.I)})
out(f"scored questions with creative-gate wording: {len(gq)}; scored requests with creative-condition limit reasons: {len(gl)}")
out(f"tie-dependent scored allocations ({len([c for c in tie_matter if c not in {r['case_id'] for r in SAMPLE}])}) covered by gate wording in question or limit reason: "
    f"{sum(1 for c in tie_matter if c in set(gq) | set(gl))}")
dup = Counter()
for req in SCORED:
    for s in SC_BY_CASE[req["case_id"]]:
        g = defaultdict(list)
        for d in D_BY_SC[s["scope_id"]]: g[(d["delivery_date"], d["spend_usd"])].append(d["ad_id"])
        dup["scopes_with_two_ads_same_date_and_spend"] += sum(1 for v in g.values() if len(set(v)) > 1)
out(dict(dup))

H("N. Limit rows chosen by the date rule whose own text says not to use them")
neg = re.compile(r"not approved|not for the current|provisional|earlier|next[- ]cycle|next allocation|superseded|draft|pending approval|does not apply", re.I)
chosen_neg, chosen_total, cases_neg = 0, 0, set()
for req in SCORED + SAMPLE:
    for s in SC_BY_CASE[req["case_id"]]:
        ads = {d["ad_id"] for d in D_BY_SC[s["scope_id"]]}
        for ad in ads:
            l = eff_limit(s["scope_id"], ad, req, "cutoff")
            if l:
                chosen_total += 1
                if neg.search(l["reason"]):
                    chosen_neg += 1; cases_neg.add(req["case_id"])
                    if chosen_neg <= 6: out(f"  {req['case_id']} as_of={req['as_of']} picks {l['limit_id']} eff={l['effective_on']} rep={l['reported_on']} ${l['max_spend_usd']}: {l['reason'][:150]}")
out(f"date-rule picks: {chosen_total}; picks whose reason text is negating/provisional: {chosen_neg} in {len(cases_neg)} requests "
    f"(scored {len([c for c in cases_neg if c not in {r['case_id'] for r in SAMPLE}])})")
out("case_59 as_of:", next(r for r in SCORED if r["case_id"] == "case_59")["as_of"])

H("P5a-b. Reproducing VERIFICATION's '31 if NULL read as $0'")
for v in ("v1b", "v2"):
    for nc in ("inf", "zero", "zero_unless_adcap"):
        out(f"  variant={v:4s} null_cap={nc:18s} -> requests with no allocation: {sum(1 for r in SCORED if not plan(r, variant=v, null_cap=nc)[0])}")
out("\nDone.")
