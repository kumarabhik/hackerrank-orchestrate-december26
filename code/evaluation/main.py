"""Deterministic evaluator entry point (S7, no LLM).

    python -B code/evaluation/main.py --draft <output csv> [--requests dataset/marketing_requests.csv] [--out FILE]

Prints one line per case (case_id, verdict, reason) and the totals. With --out it also writes a markdown table
(the format intended for evaluation/evaluation.md in the final run); --out refuses to overwrite an existing file.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

CODE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(CODE / "evaluation"))

from evaluator import evaluate  # noqa: E402
from evidence import Dataset  # noqa: E402

csv.field_size_limit(10 ** 9)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic evaluator: one verdict per case")
    ap.add_argument("--draft", required=True, help="output CSV to evaluate")
    ap.add_argument("--requests", default=str(CODE.parent / "dataset" / "marketing_requests.csv"))
    ap.add_argument("--out", default=None, help="markdown file to write (must not exist)")
    ap.add_argument("--done-stages", default="", help="comma list of stages the producing run executed "
                    "(S2a,S4,S6); default none, so cases that depend on them are PENDING")
    a = ap.parse_args(argv)
    done = frozenset(x.strip() for x in a.done_stages.split(",") if x.strip())
    ds = Dataset()
    with open(a.requests, encoding="utf-8", newline="") as f:
        reqs = {r["case_id"]: r for r in csv.DictReader(f)}
    worked = ds.sample_output()            # worked samples, used only for case_ids that have one
    with open(a.draft, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    verdicts = []
    for row in rows:
        req = reqs.get(row["case_id"])
        if req is None:
            print(f"{row['case_id']:9s} FAIL  case_id not in the requests file")
            continue
        v = evaluate(ds, req, row, expected=worked.get(row["case_id"]), done_stages=done)
        verdicts.append(v)
        print(f"{v.case_id:9s} {v.verdict:7s}  {v.reason}")
    missing = sorted(set(reqs) - {r["case_id"] for r in rows})
    tot = Counter(v.verdict for v in verdicts)
    print(f"TOTAL cases {len(verdicts)}: PASS {tot['PASS']}, PENDING {tot['PENDING']}, WARN {tot['WARN']}, "
          f"FAIL {tot['FAIL']}; requests with no row: {len(missing)}")
    if a.out:
        out = Path(a.out)
        if out.exists():
            print(f"refusing to overwrite {out}", file=sys.stderr)
            return 2
        lines = ["| case_id | verdict | reason | steps |", "|---|---|---|---|"]
        lines += [f"| {v.case_id} | {v.verdict} | {v.reason} | {'; '.join(v.steps)} |" for v in verdicts]
        out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        print(f"written: {out}")
    return 0 if tot["FAIL"] == 0 and not missing else 1


if __name__ == "__main__":
    sys.exit(main())
