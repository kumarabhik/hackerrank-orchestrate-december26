"""Block 5a step 6: impact of D13 before applying it (read-only).

D13 (user text): a row with zero outcomes cannot meet a cost-per-outcome target. It is not fundable under
cost_per_outcome, and its cost per outcome is null with status 'confirmed'.

Prints, over the 500 scored and 37 sample requests:
- the zero-outcome rows D13 covers (client campaign row, eligible, secondary passes, outcomes confirmed, spend > 0,
  outcomes 0, objective cost_per_outcome);
- whether the current solver's fundable() already admits any of them;
- allocations to them in the saved scored plans and in the worked samples (dataset/sample_output.csv);
- the plans that would change if D13 is applied (plans re-solved with those rows removed vs current plans);
- what the writer emits for each such row (primary value, status).
Run: python -B -I docs/checks/d13_impact.py
"""
import csv
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from solver.allocate import fundable, plan_request, _client_row  # noqa: E402
from writer import build_row  # noqa: E402

csv.field_size_limit(10 ** 9)
PLANS = ROOT / "docs" / "checks" / "plans_after_textcap_20261213T055908Z.json"


def d13_rows(req, rows):
    if req["objective"] != "cost_per_outcome":
        return []
    return [c for c in rows if _client_row(req, c) and c["meets"] is True and c["ps"] == "confirmed"
            and c["spend"] > 0 and not c["outs"]]


def main():
    ds = Dataset()
    saved = {p["case_id"]: p for p in json.load(open(PLANS, encoding="utf-8"))}
    worked = ds.sample_output()
    reqs = [("scored", r) for r in ds.requests("marketing_requests.csv")] + \
           [("sample", r) for r in ds.requests("sample_marketing_requests.csv")]
    total, admitted, alloc_saved, alloc_worked, changed = 0, 0, [], [], []
    writer_states = {}
    for src, req in reqs:
        t = candidates(ds, req)
        z = d13_rows(req, t)
        if not z:
            continue
        keys = {(c["ad"], c["scope"]) for c in z}
        total += len(z)
        fr = {(c["ad"], c["scope"]) for c in fundable(req, t)}
        admitted += len(keys & fr)
        cur_alloc, cur_un = plan_request(req, t)
        new_alloc, new_un = plan_request(req, [c for c in t if (c["ad"], c["scope"]) not in keys])
        if (cur_alloc, cur_un) != (new_alloc, new_un):
            changed.append((req["case_id"], cur_alloc, new_alloc))
        if src == "scored" and req["case_id"] in saved:
            for a in saved[req["case_id"]]["allocations"]:
                if (a["ad_id"], a["scope_id"]) in keys:
                    alloc_saved.append((req["case_id"], a["ad_id"], a["scope_id"], a["allocation_usd"]))
        if src == "sample" and req["case_id"] in worked:
            for a in json.loads(worked[req["case_id"]]["allocations_json"]):
                if (a["ad_variant_id"], a["scope"]["scope_id"]) in keys:
                    alloc_worked.append((req["case_id"], a["ad_variant_id"], a["scope"]["scope_id"], a["allocation_usd"]))
            for m in json.loads(worked[req["case_id"]]["decision_metrics_json"]):
                if (m["ad_variant_id"], m["scope"]["scope_id"]) in keys:
                    print(f"   worked sample {req['case_id']} {m['ad_variant_id']}/{m['scope']['scope_id']}: "
                          f"primary {json.dumps(m['primary'])}")
        row = build_row(ds, req, t, (cur_alloc, cur_un))
        for m in json.loads(row["decision_metrics_json"]):
            if (m["ad_variant_id"], m["scope"]["scope_id"]) in keys:
                st = (m["primary"].get("value"), m["primary"].get("status"))
                writer_states[st] = writer_states.get(st, 0) + 1
                print(f"   {src} {req['case_id']} {m['ad_variant_id']}/{m['scope']['scope_id']} spend {m.get('spend_usd')} "
                      f"outcomes {m.get('qualifying_outcomes')} -> writer primary value {st[0]} status {st[1]}")
    print(f"D13 rows (cost_per_outcome, eligible, passes secondary, confirmed, spend > 0, outcomes 0): {total}")
    print(f"of these, admitted by the current fundable(): {admitted}")
    print(f"allocations to them in the saved scored plans: {len(alloc_saved)} {alloc_saved}")
    print(f"allocations to them in the worked samples: {len(alloc_worked)} {alloc_worked}")
    print(f"plans that change when D13 removes them: {len(changed)} {changed[:5]}")
    print(f"writer primary (value, status) for D13 rows present in metrics: {writer_states}")


if __name__ == "__main__":
    main()
