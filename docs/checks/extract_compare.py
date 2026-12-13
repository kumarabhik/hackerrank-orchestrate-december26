"""Block 4b steps 6-7: compare the extractor output with the expected values. No API call.

Step 6: the six self-check requests; expected per-ad values come from self_check_expected_<stamp>.json.
Step 7: case_28 and case_636 against their worked answers in dataset/sample_output.csv. Only fields the worked
answer can confirm are scored:
- test price: per-arm price = estimated_cost_usd / number of arms of each proposed comparison with a cost;
  none when the worked answer has no priced comparison;
- per-ad values: none unless the worked answer states one (neither sample does);
- ordering "rollout first": the worked answer's available_for_test_usd = budget - rollout means rollout is booked
  before the test; scored only where the worked answer has available_for_test_usd.
Fields the worked answer cannot confirm are printed as "not checkable", not as a match.
Run: python -B -I docs/checks/extract_compare.py <extract_run.json> <self_check_expected.json>
Writes docs/checks/extract_compare_<stamp>.txt (new file each run).
"""
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
csv.field_size_limit(10 ** 9)
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"extract_compare_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


def num(x):
    return float(str(x).replace("$", ""))


run = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
exp = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))["cases"]
res = {r["case_id"]: r for r in run["results"]}
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
out(f"extract run: {Path(sys.argv[1]).name}; expected: {Path(sys.argv[2]).name}")

out("\n== STEP 6. Self-check: per-ad values")
n_ok = 0
for cid, e in exp.items():
    want = sorted((v["ad_id"], num(v["value_usd"])) for v in e["per_ad_values"])
    r = res.get(cid)
    got = sorted((v["ad_id"], num(v["value_usd"])) for v in r["directives"]["per_ad_values"]) if r else None
    ok = r is not None and r["status"] == "ok" and got == want
    n_ok += ok
    tail = "" if r is None else f"  (status {r['status']}, rejected {len(r['rejected'])})"
    out(f"   {cid:9s} expected {want}  extracted {got}  -> {'match' if ok else 'MISMATCH'}{tail}")
    if r and r["directives"].get("effective_date"):
        out(f"             effective date extracted: {r['directives']['effective_date'].get('date')}")
out(f"self-check: {n_ok} of {len(exp)} match")

out("\n== STEP 7. Samples against their worked answers")
with open(ROOT / "dataset" / "sample_output.csv", encoding="utf-8", newline="") as f:
    worked = {x["case_id"]: x for x in csv.DictReader(f)}
with open(ROOT / "dataset" / "sample_marketing_requests.csv", encoding="utf-8", newline="") as f:
    sreq = {x["case_id"]: x for x in csv.DictReader(f)}
scored = matched = 0
mismatches = []
for cid in ("case_28", "case_636"):
    r, w = res[cid], worked[cid]
    d = r["directives"]
    comps = json.loads(w["comparisons_json"])
    priced = [c for c in comps if c.get("status") == "proposed" and c.get("estimated_cost_usd") is not None]
    exp_price = sorted({round(float(c["estimated_cost_usd"]) / len(c["arms"]), 2) for c in priced})
    got_price = sorted({round(num(t["amount_usd_per_arm"]), 2) for t in d["test_prices"] if "amount_usd_per_arm" in t}
                       | {round(num(t["amount_usd"]), 2) for t in d["test_prices"] if t.get("unit") == "per arm"}
                       | {round(num(t["amount_usd"]) / 2, 2) for t in d["test_prices"] if t.get("unit") == "total"})
    rows = [("test price per arm (USD)", exp_price, got_price, True),
            ("per-ad values", [], sorted((v["ad_id"], num(v["value_usd"])) for v in d["per_ad_values"]), True)]
    avail = [c.get("available_for_test_usd") for c in comps if c.get("available_for_test_usd") is not None]
    if avail:
        rows.append(("ordering: rollout booked before the test", True,
                     any("first" in o["quote"].lower() and "book" in o["quote"].lower() for o in d["ordering"]), True))
    rows.append(("extra gates", "not checkable from the worked answer", [g["quote"] for g in d["gates"]], False))
    out(f"   {cid}: status {r['status']}; rejected {r['rejected']}")
    for fld, e_v, g_v, checkable in rows:
        if checkable:
            scored += 1
            ok = e_v == g_v
            matched += ok
            if not ok:
                mismatches.append((cid, fld, e_v, g_v))
            out(f"      {fld:42s} expected {e_v}  extracted {g_v}  -> {'match' if ok else 'MISMATCH'}")
        else:
            out(f"      {fld:42s} expected: {e_v}; extracted {g_v}")
out(f"samples: {matched} of {scored} checkable fields match; mismatches: {len(mismatches)}")
for m in mismatches:
    out(f"   MISMATCH {m[0]} {m[1]}: expected {m[2]}, extracted {m[3]}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
