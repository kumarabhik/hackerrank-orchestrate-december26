"""Block 2a.5 steps 3-8: save plans before/after Fix A, diff them, test the solver, look for a better use of the leftover
budget, and reconcile the NULL-cap allocation count.

Read-only on dataset/. No API call.
Run from the repo root:  python -B -I docs/checks/plans_fixA.py > docs/checks/plans_fixA_output.txt
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import re
import sys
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
import scipy.optimize  # noqa: E402
import solver  # noqa: E402
from solver import milp as milp_mod  # noqa: E402
from solver import solve_rows  # noqa: E402

SCORED, SAMPLE, SC, TCACHE = dec.SCORED, dec.SAMPLE, ch.SC, dec.TCACHE
SAMPLE_IDS = {r["case_id"] for r in SAMPLE}
num, kind = dec.num, dec.kind
PHRASE = re.compile(r"no partial placement|indivisible", re.I)
EXPECTED = ["case_54", "case_63", "case_197", "case_247", "case_307", "case_308", "case_440", "case_477", "case_520", "case_586"]


def out(*a):
    print(*a)


def H(t):
    out("\n" + "=" * 78 + "\n" + t + "\n" + "=" * 78)


def stop(msg):
    out("STOP:", msg)
    sys.exit(2)


# all-or-nothing rows (same rule as fix_ab.py)
IROWS = {}
for r in SCORED + SAMPLE:
    cid = r["case_id"]
    for c in TCACHE[cid]:
        if c["elig"] != 1 or c["src"] != "campaign" or c["camp"] != r["campaign_id"]:
            continue
        l = ch.eff_limit(c["scope"], c["ad"], r, "cutoff")
        if l and PHRASE.search(l["reason"]):
            IROWS[(cid, c["ad"], c["scope"])] = l["max_spend_usd"]


def rows_for(req, indiv):
    out_rows = []
    for r in dec.fundable(req, TCACHE[req["case_id"]], "inf"):
        k = (req["case_id"], r["ad"], r["scope"])
        out_rows.append(dict(r, indiv=(IROWS[k] if indiv and k in IROWS else None)))
    return out_rows


STATUS = {}


def new_plan(req, indiv):
    if kind(req) == "alternatives":
        return dec.solve_alternatives(req, dec.alt_options(req, TCACHE[req["case_id"]]))
    cid = req["case_id"]
    return solve_rows(rows_for(req, indiv), dec.fnum(req["budget_usd"]), label=cid,
                      status_log=lambda code, msg, cid=cid: STATUS.setdefault(cid, []).append((code, msg.split(".")[0])))


def to_json(plans):
    return [{"case_id": r["case_id"],
             "allocations": [{"ad_id": a[0], "scope_id": a[1], "allocation_usd": a[2]} for a in plans[r["case_id"]][0]],
             "unallocated_usd": plans[r["case_id"]][1]} for r in sorted(SCORED, key=lambda r: num(r["case_id"]))]


from datetime import datetime, timezone  # noqa: E402

# E38: every run writes new files named from the clock; the saved Block 2a.5 files are never overwritten.
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
BEFORE_PATH = f"docs/checks/plans_before_fixA_{STAMP}.json"
AFTER_PATH = f"docs/checks/plans_after_fixA_{STAMP}.json"


def save(plans, path):
    p = Path(path)
    if p.exists():
        stop(f"refusing to overwrite {p.as_posix()}")
    p.write_text(json.dumps(to_json(plans), indent=1) + "\n", encoding="utf-8", newline="\n")
    return p, hashlib.sha256(p.read_bytes()).hexdigest()


out(f"scipy {scipy.__version__}; python {sys.version.split()[0]}; scored={len(SCORED)} sample={len(SAMPLE)}")

# ------------------------------------------------------------------ STEP 3
H("STEP 3. Plans before Fix A (all-or-nothing rows off), saved for all scored requests")
out("code path: docs/checks/decisions.py final_plan -> dec.solve_milp (the code behind decisions_output.txt), run fresh now")
BEFORE = {r["case_id"]: dec.final_plan(r, T=TCACHE[r["case_id"]]) for r in SCORED}
same = [c for c in BEFORE if BEFORE[c] != dec.BASE[c]]
out(f"fresh run equals the import-time dec.BASE for all scored requests: {len(same) == 0} (differing: {len(same)})")
off = {r["case_id"]: new_plan(r, False) for r in SCORED}
out(f"code/solver with the all-or-nothing rows off equals the decisions.py plans: differing {len([c for c in off if off[c] != BEFORE[c]])}")
p, h = save(BEFORE, BEFORE_PATH)
out(f"saved {len(BEFORE)} plans to {p.as_posix()}  sha256 {h}")

# ------------------------------------------------------------------ STEP 4
H("STEP 4. Plans after Fix A (all-or-nothing rows on), saved for all scored requests")
STATUS.clear()
AFTER = {r["case_id"]: new_plan(r, True) for r in SCORED}
p, h = save(AFTER, AFTER_PATH)
out(f"saved {len(AFTER)} plans to {p.as_posix()}  sha256 {h}")

# ------------------------------------------------------------------ STEP 5
H("STEP 5. Diff of the two files (read back from disk)")
fb = {x["case_id"]: x for x in json.loads(Path(BEFORE_PATH).read_text(encoding="utf-8"))}
fa = {x["case_id"]: x for x in json.loads(Path(AFTER_PATH).read_text(encoding="utf-8"))}
out(f"case_ids in before: {len(fb)}; after: {len(fa)}; same set: {set(fb) == set(fa)}")
diff = sorted([c for c in fb if fb[c] != fa[c]], key=num)
for c in diff:
    f = lambda x: "; ".join(f"{a['ad_id']}/{a['scope_id']}=${a['allocation_usd']:.0f}" for a in x["allocations"])
    out(f"  {c:9s} BEFORE {f(fb[c]):45s} unalloc ${fb[c]['unallocated_usd']:.0f}   |   AFTER {f(fa[c]):28s} unalloc ${fa[c]['unallocated_usd']:.0f}")
out(f"differing case_ids: {len(diff)} {diff}")
if sorted(diff, key=num) != sorted(EXPECTED, key=num):
    stop(f"differing list is not the expected 10: extra={sorted(set(diff) - set(EXPECTED))} missing={sorted(set(EXPECTED) - set(diff))}")
out("CHECK 5: exactly the 10 expected case_ids differ: OK")

# ------------------------------------------------------------------ STEP 6
H("STEP 6. Synthetic cases for the all-or-nothing constraint")
out(f"scipy version: {scipy.__version__}")
out(f"import path used by the pipeline: `from solver import solve_rows` with code/ on sys.path -> "
    f"{Path(solver.__file__).resolve().as_posix()} -> {Path(milp_mod.__file__).resolve().as_posix()}")
out(f"solver call: scipy.optimize.milp from {Path(scipy.optimize.__file__).resolve().parent.as_posix()}")
INF = float("inf")
R1 = dict(ad="ad_1", scope="scope_1", w=2.0, acap=150.0, scap=INF, indiv=150.0)   # all-or-nothing, $150, best efficiency
R2 = dict(ad="ad_2", scope="scope_2", w=1.0, acap=100.0, scap=INF, indiv=None)    # ordinary, cap $100
cases = [
    ("S1 budget 200, indivisible row fits", [R1, R2], 200,
     [("ad_1", "scope_1", 150.0), ("ad_2", "scope_2", 50.0)], 0.0,
     "the full $150 block is taken and the other $50 goes to the ordinary row"),
    ("S2 budget 149, indivisible row too big for the budget by $1", [R1, R2], 149,
     [("ad_2", "scope_2", 100.0)], 49.0,
     "the best-efficiency row is skipped instead of being booked at $149; $49 stays unallocated"),
    ("S3 budget 150, indivisible row fits the budget exactly", [R1, R2], 150,
     [("ad_1", "scope_1", 150.0)], 0.0,
     "exact fit: the row is booked in full and nothing is left for the ordinary row"),
    ("S4 (extra) budget 300, scope cap $100 is below the $150 booking", [dict(R1, scap=100.0), R2], 300,
     [("ad_2", "scope_2", 100.0)], 200.0,
     "the booking does not fit the scope room, so it is skipped; it is not booked partly"),
]
fails = 0
for name, rows, budget, want_a, want_u, tests in cases:
    got_a, got_u = solve_rows(rows, budget)
    ok = got_a == want_a and abs(got_u - want_u) < 1e-9
    fails += not ok
    out(f"{name}")
    out(f"   tests: {tests}")
    out(f"   inputs: budget={budget}; rows=" + "; ".join(
        f"{r['ad']}/{r['scope']} w={r['w']} indiv={r['indiv']} acap={r['acap']} scap={r['scap']}" for r in rows))
    out(f"   expected: {want_a} unallocated {want_u}")
    out(f"   actual:   {got_a} unallocated {got_u}   {'OK' if ok else 'MISMATCH'}")
out(f"synthetic cases passed: {len(cases) - fails} of {len(cases)}")
if fails:
    stop("synthetic case failed")

# ------------------------------------------------------------------ STEP 7
H("STEP 7. Leftover budget in the 10 changed requests: is there a better plan?")
out("method: exact integer-dollar dynamic programme, independent of the MILP. For each scope it builds best value for every "
    "spend 0..budget over that scope's rows (all-or-nothing rows take 0 or their amount; other rows take any whole-dollar "
    "amount up to their cap), then combines scopes by a knapsack over the budget. It reports the optimum value, and the "
    "largest spend among plans whose value is within 1e-9 of the optimum.")
out("solver status is printed per request. HiGHS 'status 0' means optimal within its default relative gap (mip_rel_gap = 1e-4); "
    "only the dynamic programme below proves exact optimality for these small instances.")


def dp_best(rows, budget):
    B = int(budget)
    NEG = -1e18
    groups = {}
    for r in rows:
        groups.setdefault(r["scope"], []).append(r)
    total = [0.0] + [NEG] * B
    for sc, rs in groups.items():
        cap = min(B, int(rs[0]["scap"])) if rs[0]["scap"] != INF else B
        g = [0.0] + [NEG] * cap
        for r in rs:
            opts = [(r["indiv"], r["w"] * r["indiv"])] if r["indiv"] is not None else \
                   [(x, r["w"] * x) for x in range(1, min(int(r["acap"]) if r["acap"] != INF else B, cap, B) + 1)]
            for v in [*opts]:
                assert float(v[0]).is_integer()
            ng = g[:]
            for s in range(cap + 1):
                if g[s] <= NEG / 2:
                    continue
                for x, val in opts:
                    x = int(x)
                    if s + x <= cap and g[s] + val > ng[s + x]:
                        ng[s + x] = g[s] + val
            g = ng
        nt = [NEG] * (B + 1)
        for s in range(B + 1):
            if total[s] <= NEG / 2:
                continue
            for t in range(len(g)):
                if g[t] > NEG / 2 and s + t <= B and total[s] + g[t] > nt[s + t]:
                    nt[s + t] = total[s] + g[t]
        total = nt
    best = max(total)
    spend = max(s for s in range(B + 1) if total[s] >= best - 1e-9)
    return best, spend


better = 0
for cid in EXPECTED:
    req = next(r for r in SCORED if r["case_id"] == cid)
    rows = rows_for(req, True)
    plan, un = AFTER[cid]
    val = sum(next(x for x in rows if x["ad"] == a and x["scope"] == s)["w"] * amt for a, s, amt in plan)
    spent = sum(a[2] for a in plan)
    best, best_spend = dp_best(rows, dec.fnum(req["budget_usd"]))
    st = STATUS.get(cid, [])
    unused_rows = [(x["ad"], x["scope"], x["indiv"] if x["indiv"] is not None else min(x["acap"], x["scap"]))
                   for x in rows if (x["ad"], x["scope"]) not in {(a, s) for a, s, _ in plan}]
    verdict = "no better plan found" if abs(best - val) < 1e-9 and best_spend == spent else \
        f"BETTER PLAN EXISTS: value {best} spend {best_spend}"
    better += verdict != "no better plan found"
    out(f"{cid:9s} budget=${dec.fnum(req['budget_usd']):.0f} plan={plan} unallocated=${un:.0f} solver_status={st}")
    out(f"          plan value={val:.6f}; dp optimum={best:.6f}; max spend among optimal plans={best_spend}; "
        f"unfunded fundable rows (ad, scope, largest booking): {unused_rows}")
    out(f"          -> {verdict}")
out(f"requests with a better plan: {better} of {len(EXPECTED)}")

# ------------------------------------------------------------------ STEP 8
H("STEP 8. NULL-cap allocation count before and after Fix A (scored requests)")


def nullcap(plans):
    return [(cid, a, s, amt) for cid, (al, _) in plans.items() for a, s, amt in al if SC[s]["max_spend_usd"] is None]


nb, na = nullcap(BEFORE), nullcap(AFTER)
out(f"before: {len(nb)} allocations in {len({x[0] for x in nb})} requests")
out(f"after:  {len(na)} allocations in {len({x[0] for x in na})} requests")
removed = sorted(set(nb) - set(na), key=lambda x: (num(x[0]), num(x[1])))
added = sorted(set(na) - set(nb), key=lambda x: (num(x[0]), num(x[1])))
chg_req = sorted({x[0] for x in removed + added}, key=num)
for cid in chg_req:
    rb = [x for x in nb if x[0] == cid]
    ra = [x for x in na if x[0] == cid]
    out(f"  {cid}: NULL-cap count {len(rb)} -> {len(ra)}; removed {[x[1:] for x in removed if x[0] == cid]}; "
        f"added {[x[1:] for x in added if x[0] == cid]}")
out(f"removed allocations in total: {len(removed)}; added: {len(added)}; before - after = {len(nb) - len(na)}")
out(f"difference equals the 6 missing from 75 -> 69: {len(nb) == 75 and len(na) == 69 and len(removed) - len(added) == 6}")
out(f"requests with a NULL-cap allocation: before {len({x[0] for x in nb})}, after {len({x[0] for x in na})} "
    f"(the request count stays the same when each changed request keeps at least one NULL-cap allocation)")
out("\nDone.")
