"""Block 4b step 4: expected per-ad values for the six self-check requests, taken from the question text.

For each request, every sentence that states a dollar value per unit for named ads is kept verbatim, and the
(ad_id, value) pairs are read from that sentence with a fixed pattern. No model call; read-only on dataset/.
Run: python -B -I docs/checks/self_check_expected.py
Writes docs/checks/self_check_expected_<stamp>.json (new file each run).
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

CASES = ["case_36", "case_44", "case_158", "case_296", "case_532", "case_569"]
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"self_check_expected_{STAMP}.json"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
SENT = re.compile(r"[^.?!]+[.?!]?")
PAIR = re.compile(r"\$(\d+(?:\.\d+)?)(?:\s+per\s+[a-z ]+?)?\s+for\s+(ad_\d+)", re.I)
print(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
reqs = {r["case_id"]: r for r in Dataset().requests("marketing_requests.csv")}
expected = {}
for cid in CASES:
    r = reqs[cid]
    sents = [s.strip() for s in SENT.findall(r["question"]) if PAIR.search(s) and re.search(r"\bper\b", s)]
    vals = [{"ad_id": m.group(2), "value_usd": m.group(1)} for s in sents for m in PAIR.finditer(s)]
    expected[cid] = {"objective": r["objective"], "outcome_value_usd": r["outcome_value_usd"],
                     "per_ad_values": vals, "sentences": sents}
    print(f"{cid}: objective={r['objective']} outcome_value_usd={r['outcome_value_usd']!r}")
    for s in sents:
        print(f"   sentence: {s}")
    print(f"   expected per-ad values: {[(v['ad_id'], v['value_usd']) for v in vals]}")
ok = all(len(v["per_ad_values"]) >= 1 for v in expected.values())
OUT.write_text(json.dumps({"created": STAMP, "cases": expected}, indent=1, ensure_ascii=False) + "\n",
               encoding="utf-8", newline="\n")
print(f"every request has at least one stated per-ad value: {ok}")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
