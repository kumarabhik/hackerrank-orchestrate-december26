"""Block 4c: do the current plans respect the "shared cap" stated in the question text? No API call.

For each scored request whose question says "The shared cap published and effective on DATE was/is $X", the cap in
force at as_of is the latest such sentence with DATE <= as_of. It is compared with the total allocation in the saved
post-Fix-A plans (docs/checks/plans_after_fixA.json) and with the scope max_spend values in case_scopes.
Run: python -B -I docs/checks/text_cap_check.py      Writes docs/checks/text_cap_check_<stamp>.txt (new file).
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"text_cap_check_{STAMP}.txt"
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


CAP = re.compile(r"shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$(\d+(?:\.\d+)?)", re.I)
ds = Dataset()
plans = {x["case_id"]: x for x in json.loads((ROOT / "docs/checks/plans_after_fixA.json").read_text(encoding="utf-8"))}
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
over = n = 0
for r in ds.requests("marketing_requests.csv"):
    caps = sorted(CAP.findall(r["question"]))
    if not caps:
        continue
    n += 1
    inforce = [c for c in caps if c[0] <= r["as_of"]]
    cap = float(inforce[-1][1]) if inforce else None
    p = plans[r["case_id"]]
    total = sum(a["allocation_usd"] for a in p["allocations"])
    scopes = sorted({a["scope_id"] for a in p["allocations"]})
    scope_caps = {s: ds.scopes[s]["max_spend_usd"] for s in scopes}
    bad = cap is not None and total > cap + 1e-9
    over += bad
    out(f"{r['case_id']:9s} as_of {r['as_of']} text caps {caps} -> in force {cap}; budget {r['budget_usd']}; "
        f"planned total {total:g}; funded scopes and max_spend {scope_caps}; {'OVER THE TEXT CAP' if bad else 'within'}")
out(f"requests with a shared cap in the question: {n}; plans over the cap in force at as_of: {over}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
