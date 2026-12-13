"""Block 3 step 9: code/evidence + code/solver/allocate.py against the earlier check code and the samples.

1. Parity: code/evidence.candidates equals docs/checks/challenge.py candidates (cutoff mode) on every key the
   earlier code produced, for all 537 requests (500 scored + 37 sample).
2. Samples: plans from the ported pipeline (no creative gate) match dataset/sample_output.csv allocations and
   unallocated budget: must be 37 of 37.
3. Scored: the 500 plans equal docs/checks/plans_after_fixA.json (read only).
Read-only on dataset/. No API call. Run: python -B -I docs/checks/evidence_port_check.py
Writes docs/checks/evidence_port_check_<UTC stamp>.txt (new file each run).
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
os.chdir(ROOT)                                   # challenge.py reads "dataset" relative to the cwd
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"evidence_port_check_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


sys.path.insert(0, str(ROOT / "code"))
from evidence import PARITY_KEYS, Dataset, candidates  # noqa: E402
from solver.allocate import plan_request  # noqa: E402

spec = importlib.util.spec_from_file_location("ch", "docs/checks/challenge.py")
ch = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(ch)

out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
ds = Dataset()
scored, sample = ds.requests("marketing_requests.csv"), ds.requests("sample_marketing_requests.csv")
sout = ds.sample_output()
out(f"requests: scored {len(scored)}, sample {len(sample)}")

# 1. parity
diff_req, diff_rows, n_rows = [], 0, 0
for r in scored + sample:
    new = [{k: x[k] for k in PARITY_KEYS} for x in candidates(ds, r)]
    old = [{k: x[k] for k in PARITY_KEYS} for x in ch.candidates(r)]
    n_rows += len(old)
    if new != old:
        diff_req.append(r["case_id"])
        diff_rows += sum(1 for a, b in zip(new, old) if a != b) + abs(len(new) - len(old))
out(f"1. code/evidence reproduces challenge.candidates for {len(scored) + len(sample)} requests "
    f"({n_rows} candidate rows): {len(diff_req)} differences {diff_req[:10]}")


# 2. samples
def norm(js):
    return sorted((x["ad_variant_id"], x["scope"]["scope_id"], round(float(x["allocation_usd"]), 2)) for x in json.loads(js))


miss = []
for r in sample:
    alloc, un = plan_request(r, candidates(ds, r))
    exp_a, exp_u = norm(sout[r["case_id"]]["allocations_json"]), float(sout[r["case_id"]]["unallocated_budget_usd"])
    if alloc != exp_a or abs(un - exp_u) > 0.005:
        miss.append((r["case_id"], alloc, un, exp_a, exp_u))
out(f"2. sample allocations {len(sample) - len(miss)}/{len(sample)}")
for cid, a, u, ea, eu in miss:
    out(f"   MISMATCH {cid}: got {a} unallocated {u}; expected {ea} unallocated {eu}")

# 3. scored vs the saved post-Fix-A plans
saved = {x["case_id"]: x for x in json.loads((ROOT / "docs/checks/plans_after_fixA.json").read_text(encoding="utf-8"))}
d3 = []
for r in scored:
    alloc, un = plan_request(r, candidates(ds, r))
    s = saved[r["case_id"]]
    if [(a["ad_id"], a["scope_id"], a["allocation_usd"]) for a in s["allocations"]] != [tuple(x) for x in alloc] \
            or abs(s["unallocated_usd"] - un) > 0.005:
        d3.append(r["case_id"])
out(f"3. scored plans equal docs/checks/plans_after_fixA.json: {len(scored) - len(d3)}/{len(scored)} {d3[:10]}")
ok = not diff_req and not miss and not d3
out("EVIDENCE PORT CHECK: " + ("PASS" if ok else "FAIL"))
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
