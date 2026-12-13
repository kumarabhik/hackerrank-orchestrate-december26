"""Block 4d steps 1-3: the shared-cap sentences of the scored requests, the scopes each request covers, the sentence
that says how the cap applies, and the in-force test at as_of. Read-only; no API call; no interpretation in step 1.

Run: python -B -I docs/checks/shared_cap_read.py     Writes docs/checks/shared_cap_read_<stamp>.txt (new file).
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

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"shared_cap_read_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


SENT = re.compile(r"[^.?!]+[.?!]?")
CAP = re.compile(r"shared cap published and effective on (\d{4}-\d{2}-\d{2}) (was|is) \$(\d+(?:\.\d+)?)", re.I)
SCOPE_WORDS = re.compile(r"\b(?:across|combined|together|total|both|each|per (?:market|scope|city|placement)|shared|"
                         r"pooled|between)\b", re.I)
ds = Dataset()
scored = ds.requests("marketing_requests.csv")
rows = [r for r in scored if CAP.search(r["question"])]
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
out(f"scored requests with a shared-cap sentence: {len(rows)}")

out("\n== STEP 1. Shared-cap sentences (as written)")
for r in rows:
    for s in SENT.findall(r["question"]):
        for m in CAP.finditer(s):
            out(f"   {r['case_id']:9s} effective {m.group(1)}  amount ${m.group(3)}  ({m.group(2)})  | {s.strip()}")

out("\n== STEP 2. Scopes covered and the sentences that say how the cap applies")
for r in rows:
    sc = ds.scopes_by_case[r["case_id"]]
    desc = [f"{s['scope_id']}({s['country']}/{s['region'] or '-'}/{s['platform']}/{s['channel']}; eligible={s['eligible']}; "
            f"max_spend={s['max_spend_usd']})" for s in sc]
    out(f"\n   {r['case_id']} scopes: {len(sc)}")
    for d in desc:
        out(f"      {d}")
    out(f"      question: {r['question']}")
    hints = [s.strip() for s in SENT.findall(r["question"]) if SCOPE_WORDS.search(s)]
    for h in hints:
        out(f"      scope sentence: {h}")

out("\n== STEP 3. In force at as_of (latest cap sentence with effective date <= as_of)")
out(f"   {'case_id':9s} {'as_of':10s} {'cap sentences (date, amount)':44s} in force at as_of")
n_in = 0
for r in rows:
    caps = sorted((m.group(1), float(m.group(3))) for m in CAP.finditer(r["question"]))
    vis = [c for c in caps if c[0] <= r["as_of"]]
    n_in += bool(vis)
    out(f"   {r['case_id']:9s} {r['as_of']:10s} {str(caps):44s} {('yes: $%g (effective %s)' % (vis[-1][1], vis[-1][0])) if vis else 'NO'}")
out(f"requests with a cap in force at as_of: {n_in} of {len(rows)}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
