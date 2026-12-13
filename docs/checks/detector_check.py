"""Block 4c step 5: does the directive detector (code/extract/signals.py) send every request that states a price,
a test or a per-ad value to the extractor? Simple text search over the 500 scored questions; no API call.

Text search (deliberately plain, independent of the detector's patterns):
- price: a "$" amount in the question that is not the request's own budget_usd (budget sentences are not prices)
- test: the words test, tests, testing, experiment, A/B, trial, comparison
- per-ad value: a "$" amount, then "per", then an ad id, in one sentence
A miss is a request the text search finds and the detector does not fire on. Every miss is printed with its question.
Run: python -B -I docs/checks/detector_check.py      Writes docs/checks/detector_check_<stamp>.txt (new file).
"""
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset  # noqa: E402
from extract.signals import request_signals  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"detector_check_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


MONEY = re.compile(r"\$\s?(\d+(?:\.\d+)?)")
TEST = re.compile(r"\b(?:test|tests|testing|experiment|A/B|trial|comparison)\b", re.I)
SENT = re.compile(r"[^.?!]+[.?!]?")
PER_AD = re.compile(r"\$\d[^.?!]*\bper\b[^.?!]*\bad_\d+", re.I)


def search(req):
    q = req["question"]
    budget = float(req["budget_usd"])
    found = []
    if any(abs(float(m) - budget) > 1e-9 for m in MONEY.findall(q)):
        found.append("price")
    if TEST.search(q):
        found.append("test")
    if any(PER_AD.search(s) for s in SENT.findall(q)):
        found.append("per-ad value")
    return found


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
scored = Dataset().requests("marketing_requests.csv")
found = {r["case_id"]: search(r) for r in scored}
fired = {r["case_id"]: request_signals(r) for r in scored}
hit = [c for c, f in found.items() if f]
miss = [r for r in scored if found[r["case_id"]] and not fired[r["case_id"]]]
out(f"scored requests: {len(scored)}")
out(f"text search finds: {len(hit)} requests; by kind: {dict(Counter(k for f in found.values() for k in f))}")
out(f"detector fires on: {sum(1 for f in fired.values() if f)} requests")
out(f"found by the text search and fired by the detector: {len(hit) - len(miss)}")
out(f"MISSES (text search finds, detector does not fire): {len(miss)}")
by_kind = Counter(k for r in miss for k in found[r["case_id"]])
out(f"misses by kind: {dict(by_kind)}")
for r in miss:
    out(f"\n   {r['case_id']} [{', '.join(found[r['case_id']])}] budget ${r['budget_usd']}")
    out(f"   {r['question']}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if not miss else 1)
