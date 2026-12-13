"""Block 3 step 11: write the 37 sample rows with code/writer and compare the solver-producible fields with
dataset/sample_output.csv: allocations_json, unallocated_budget_usd, decision_metrics_json.

Writes docs/checks/sample_writer_<stamp>.csv and docs/checks/sample_writer_check_<stamp>.txt (new files each run).
Run: python -B -I docs/checks/sample_writer_check.py      Read-only on dataset/. No API call.
"""
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from writer import build_row, read_header, write_rows  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
CSV_OUT = ROOT / "docs" / "checks" / f"sample_writer_{STAMP}.csv"
OUT = ROOT / "docs" / "checks" / f"sample_writer_check_{STAMP}.txt"
for p in (CSV_OUT, OUT):
    if p.exists():
        sys.exit(f"refusing to overwrite {p.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


def close(a, b):
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 0.011
    return a == b


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
ds = Dataset()
sample, sout = ds.requests("sample_marketing_requests.csv"), ds.sample_output()
rows_out = []
for r in sample:
    T = candidates(ds, r)
    rows_out.append(build_row(ds, r, T, plan_request(r, T)))
write_rows(CSV_OUT, rows_out, read_header())
out(f"wrote {len(rows_out)} rows to {CSV_OUT.relative_to(ROOT).as_posix()}")
with open(CSV_OUT, encoding="utf-8", newline="") as f:
    got = {x["case_id"]: x for x in csv.DictReader(f)}

mism = []
c = Counter()
order_diff, extra_fields = [], Counter()
for r in sample:
    cid = r["case_id"]
    g, e = got[cid], sout[cid]
    ga = sorted((a["ad_variant_id"], a["scope"]["scope_id"], a["allocation_usd"]) for a in json.loads(g["allocations_json"]))
    ea = sorted((a["ad_variant_id"], a["scope"]["scope_id"], a["allocation_usd"]) for a in json.loads(e["allocations_json"]))
    c["allocations_json ok"] += ga == ea
    if ga != ea:
        mism.append((cid, "allocations_json", ga, ea))
    uok = abs(float(g["unallocated_budget_usd"]) - float(e["unallocated_budget_usd"])) < 0.005
    c["unallocated_budget_usd ok"] += uok
    if not uok:
        mism.append((cid, "unallocated_budget_usd", g["unallocated_budget_usd"], e["unallocated_budget_usd"]))
    gm = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in json.loads(g["decision_metrics_json"])}
    em_list = json.loads(e["decision_metrics_json"])
    em = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in em_list}
    if set(gm) != set(em):
        mism.append((cid, "decision_metrics rows", sorted(set(gm) - set(em)), sorted(set(em) - set(gm))))
    if [k for k in gm] != [(m["ad_variant_id"], m["scope"]["scope_id"]) for m in em_list]:
        order_diff.append(cid)
    for k, m in em.items():
        gr = gm.get(k)
        if gr is None:
            continue
        c["metric rows compared"] += 1
        bad = []
        for fld in ("spend_usd", "qualifying_outcomes"):
            if fld in m and not close(gr.get(fld), m[fld]):
                bad.append(fld)
        for part in ("primary", "secondary"):
            for fld, ev in m[part].items():
                if not close(gr[part].get(fld), ev):
                    bad.append(f"{part}.{fld}")
            for fld in set(gr[part]) - set(m[part]):
                extra_fields[f"{part}.{fld}"] += 1
        for fld in set(gr) - set(m):
            extra_fields[fld] += 1
        if bad:
            mism.append((cid, f"decision_metrics {k}", bad, ""))
        else:
            c["metric rows equal on every sample field"] += 1
for k, v in c.items():
    out(f"{k}: {v}")
out(f"MISMATCHES in solver-producible fields: {len(mism)}")
for m in mism:
    out(f"   {m}")
out(f"row order differs from the sample (ordering is not a content field): {len(order_diff)} {order_diff}")
out(f"fields we write that a sample row does not carry (not mismatches): {dict(extra_fields)}")
out("SAMPLE WRITER CHECK: " + ("PASS" if not mism else "FAIL"))
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if not mism else 1)
