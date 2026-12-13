"""Block 4d step 12: evaluator verdicts before and after the shared-cap change.

Samples: "after" = the evaluator on the newest sample writer CSV; "before" = the counts recorded in
evaluator_label_diff_20261213T052011Z.txt (AFTER line, the last run before this block).
Scored 500: two drafts are written to docs/checks/ (never output.csv): "before" solves without the shared-cap
constraint (the pre-block solver path), "after" with it. Both are evaluated and every verdict change is listed.
No API call. Run: python -B -I docs/checks/evaluator_before_after.py
Writes draft_scored_before_<stamp>.csv, draft_scored_after_<stamp>.csv and evaluator_before_after_<stamp>.txt.
"""
import csv
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "code" / "evaluation"))
from evaluator import evaluate  # noqa: E402
from evidence import Dataset, candidates  # noqa: E402
from solver.allocate import fundable, kind, plan_request  # noqa: E402
from solver.milp import solve_rows  # noqa: E402
from writer import build_row, read_header, write_rows  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
B_CSV, A_CSV = CHK / f"draft_scored_before_{STAMP}.csv", CHK / f"draft_scored_after_{STAMP}.csv"
OUT = CHK / f"evaluator_before_after_{STAMP}.txt"
for p in (B_CSV, A_CSV, OUT):
    if p.exists():
        sys.exit(f"refusing to overwrite {p.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


def counts(vs):
    c = Counter(v.verdict for v in vs.values())
    return f"PASS {c['PASS']}, PENDING {c['PENDING']}, WARN {c['WARN']}, FAIL {c['FAIL']}"


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
ds = Dataset()
worked = ds.sample_output()

# samples
prev = (CHK / "evaluator_label_diff_20261213T052011Z.txt").read_text(encoding="utf-8")
m = re.search(r"AFTER\s+\(37 samples\): (.+)", prev)
out(f"samples BEFORE (recorded, evaluator_label_diff_20261213T052011Z.txt): {m.group(1) if m else 'not found'}")
sw = sorted(CHK.glob("sample_writer_2*.csv"))[-1]
sreq = {r["case_id"]: r for r in ds.requests("sample_marketing_requests.csv")}
with open(sw, encoding="utf-8", newline="") as f:
    srows = list(csv.DictReader(f))
sv = {r["case_id"]: evaluate(ds, sreq[r["case_id"]], r, expected=worked.get(r["case_id"])) for r in srows}
out(f"samples AFTER  (fresh, {sw.name}): {counts(sv)}")

# scored
scored = ds.requests("marketing_requests.csv")
hdr = read_header()
rows_b, rows_a = [], []
for r in scored:
    t = candidates(ds, r)
    if kind(r) == "alternatives":
        pb = plan_request(r, t)
    else:
        pb = solve_rows(fundable(r, t), float(r["budget_usd"]), label=r["case_id"])     # no shared-cap constraint
    rows_b.append(build_row(ds, r, t, pb))
    rows_a.append(build_row(ds, r, t, plan_request(r, t)))
write_rows(B_CSV, rows_b, hdr)
write_rows(A_CSV, rows_a, hdr)
out(f"drafts written: {B_CSV.name}, {A_CSV.name} (500 rows each)")
req = {r["case_id"]: r for r in scored}
vb = {r["case_id"]: evaluate(ds, req[r["case_id"]], r) for r in rows_b}
va = {r["case_id"]: evaluate(ds, req[r["case_id"]], r) for r in rows_a}
out(f"scored BEFORE (no shared-cap constraint): {counts(vb)}")
out(f"scored AFTER  (shared caps as hard constraints): {counts(va)}")
ch = [c for c in va if va[c].verdict != vb[c].verdict]
out(f"verdict changes on the scored set: {len(ch)}")
for c in ch:
    out(f"   {c}: {vb[c].verdict} -> {va[c].verdict}: {va[c].reason}")
fails = [c for c, v in va.items() if v.verdict == "FAIL"]
out(f"scored FAIL verdicts after: {len(fails)} {fails[:10]}")
for c in fails[:5]:
    out(f"   {c}: {va[c].reason}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
