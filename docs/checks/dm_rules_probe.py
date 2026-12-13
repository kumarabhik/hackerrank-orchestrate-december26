"""Block 3 step 10 input: derive the decision_metrics_json rules from the 37 worked samples (no answer constants).

Prints, against the ported evidence pack: which rows are reported, the primary name per objective, value and
status agreement, when spend_usd/qualifying_outcomes appear, and which row order the samples use.
Run: python -B -I docs/checks/dm_rules_probe.py   (writes docs/checks/dm_rules_probe_<stamp>.txt)
"""
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"dm_rules_probe_{STAMP}.txt"
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


ds = Dataset()
sample, sout = ds.requests("sample_marketing_requests.csv"), ds.sample_output()
c = Counter()
order = Counter()
no_extra = []
for r in sample:
    T = candidates(ds, r)
    tix = {(x["ad"], x["scope"]): x for x in T}
    ms = json.loads(sout[r["case_id"]]["decision_metrics_json"])
    rep = [(m["ad_variant_id"], m["scope"]["scope_id"]) for m in ms]
    c["reported rows"] += len(rep)
    c["eligible table rows"] += sum(1 for x in T if x["elig"] == 1)
    c["reported == eligible set"] += set(rep) == {k for k, x in tix.items() if x["elig"] == 1}
    elig = [x for x in T if x["elig"] == 1]
    first = {k: min((ds.deliveries[d]["delivery_date"], d) for d in x["delivery_ids"]) for k, x in tix.items()}
    cand = {
        "table order": [(x["ad"], x["scope"]) for x in elig],
        "first delivery (date, id)": sorted(((x["ad"], x["scope"]) for x in elig), key=lambda k: first[k]),
        "first delivery id number": sorted(((x["ad"], x["scope"]) for x in elig),
                                           key=lambda k: int(first[k][1].split("_")[1])),
    }
    for name, seq in cand.items():
        order[name] += seq == rep
    for m in ms:
        x = tix[(m["ad_variant_id"], m["scope"]["scope_id"])]
        p, s = m["primary"], m["secondary"]
        c[f"primary name | objective {r['objective']} -> {p['name']} ({p['unit']})"] += 1
        want = {"cost_per_outcome": x["cpo"], "net_value": x["net"], "max_confirmed_outcomes": x["outs"]}[p["name"]]
        c["primary value agrees"] += (p["value"] is None and want is None) or (
            p["value"] is not None and want is not None and abs(float(p["value"]) - want) < 0.011)
        c["primary status agrees"] += p["status"] == x["ps"]
        c["secondary value agrees"] += (s["value"] is None and x["rate"] is None) or (
            s["value"] is not None and x["rate"] is not None and abs(float(s["value"]) - x["rate"]) < 0.011)
        c["secondary status agrees"] += s["status"] == x["ss"]
        c["meets_limit agrees"] += s["meets_limit"] == x["meets"]
        c["secondary name == request secondary_metric"] += s["name"] == r["secondary_metric"]
        c["limit == float(secondary_limit_pct)"] += float(s["limit"]) == float(r["secondary_limit_pct"])
        c["operator == request"] += s["operator"] == r["secondary_operator"]
        c[f"secondary unit {s['unit']}"] += 1
        has = "spend_usd" in m
        c[f"has spend_usd/qualifying_outcomes: {has} | ps={x['ps']}"] += 1
        if has:
            c["spend_usd agrees"] += abs(float(m["spend_usd"]) - x["spend"]) < 0.011
            c["qualifying_outcomes agrees"] += m["qualifying_outcomes"] == x["outs"]
        else:
            no_extra.append((r["case_id"], m["ad_variant_id"], m["scope"]["scope_id"], x["ps"], x["outs"]))
        c[f"key order {tuple(m)}"] += 1
        c[f"primary key order {tuple(p)}"] += 1
        c[f"secondary key order {tuple(s)}"] += 1
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
for k, v in sorted(c.items()):
    out(f"{v:4d}  {k}")
out("row order agreement (samples whose metric rows follow this order exactly, of 37):")
for k, v in order.items():
    out(f"   {v:3d}  {k}")
out(f"rows without spend_usd/qualifying_outcomes: {no_extra}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
