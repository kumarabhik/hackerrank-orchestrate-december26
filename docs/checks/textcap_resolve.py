"""Block 4d steps 7-10: re-solve all 500 scored requests with the shared-cap constraint (gate-free, as in
plans_after_fixA.json), check every cap, the solver status of every solve, the 37 samples, and determinism.

Read-only on dataset/. No API call. Run: python -B -I docs/checks/textcap_resolve.py
Writes docs/checks/plans_after_textcap_<stamp>.json and docs/checks/textcap_resolve_<stamp>.txt (new files).
"""
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
import scipy  # noqa: E402
from evidence import Dataset, candidates  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from solver.textcaps import shared_cap  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
PLANS_OUT = ROOT / "docs" / "checks" / f"plans_after_textcap_{STAMP}.json"
OUT = ROOT / "docs" / "checks" / f"textcap_resolve_{STAMP}.txt"
for p in (PLANS_OUT, OUT):
    if p.exists():
        sys.exit(f"refusing to overwrite {p.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}; scipy {scipy.__version__}")
ds = Dataset()
scored, sample = ds.requests("marketing_requests.csv"), ds.requests("sample_marketing_requests.csv")
T = {r["case_id"]: candidates(ds, r) for r in scored + sample}
STATUS = []


def solve_all(reqs, log=True):
    res = {}
    for r in reqs:
        cid = r["case_id"]
        res[cid] = plan_request(r, T[cid], status_log=(lambda c, m, cid=cid: STATUS.append((cid, c, m))) if log else None)
    return res


run1 = solve_all(scored)
before = {x["case_id"]: x for x in json.loads((ROOT / "docs/checks/plans_after_fixA.json").read_text(encoding="utf-8"))}


def as_list(p):
    return [(a["ad_id"], a["scope_id"], float(a["allocation_usd"])) for a in p["allocations"]], float(p["unallocated_usd"])


changed = sorted([c for c in run1 if (sorted(run1[c][0]), round(run1[c][1], 2)) != (sorted(as_list(before[c])[0]), round(as_list(before[c])[1], 2))],
                 key=lambda c: int(c.split("_")[1]))
out("\n== STEP 7. Re-solve all 500 scored requests")
out(f"plans changed vs docs/checks/plans_after_fixA.json: {len(changed)} {changed}")
out(f"   {'case_id':9s} {'cap':>6s} {'before':>7s} {'after':>6s}  covered-ad spend after  result")
capped = [r for r in scored if shared_cap(r)]
ok_all = True
for r in capped:
    c = shared_cap(r)
    cid = r["case_id"]
    b_tot = sum(a[2] for a in as_list(before[cid])[0] if a[0] in c.ads)
    a_tot = sum(a[2] for a in run1[cid][0] if a[0] in c.ads)
    ok = a_tot <= c.amount + 1e-9
    ok_all &= ok
    out(f"   {cid:9s} {c.amount:6g} {b_tot:7g} {a_tot:6g}  {'changed' if cid in changed else 'same   '}  "
        f"{'at or below the cap' if ok else 'OVER THE CAP'}{'  (was over)' if b_tot > c.amount + 1e-9 else ''}")
was_over = [r["case_id"] for r in capped if sum(a[2] for a in as_list(before[r["case_id"]])[0] if a[0] in shared_cap(r).ads)
            > shared_cap(r).amount + 1e-9]
out(f"requests with a shared cap: {len(capped)}; were over before: {len(was_over)} {was_over}; "
    f"all at or below the cap now: {ok_all}")
out(f"changed plans outside the capped requests: {[c for c in changed if c not in {r['case_id'] for r in capped}]}")

out("\n== STEP 8. Solver status of every solve (objective solve and tie-order solve per request)")
st = Counter((c, m.split('.')[0]) for _, c, m in STATUS)
out(f"solves: {len(STATUS)}; statuses: {dict(st)}")
bad = [(cid, c, m) for cid, c, m in STATUS if c != 0]
out(f"non-optimal solves: {len(bad)} {bad[:5]}")
alt = [r["case_id"] for r in scored if not any(cid == r["case_id"] for cid, _, _ in STATUS) and run1[r["case_id"]][0]]
out(f"requests solved by the alternatives MILP (status checked inside it, raises on non-optimal): {len(alt)}")

out("\n== STEP 9. The 37 samples")
sout = ds.sample_output()
sp = solve_all(sample, log=False)
miss = []
for r in sample:
    e = sorted((x["ad_variant_id"], x["scope"]["scope_id"], round(float(x["allocation_usd"]), 2))
               for x in json.loads(sout[r["case_id"]]["allocations_json"]))
    if sorted(sp[r["case_id"]][0]) != e or abs(sp[r["case_id"]][1] - float(sout[r["case_id"]]["unallocated_budget_usd"])) > 0.005:
        miss.append(r["case_id"])
out(f"sample allocations: {len(sample) - len(miss)}/{len(sample)} {miss}")
out(f"samples with a shared cap (so this rule is not exercised by the samples): {sum(1 for r in sample if shared_cap(r))}")

out("\n== STEP 10. Determinism")
run2 = solve_all(scored, log=False)
diff = [c for c in run1 if run1[c] != run2[c]]
out(f"requests that differ between run 1 and run 2: {len(diff)} {diff[:5]}")

PLANS_OUT.write_text(json.dumps([{"case_id": r["case_id"],
                                  "allocations": [{"ad_id": a, "scope_id": s, "allocation_usd": v} for a, s, v in run1[r["case_id"]][0]],
                                  "unallocated_usd": run1[r["case_id"]][1]} for r in scored], indent=1) + "\n",
                     encoding="utf-8", newline="\n")
out(f"\nsaved: {PLANS_OUT.relative_to(ROOT).as_posix()}")
ok = ok_all and not bad and not miss and not diff
out("TEXT-CAP RESOLVE: " + ("PASS" if ok else "FAIL"))
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"written: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
