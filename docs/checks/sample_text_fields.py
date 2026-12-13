"""Block 5d step 1: print the worked samples' text fields (creative recommendations, comparisons, rationale) and the
question for each sample that fills them, plus key counts. Read-only.
Run: python -B -I docs/checks/sample_text_fields.py [--all]
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
csv.field_size_limit(10 ** 9)
rows = list(csv.DictReader(open(ROOT / "dataset" / "sample_output.csv", encoding="utf-8", newline="")))
reqs = {r["case_id"]: r for r in csv.DictReader(open(ROOT / "dataset" / "sample_marketing_requests.csv", encoding="utf-8", newline=""))}
print("request columns:", list(next(iter(reqs.values())).keys()))
kc, kr, st = Counter(), Counter(), Counter()
for r in rows:
    cr, cm = json.loads(r["creative_recommendations_json"]), json.loads(r["comparisons_json"])
    for x in cr:
        kr.update(x.keys())
    for x in cm:
        kc.update(x.keys())
        st[x.get("status")] += 1
    if cr or cm or "--all" in sys.argv:
        q = reqs[r["case_id"]]
        print(f"\n=== {r['case_id']} objective={q['objective']} budget={q['budget_usd']} as_of={q['as_of']}")
        print("Q:", q["question"])
        print("CR:", json.dumps(cr, ensure_ascii=False))
        print("CMP:", json.dumps(cm, ensure_ascii=False))
        print("REFS:", json.dumps(json.loads(r["evidence_refs_json"]), ensure_ascii=False)[:900])
        print("RATIONALE:", r["rationale"])
print("\ncreative keys:", dict(kr))
print("comparison keys:", dict(kc), "status:", dict(st))
print("rationale lengths:", sorted(len(r["rationale"]) for r in rows))
