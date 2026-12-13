"""Block 2a.5 step 1: check the ORIGINAL 136-hash baseline, and the mtimes of the 11 files it lacks.

  python -B -I docs/checks/step1_baseline.py
"""
import hashlib
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "docs" / "checks" / "protected_sha256_kiro_start.txt"
EXTRA = ["docs/CHALLENGE.md", "docs/checks/challenge.py", "docs/checks/challenge_output.txt",
         "docs/checks/decisions.py", "docs/checks/decisions_output.txt", "docs/checks/finalise.py",
         "docs/checks/finalise_output.txt", "docs/checks/verify_dataset.py", "docs/checks/verify_output.txt",
         "docs/checks/provider_smoke.py", "docs/checks/provider_tests_output.txt"]

now = datetime.now(timezone.utc)
print("clock now (UTC):", now.strftime("%Y-%m-%dT%H:%M:%SZ"))

# the session-start time as written by the clock command when the entry was appended
log = (ROOT / "log.txt").read_text(encoding="utf-8")
starts = re.findall(r"^## \[([^\]]+)\] SESSION START", log, re.M)
print("SESSION START headings in log.txt:", starts)
kiro_start = datetime.strptime(starts[-1], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
print("Kiro session start used for comparison:", starts[-1], "(written by Get-Date ToUniversalTime in block 1)")

print("\n-- original baseline (136 hashes) vs current files")
n = bad = 0
for line in V1.read_text(encoding="utf-8").splitlines():
    h, name = line.split("  ", 1)
    n += 1
    p = ROOT / name
    if not p.exists():
        bad += 1
        print("MISSING", name)
    elif hashlib.sha256(p.read_bytes()).hexdigest() != h:
        bad += 1
        print("MISMATCH", name)
print(f"checked={n} mismatched_or_missing={bad}")
print("ORIGINAL BASELINE:", "ALL MATCH" if bad == 0 else "PROBLEM")

print("\n-- the 11 files missing from that baseline: last-modified time vs Kiro session start")
before = 0
for name in EXTRA:
    m = datetime.fromtimestamp((ROOT / name).stat().st_mtime, timezone.utc)
    ok = m < kiro_start
    before += ok
    print(f"{m.strftime('%Y-%m-%dT%H:%M:%SZ')}  {'before' if ok else 'AFTER '}  session start  {name}")
print(f"modified before the Kiro session start: {before} of {len(EXTRA)}")
print("NOTE: an mtime before the session start shows no edit by this session; it cannot show the content equals the "
      "pre-session content, because no earlier hash of these 11 files exists.")
