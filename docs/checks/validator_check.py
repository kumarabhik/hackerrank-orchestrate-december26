"""Block 3 steps 12-14: list the validator checks, run the planted-error tests, run the validator on the 37 samples.

Run: python -B -I docs/checks/validator_check.py
Writes docs/checks/validator_check_<stamp>.txt (new file each run). Read-only on dataset/. No API call.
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
from validator import CHECKS, validate_file, validate_row  # noqa: E402
from writer import build_row  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"validator_check_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
out("== STEP 12. Validator checks (docs/DESIGN.md section 3, invariants 1-10)")
for name, what in CHECKS:
    out(f"   {name:40s} {what}")

out("\n== STEP 13. Planted errors (code/validator/test_validator.py)")
buf = io.StringIO()
res = unittest.TextTestRunner(stream=buf, verbosity=2).run(
    unittest.defaultTestLoader.discover(str(ROOT / "code" / "validator"), pattern="test_validator.py"))
for line in buf.getvalue().rstrip().splitlines():
    out("   " + line)
out(f"planted-error tests: {res.testsRun} run, {len(res.failures)} failures, {len(res.errors)} errors")

out("\n== STEP 14. Validator on the 37 sample plans")
ds = Dataset()
fails = Counter()
n = 0
for r in ds.requests("sample_marketing_requests.csv"):
    T = candidates(ds, r)
    row = build_row(ds, r, T, plan_request(r, T))
    for x in validate_row(r, row, ds, T):
        n += 1
        if not x.ok:
            fails[x.name] += 1
            out(f"   FAIL {x.case_id} {x.name}: {x.detail}")
files = sorted((ROOT / "docs" / "checks").glob("sample_writer_2*.csv"))
fx = validate_file(files[-1]) if files else None
out(f"checks run: {n} (37 plans x 10); failures: {sum(fails.values())} {dict(fails)}")
if fx:
    out(f"file check on {files[-1].name}: {fx.name} {'pass' if fx.ok else 'FAIL ' + fx.detail}")
ok = res.wasSuccessful() and not fails and (fx is None or fx.ok)
out("VALIDATOR CHECK: " + ("PASS" if ok else "FAIL"))
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
