"""Block 4 step 3: verdict counts on the 37 samples before and after the label change, and every label change.

"Before" is read from an existing evaluator output file (not re-run). "After" is a fresh run of the changed
evaluator on the same sample writer CSV. Run:
  python -B -I docs/checks/evaluator_label_diff.py <before.txt> <sample_writer.csv>
Writes docs/checks/evaluator_label_diff_<stamp>.txt (new file each run). No API call.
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
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "code" / "evaluation"))
from evaluator import evaluate  # noqa: E402
from evidence import Dataset  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"evaluator_label_diff_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


before_file, draft = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
before = {}
for line in before_file.read_text(encoding="utf-8").splitlines():
    m = re.match(r"^(case_\d+)\s+(PASS|PENDING|WARN|FAIL)\s+(.*)$", line)
    if m:
        before[m.group(1)] = (m.group(2), m.group(3))
ds = Dataset()
reqs = {r["case_id"]: r for r in ds.requests("sample_marketing_requests.csv")}
worked = ds.sample_output()
with open(draft, encoding="utf-8", newline="") as f:
    rows = list(csv.DictReader(f))
after = {}
for row in rows:
    v = evaluate(ds, reqs[row["case_id"]], row, expected=worked.get(row["case_id"]))
    after[v.case_id] = (v.verdict, v.reason)
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
out(f"before: {before_file.relative_to(ROOT).as_posix()}  after: fresh run on {draft.relative_to(ROOT).as_posix()}")
cb, ca = Counter(v[0] for v in before.values()), Counter(v[0] for v in after.values())
out(f"BEFORE (37 samples): PASS {cb['PASS']}, PENDING {cb['PENDING']}, WARN {cb['WARN']}, FAIL {cb['FAIL']}")
out(f"AFTER  (37 samples): PASS {ca['PASS']}, PENDING {ca['PENDING']}, WARN {ca['WARN']}, FAIL {ca['FAIL']}")
changes = [(c, before[c], after[c]) for c in after if c in before and before[c][0] != after[c][0]]
out(f"label changes: {len(changes)}")
for c, b, a in sorted(changes, key=lambda x: int(x[0].split("_")[1])):
    out(f"   {c:9s} {b[0]} -> {a[0]}   before: {b[1]}   |   after: {a[1]}")
out(f"cases in both files: {len(set(before) & set(after))} of {len(after)}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
