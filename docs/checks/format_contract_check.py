"""Block 5a step 4: output.csv / JSON / package requirements versus the current writer output.
Read-only. Usage: python -B -I docs/checks/format_contract_check.py [draft.csv]
"""
import csv
import json
import os
import re
import subprocess
import sys
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHK = os.path.join(ROOT, "docs", "checks")
DRAFT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(CHK, "draft_scored_after_20261213T060130Z.csv")
COLS = ["allocations_json", "decision_metrics_json", "creative_recommendations_json",
        "comparisons_json", "evidence_refs_json"]


def load(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def keypaths(obj, prefix=""):
    out = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.add(prefix + k)
            out |= keypaths(v, prefix + k + ".")
    elif isinstance(obj, list):
        for x in obj:
            out |= keypaths(x, prefix)
    return out


def col_keys(rows, col):
    c = Counter()
    for r in rows:
        for item in json.loads(r[col]):
            for k in keypaths(item):
                c[k] += 1
    return c


def guide_keys():
    """Keys shown in the JSON examples and backticked names in dataset/output_json.md."""
    txt = open(os.path.join(ROOT, "dataset", "output_json.md"), encoding="utf-8").read()
    sections = re.split(r"^## ", txt, flags=re.M)[1:]
    out = {}
    for s in sections:
        name = s.split("\n", 1)[0].strip()
        keys = set()
        for block in re.findall(r"```json\n(.*?)```", s, flags=re.S):
            for item in json.loads(block):
                keys |= keypaths(item)
        out[name] = (keys, set(re.findall(r"`([a-z_]+)`", s)))
    return out


def main():
    draft, sample = load(DRAFT), load(os.path.join(ROOT, "dataset", "sample_output.csv"))
    hdr_tmpl = open(os.path.join(ROOT, "dataset", "output.csv"), encoding="utf-8").read().splitlines()[0]
    hdr_draft = open(DRAFT, encoding="utf-8").read().split("\n", 1)[0]
    print("1. HEADER")
    print(f"   template: {hdr_tmpl}")
    print(f"   draft   : {hdr_draft}")
    print(f"   equal: {hdr_tmpl == hdr_draft}")
    print(f"2. ROWS draft {len(draft)} (required 500); sample_output {len(sample)}")
    print("3. JSON FIELDS: required by the guide (example keys) / in worked samples / in draft")
    g = guide_keys()
    for col in COLS:
        ex, named = g.get(col, (set(), set()))
        sk, dk = col_keys(sample, col), col_keys(draft, col)
        print(f"   {col}: rows non-empty sample {sum(1 for r in sample if json.loads(r[col]))}/{len(sample)}, "
              f"draft {sum(1 for r in draft if json.loads(r[col]))}/{len(draft)}")
        print(f"     guide example keys missing from draft: {sorted(ex - set(dk))}")
        print(f"     sample keys missing from draft: {sorted(set(sk) - set(dk))}")
        print(f"     draft keys not in samples: {sorted(set(dk) - set(sk))}")
        optional = sorted((named - ex) & {"estimated_cost_usd", "available_for_test_usd", "fits_budget",
                                         "fits_deadline", "decision_rule", "finding", "reference"})
        if optional:
            print(f"     conditional fields named in the guide: {optional}; draft has: "
                  f"{sorted(k for k in optional if k in dk)}")
    print("4. RATIONALE: sample mean length "
          f"{sum(len(r['rationale']) for r in sample) // len(sample)} chars; draft mean "
          f"{sum(len(r['rationale']) for r in draft) // len(draft)} chars")
    print("5. PACKAGE (package_code_zip.py --dry-run)")
    r = subprocess.run([sys.executable, "-B", "-I", os.path.join(CHK, "package_code_zip.py"), "--dry-run"],
                       capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    lines = r.stdout.strip().splitlines()
    names = [ln.strip() for ln in lines]
    for need in ("README.md", "requirements.txt", "evaluation/evaluation.md", "evaluation/usage_report.md",
                 "main.py", ".env.example", "traces/"):
        print(f"   required '{need}' in dry-run listing: {any(need in n for n in names)}")
    print(f"   dry-run rc={r.returncode}; last line: {lines[-1] if lines else ''}")


if __name__ == "__main__":
    main()
