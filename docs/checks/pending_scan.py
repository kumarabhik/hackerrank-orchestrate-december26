"""Block 4f step 3: in a 500-row draft, every value whose source is not confirmed must be null (never 0).

Source = the evidence pack (code/evidence) for each scored request; for each eligible candidate row with a pending or
unavailable primary or secondary status, the matching decision_metrics_json entry of the draft is checked: the
primary value, and the secondary value, numerator and denominator. No API call.
Run: python -B -I docs/checks/pending_scan.py <draft.csv>     Writes docs/checks/pending_scan_<stamp>.txt (new file).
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

csv.field_size_limit(10 ** 9)
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"pending_scan_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


draft = Path(sys.argv[1])
with open(draft, encoding="utf-8", newline="") as f:
    rows = {r["case_id"]: r for r in csv.DictReader(f)}
ds = Dataset()
c = Counter()
bad = []
for r in ds.requests("marketing_requests.csv"):
    ms = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in json.loads(rows[r["case_id"]]["decision_metrics_json"])}
    for x in candidates(ds, r):
        if x["elig"] != 1:
            continue
        m = ms.get((x["ad"], x["scope"]))
        if m is None:
            c["eligible row missing from the draft"] += 1
            bad.append((r["case_id"], x["ad"], x["scope"], "row missing"))
            continue
        checks = []
        if x["ps"] != "confirmed":
            checks.append(("primary.value", m["primary"]["value"]))
        if x["ss"] != "confirmed":
            checks += [("secondary.value", m["secondary"]["value"]), ("secondary.numerator", m["secondary"].get("numerator")),
                       ("secondary.denominator", m["secondary"].get("denominator"))]
        for name, v in checks:
            c["pending source values"] += 1
            if v is None:
                c["written as null"] += 1
            elif v == 0:
                c["written as 0"] += 1
                bad.append((r["case_id"], x["ad"], x["scope"], f"{name} = 0"))
            else:
                c["written as another value"] += 1
                bad.append((r["case_id"], x["ad"], x["scope"], f"{name} = {v}"))
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}; draft: {draft.name}")
for k in ("pending source values", "written as null", "written as 0", "written as another value",
          "eligible row missing from the draft"):
    out(f"{k}: {c[k]}")
for b in bad[:20]:
    out(f"   {b}")
ok = c["written as 0"] == 0 and c["written as another value"] == 0 and c["eligible row missing from the draft"] == 0
out("PENDING SCAN: " + ("PASS" if ok else "FAIL"))
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
