"""Does the Fix B flag (E34) appear in the rationale of the flagged rows of a scored draft? Read-only; no API call.
Run: python -B -I docs/checks/flag_in_draft.py <draft_scored_after.csv>
"""
import csv
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
FLAG = "funded above observed historical spend"
csv.field_size_limit(10 ** 9)
with open(sys.argv[1], encoding="utf-8", newline="") as f:
    rows = {r["case_id"]: r for r in csv.DictReader(f)}
flags = json.loads((ROOT / "docs" / "checks" / "fix_b_flags.json").read_text(encoding="utf-8"))
print(f"draft: {Path(sys.argv[1]).name}; flagged rows in fix_b_flags.json: {len(flags)}")
for fl in flags:
    r = rows[fl["case_id"]]
    al = [(a["ad_variant_id"], a["scope"]["scope_id"]) for a in json.loads(r["allocations_json"])]
    funded = (fl["ad"], fl["scope"]) in al
    print(f"   {fl['case_id']} {fl['ad']}/{fl['scope']}: still funded {funded}; flag in rationale {FLAG in r['rationale']}")
print(f"rows in the draft whose rationale carries the flag: {sum(FLAG in r['rationale'] for r in rows.values())}")
print(f"rows with no allocation: {[c for c, r in rows.items() if json.loads(r['allocations_json']) == []]}")
