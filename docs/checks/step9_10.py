"""Block 2a.5 step 9 (history window of the 5 flagged rows) and step 10 (rationale text on real rows).

Run: python -B -I docs/checks/step9_10.py > docs/checks/step9_10_output.txt
"""
import contextlib
import importlib.util
import io
import json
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
from solver.flags import rationale_flags  # noqa: E402
from solver.rationale import build_rationale  # noqa: E402

REQ = {r["case_id"]: r for r in dec.SCORED}
after = {x["case_id"]: x for x in json.loads(Path("docs/checks/plans_after_fixA.json").read_text(encoding="utf-8"))}
flagged = json.loads(Path("docs/checks/fix_b_flags.json").read_text(encoding="utf-8"))
print("=" * 78 + "\nSTEP 9. Deliveries behind the historical spend of the flagged rows\n" + "=" * 78)
all_ok = True
for f in sorted(flagged, key=lambda x: dec.num(x["case_id"])):
    cid, ad, sc = f["case_id"], f["ad"], f["scope"]
    as_of = REQ[cid]["as_of"]
    ds = sorted((d for d in ch.D_BY_SC[sc] if d["ad_id"] == ad), key=lambda d: d["delivery_date"])
    used = [d for d in ds if d["delivery_date"] <= as_of]
    skipped = [d for d in ds if d["delivery_date"] > as_of]
    spend = sum(d["spend_usd"] for d in used)
    c = next(c for c in dec.TCACHE[cid] if c["ad"] == ad and c["scope"] == sc)
    funded = next(a["allocation_usd"] for a in after[cid]["allocations"] if a["ad_id"] == ad and a["scope_id"] == sc)
    print(f"\n{cid} {ad} {sc}: as_of={as_of}; funded=${funded:.0f}")
    for d in used:
        print(f"   used     {d['delivery_id']:14s} delivery_date={d['delivery_date']} spend=${d['spend_usd']:.2f}  <= as_of: {d['delivery_date'] <= as_of}")
    for d in skipped:
        print(f"   EXCLUDED {d['delivery_id']:14s} delivery_date={d['delivery_date']} spend=${d['spend_usd']:.2f}  (after as_of)")
    ok = all(d["delivery_date"] <= as_of for d in used) and abs(spend - c["spend"]) < 1e-9
    all_ok &= ok
    print(f"   deliveries used: {len(used)}; excluded after as_of: {len(skipped)}; pooled spend recomputed ${spend:.2f}; "
          f"spend in candidate table ${c['spend']:.2f}; ratio {funded / spend:.2f} (saved ratio {f['ratio']}); "
          f"all used dates on or before as_of: {all(d['delivery_date'] <= as_of for d in used)}; table matches: {abs(spend - c['spend']) < 1e-9}")
print("\nSTEP 9 RESULT:", "every delivery date used is on or before as_of, ratios unchanged" if all_ok else "PROBLEM, see above")

print("\n" + "=" * 78 + "\nSTEP 10. Rationale text on real rows (code/solver/rationale.py)\n" + "=" * 78)
f0 = next(f for f in flagged if f["case_id"] == "case_74")
print("flagged row   :", build_rationale(f0["ad"], f0["scope"], f0["funded"], scope_max_spend=None, historical_spend_usd=f0["history"]))
# an unflagged NULL-cap row: first allocation into a NULL-cap scope with ratio <= 1
done = False
for cid, p in after.items():
    for a in p["allocations"]:
        if ch.SC[a["scope_id"]]["max_spend_usd"] is None:
            c = next(c for c in dec.TCACHE[cid] if c["ad"] == a["ad_id"] and c["scope"] == a["scope_id"])
            if not rationale_flags(None, a["allocation_usd"], c["spend"]):
                print(f"unflagged row : ({cid}, funded ${a['allocation_usd']:.0f}, history ${c['spend']:.2f}, ratio {a['allocation_usd'] / c['spend']:.2f})",
                      build_rationale(a["ad_id"], a["scope_id"], a["allocation_usd"], scope_max_spend=None, historical_spend_usd=c["spend"]))
                done = True
                break
    if done:
        break
print("output.csv is NOT written in this block: the flag exists in code (flags.py, rationale.py) and in "
      "docs/checks/fix_b_flags.json, but it is not in the deliverable yet.")
