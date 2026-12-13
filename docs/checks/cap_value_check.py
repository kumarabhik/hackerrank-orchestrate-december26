"""Block 4f step 1: for each shared-cap request, the older and newer cap sentences with their dates, the cap the solver
used (code/solver/textcaps.shared_cap, the value plan_request passes to the MILP), and the cap the newer sentence
states. Read-only; no API call.
Run: python -B -I docs/checks/cap_value_check.py      Writes docs/checks/cap_value_check_<stamp>.txt (new file).
"""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset  # noqa: E402
from solver.textcaps import shared_cap  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"cap_value_check_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


SENT = re.compile(r"[^.?!]+[.?!]?")
DATED = re.compile(r"shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$(\d+(?:\.\d+)?)", re.I)
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
mism = n = 0
for r in Dataset().requests("marketing_requests.csv"):
    sents = sorted(((DATED.search(s).group(1), float(DATED.search(s).group(2)), s.strip())
                    for s in SENT.findall(r["question"]) if DATED.search(s)))
    if not sents:
        continue
    n += 1
    older, newer = sents[0], sents[-1]
    used = shared_cap(r)
    used_v = used.amount if used else None
    ok = used_v == newer[1] and newer[0] <= r["as_of"]
    mism += not ok
    out(f"{r['case_id']} (as_of {r['as_of']}): {'match' if ok else 'MISMATCH'}")
    out(f"   older  {older[0]}: {older[2]}")
    out(f"   newer  {newer[0]}: {newer[2]}")
    out(f"   cap used by the solver: {used_v}; cap stated in the newer sentence: {newer[1]}; "
        f"newer sentence in force at as_of: {newer[0] <= r['as_of']}")
out(f"requests: {n}; match: {n - mism}; mismatch: {mism}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if mism == 0 else 1)
