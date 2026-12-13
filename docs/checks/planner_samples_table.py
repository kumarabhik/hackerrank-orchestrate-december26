"""Block 5d-final step 10: the 37-sample table from the final source of each case. Read-only; no call.

  python -B -I docs/checks/planner_samples_table.py --revalidated <planner_revalidate_<stamp>.json>
         --runs code/traces/runs/<stamp> [code/traces/runs/<stamp> ...]

A case's row comes from the last listed run trace that has it with status ok or fallback; otherwise from the
re-validation file (cached replies accepted under the current rules). Then the validator (I1-I13) and the evaluator
(with the dropped evidence ids) run on all 37. Live calls, cut-offs and parse failures are counted from the run
traces' attempts and from usage.jsonl since --since.
Writes docs/checks/planner_samples_table_<stamp>.txt and planner_samples_final_<stamp>.csv.
"""
import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "code" / "evaluation"))
from evaluator import evaluate  # noqa: E402
from evidence import Dataset, candidates  # noqa: E402
from validator import validate_row  # noqa: E402
from writer import write_rows  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--revalidated", required=True)
ap.add_argument("--runs", nargs="+", required=True)
ap.add_argument("--since", required=True, help="UTC timestamp of the block start, for usage.jsonl")
a = ap.parse_args()
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT, CSV = CHK / f"planner_samples_table_{STAMP}.txt", CHK / f"planner_samples_final_{STAMP}.csv"
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


ds = Dataset()
reqs = {r["case_id"]: r for r in ds.requests("sample_marketing_requests.csv")}
W = ds.sample_output()
rv = json.loads((ROOT / a.revalidated).read_text(encoding="utf-8"))
final, attempts = {}, Counter()
for cid, r in rv.items():
    if r["status"] == "ok":
        final[cid] = {"row": r["row"], "status": "ok", "dropped": r["dropped"], "source": "cache re-validation"}
for run in a.runs:
    for p in sorted((ROOT / run).glob("case_*.json")):
        t = json.loads(p.read_text(encoding="utf-8"))
        for x in t["attempts"]:
            attempts["attempts"] += 1
            attempts["length"] += x.get("finish_reason") == "length"
            attempts["parse failures"] += (not x.get("parsed")) and not x.get("error")
        if t["planner_status"] in ("ok", "fallback"):
            if t["planner_status"] == "fallback" and final.get(t["case_id"], {}).get("status") == "ok":
                continue            # an accepted row (cache re-validation or an earlier run) beats a fallback
            last = t["attempts"][-1] if t["attempts"] else {}
            final[t["case_id"]] = {"row": t["row"], "status": t["planner_status"],
                                   "dropped": last.get("dropped_refs") or [] if t["planner_status"] == "ok" else [],
                                   "source": run, "last_reasons": last.get("reasons")}
missing = sorted(set(reqs) - set(final), key=lambda c: int(c.split("_")[1]))
out(f"cases with a final row: {len(final)} of {len(reqs)}; missing {missing}")
vf, ev, warns, falls = Counter(), Counter(), [], []
for cid in sorted(final, key=lambda c: int(c.split("_")[1])):
    f = final[cid]
    req = reqs[cid]
    t = candidates(ds, req)
    bad = [r.name for r in validate_row(req, f["row"], ds, t) if not r.ok]
    for b in bad:
        vf[b] += 1
    v = evaluate(ds, req, f["row"], expected=W.get(cid), done_stages=frozenset({"S2a"}), dropped_ids=f["dropped"])
    ev[v.verdict] += 1
    if v.verdict in ("WARN", "FAIL"):
        warns.append((cid, v.verdict, v.reason[:110]))
    if f["status"] == "fallback":
        falls.append((cid, (f.get("last_reasons") or ["?"])[0]))
    out(f"   {cid:9s} {f['status']:8s} from {f['source'].split('/')[-1]:22s} validator failures {bad} evaluator {v.verdict}")
usage = [json.loads(l) for l in (ROOT / "code/traces/usage.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
blk = [u for u in usage if u["timestamp"] >= a.since and u.get("status") != "cache_hit"]
out(f"\nlive calls since {a.since}: {len(blk)} ({dict(Counter(u['stage'] for u in blk))}); "
    f"finish reason length in usage: {sum(1 for u in blk if u.get('finish_reason') == 'length')}")
out(f"run-trace attempts {attempts['attempts']}: cut-offs (finish reason length) {attempts['length']}; parse failures "
    f"{attempts['parse failures']}")
out(f"fallbacks in the final rows: {len(falls)} {falls}")
out(f"I12 failures: {vf['I12_claims_match_computed']}; missing-test (I13) failures: {vf['I13_requested_test_present']}; "
    f"other validator failures: {sum(v for k, v in vf.items() if k not in ('I12_claims_match_computed', 'I13_requested_test_present'))}")
out(f"dropped-id WARNs: {sum(1 for f in final.values() if f['dropped'])} "
    f"{[c for c, f in sorted(final.items(), key=lambda kv: int(kv[0].split('_')[1])) if f['dropped']]}")
out(f"evaluator on {len(final)}: PASS {ev['PASS']}, PENDING {ev['PENDING']}, WARN {ev['WARN']}, FAIL {ev['FAIL']}")
for w in warns:
    out(f"   {w[1]} {w[0]}: {w[2]}")
for cid in ("case_01", "case_34", "case_636", "case_637"):
    if cid in final:
        got = [{k: c.get(k) for k in ("status", "comparison_id", "estimated_cost_usd", "available_for_test_usd", "fits_budget")}
               for c in json.loads(final[cid]["row"]["comparisons_json"])]
        want = [{k: c.get(k) for k in ("status", "comparison_id", "estimated_cost_usd", "available_for_test_usd", "fits_budget")}
                for c in json.loads(W[cid]["comparisons_json"])]
        out(f"{cid} comparisons (status, id, cost fields): planner {got}; worked {want}")
write_rows(CSV, [final[c]["row"] for c in sorted(final, key=lambda c: int(c.split("_")[1]))], header=ds.output_header())
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"written: {OUT.relative_to(ROOT).as_posix()} and {CSV.name}")
