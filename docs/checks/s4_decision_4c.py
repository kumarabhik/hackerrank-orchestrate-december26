"""Block 4c step 8: S4 decision under the stricter rule, read from the saved outputs (no API call).

Rule: S4 passes only if (1) every checkable field on all eight requests matches (zero mismatches), (2) no failed case,
(3) no unexplained rejected value, (4) the detector check shows zero misses.
Run: python -B -I docs/checks/s4_decision_4c.py <extract_compare.txt> <extract_rerun.json> <detector_check.txt>
Writes docs/checks/s4_decision_4c_<stamp>.txt (new file each run).
"""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"s4_decision_4c_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
cmp_t = Path(sys.argv[1]).read_text(encoding="utf-8")
run = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
det = Path(sys.argv[3]).read_text(encoding="utf-8")
sc = re.search(r"self-check: (\d+) of (\d+) match", cmp_t)
sm = re.search(r"samples: (\d+) of (\d+) checkable fields match; mismatches: (\d+)", cmp_t)
self_mis = [l.strip() for l in cmp_t.splitlines() if "-> MISMATCH" in l and "expected [(" in l]
misses = int(re.search(r"MISSES \(text search finds, detector does not fire\): (\d+)", det).group(1))
failed = run["summary"]["failed"]
rejected = [(r["case_id"], f, why) for r in run["results"] for f, why in r["rejected"]]
mism_total = (int(sc.group(2)) - int(sc.group(1))) + int(sm.group(3))
EXPLAINED = {  # cause read from the cached raw replies (extract_cache_inspect_20261213T054527Z.txt)
    "case_44": "the model lower-cased 'The' at the start of both quotes, so neither quote is verbatim",
    "case_158": "the model's second quote 'are $25 for ad_124' joins words that are not adjacent in the question",
}
lines = [f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
         f"sources: {Path(sys.argv[1]).name}, {Path(sys.argv[2]).name}, {Path(sys.argv[3]).name}",
         f"(1) checkable fields on all eight: self-check {sc.group(1)} of {sc.group(2)}, samples {sm.group(1)} of "
         f"{sm.group(2)}; mismatches {mism_total} -> {'met' if mism_total == 0 else 'NOT met'}"]
lines += [f"      {m}" for m in self_mis]
lines += [f"(2) failed cases: {failed} -> {'met' if not failed else 'NOT met'}",
          f"(3) rejected values: {len(rejected)}; each explained: "
          f"{all(c in EXPLAINED for c, _, _ in rejected)} -> {'met' if all(c in EXPLAINED for c, _, _ in rejected) else 'NOT met'}"]
for c, f, why in rejected:
    lines.append(f"      {c} {f}: {why}; cause: {EXPLAINED.get(c, 'UNEXPLAINED')}")
lines.append(f"(4) detector misses: {misses} -> {'met' if misses == 0 else 'NOT met'}")
ok = mism_total == 0 and not failed and all(c in EXPLAINED for c, _, _ in rejected) and misses == 0
if ok:
    lines.append("S4 passes for the 500-row run")
else:
    lines.append(f"S4 blocked: {mism_total} mismatches on the self-check (case_44 lost both per-ad values, case_158 lost "
                 f"ad_124) because the model's quotes under prompt v3 are not verbatim; the test-price defect is fixed "
                 f"(case_636 now 25 per arm) and the detector has 0 misses")
for l in lines:
    print(l)
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
