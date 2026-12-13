"""Block 5d-close step 7 on a stopped run: validator, evaluator and worked-sample comparison for the planner rows in
one trace folder (code/traces/runs/<stamp>/). Read-only; no call.
Run: python -B -I docs/checks/planner_trace_eval.py code/traces/runs/<stamp>
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "code" / "evaluation"))
from evaluator import evaluate  # noqa: E402
from evidence import Dataset, candidates  # noqa: E402
from validator import validate_row  # noqa: E402

ds = Dataset()
reqs = {r["case_id"]: r for r in ds.requests("sample_marketing_requests.csv")}
W = ds.sample_output()
folder = ROOT / sys.argv[1]
traces = sorted(folder.glob("case_*.json"), key=lambda p: (len(p.stem), p.stem))
rows = []
for p in traces:
    t = json.loads(p.read_text(encoding="utf-8"))
    if t["planner_status"] in ("ok", "fallback"):
        rows.append((t["case_id"], t["planner_status"], t["row"]))
print(f"trace folder {folder.relative_to(ROOT).as_posix()}: {len(traces)} traces; rows with a final result {len(rows)}; "
      f"planner status {dict(Counter(s for _, s, _ in rows))}; fallbacks {[c for c, s, _ in rows if s == 'fallback']}")
vf, ev = Counter(), Counter()
for cid, st, row in rows:
    req = reqs[cid]
    t = candidates(ds, req)
    for r in validate_row(req, row, ds, t):
        if not r.ok:
            vf[r.name] += 1
    v = evaluate(ds, req, row, expected=W.get(cid), done_stages=frozenset({"S2a"}))
    ev[v.verdict] += 1
    if v.verdict in ("WARN", "FAIL"):
        print(f"   evaluator {v.verdict} {cid}: {v.reason[:160]}")
print(f"validator I1-I11 failures: {sum(vf.values())} {dict(vf)}")
print(f"evaluator on these {len(rows)} rows: PASS {ev['PASS']}, PENDING {ev['PENDING']}, WARN {ev['WARN']}, FAIL {ev['FAIL']}")
same = sum(1 for cid, st, row in rows if json.loads(row["allocations_json"]) == json.loads(W[cid]["allocations_json"])
           or sorted((x["ad_variant_id"], x["scope"]["scope_id"], float(x["allocation_usd"])) for x in json.loads(row["allocations_json"]))
           == sorted((x["ad_variant_id"], x["scope"]["scope_id"], float(x["allocation_usd"])) for x in json.loads(W[cid]["allocations_json"])))
print(f"allocations equal to the worked samples: {same}/{len(rows)}")
for cid in ("case_01", "case_34", "case_636", "case_637"):
    hit = [r for c, s, r in rows if c == cid]
    if not hit:
        print(f"{cid}: not in this run (not reached before the cap)")
        continue
    row = hit[0]
    got = json.loads(row["comparisons_json"])
    want = json.loads(W[cid]["comparisons_json"])
    print(f"{cid} planner comparisons: {json.dumps(got, ensure_ascii=False)[:600]}")
    print(f"{cid} worked comparisons:  {json.dumps(want, ensure_ascii=False)[:600]}")
    print(f"{cid} planner creative: {row['creative_recommendations_json'][:300]}")
    print(f"{cid} planner rationale: {row['rationale']}")
