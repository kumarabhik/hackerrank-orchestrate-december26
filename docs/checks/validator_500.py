"""Block 4d step 11: run the planted I11 test and the full validator (I1-I11) on all 500 new scored plans.

The plans are built in memory by the pipeline (evidence pack -> solver with shared caps -> writer cells), gate-free,
as in plans_after_textcap_<stamp>.json. Nothing is written to output.csv. No API call.
Run: python -B -I docs/checks/validator_500.py      Writes docs/checks/validator_500_<stamp>.txt (new file).
"""
import io
import sys
import unittest
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from solver.allocate import plan_request  # noqa: E402
from validator import CHECKS, validate_row  # noqa: E402
from writer import build_row  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"validator_500_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
out("checks: " + ", ".join(n for n, _ in CHECKS))
buf = io.StringIO()
res = unittest.TextTestRunner(stream=buf, verbosity=2).run(
    unittest.defaultTestLoader.discover(str(ROOT / "code" / "validator"), pattern="test_validator.py"))
for l in buf.getvalue().rstrip().splitlines():
    out("   " + l)
out(f"validator tests: {res.testsRun} run, {len(res.failures)} failures, {len(res.errors)} errors")

ds = Dataset()
fails = Counter()
n = 0
for r in ds.requests("marketing_requests.csv"):
    t = candidates(ds, r)
    row = build_row(ds, r, t, plan_request(r, t))
    for x in validate_row(r, row, ds, t):
        n += 1
        if not x.ok:
            fails[x.name] += 1
            out(f"   FAIL {x.case_id} {x.name}: {x.detail}")
out(f"validator on the 500 new scored plans: {n} checks (500 x {len(CHECKS)}); failures: {sum(fails.values())} {dict(fails)}")
ok = res.wasSuccessful() and not fails
out("VALIDATOR 500: " + ("PASS" if ok else "FAIL"))
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
