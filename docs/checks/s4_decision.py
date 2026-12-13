"""Block 4b step 8: print and save the S4 decision with its evidence (no API call).

Replaces docs/checks/s4_decision_20261213T053416Z.txt, whose last line lost "$25" to PowerShell variable expansion
(that file is kept unchanged). Reads the comparison output to restate the counts.
Run: python -B -I docs/checks/s4_decision.py <extract_compare.txt>
Writes docs/checks/s4_decision_<stamp>.txt (new file each run).
"""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"s4_decision_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
cmp_text = Path(sys.argv[1]).read_text(encoding="utf-8")
self_line = re.search(r"self-check: (\d+) of (\d+) match", cmp_text)
samp_line = re.search(r"samples: (\d+) of (\d+) checkable fields match; mismatches: (\d+)", cmp_text)
mism = re.findall(r"MISMATCH (case_\d+) (.+?): expected (.+?), extracted (.+)", cmp_text)
lines = [
    f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
    f"source: {Path(sys.argv[1]).name}, extract_run_20261213T053129Z.txt, extract_cache_inspect_20261213T053223Z.txt",
    f"criterion 1, self-check 6 of 6: {self_line.group(1)} of {self_line.group(2)} -> "
    f"{'met' if self_line.group(1) == self_line.group(2) == '6' else 'NOT met'}",
    f"criterion 2, sample mismatches zero or explained: {samp_line.group(3)} mismatch(es)",
]
for cid, fld, e, g in mism:
    lines.append(f"   {cid} {fld}: expected {e}, extracted {g}")
lines += [
    "   cause: the model copied the schema placeholder 'ad_N' as an ad_id and filed the per-arm test price under",
    "   per_ad_values; the verbatim rule rejected that item, so test_prices stayed empty (raw reply in the cache).",
    "criterion 3, no failed case: met (failed cases [])",
    "criterion 4, no unexplained rejected value: met (the one rejection is the case_636 item above)",
    "judgement: the cause is a defect in the extractor prompt. Any question that states a test price can lose it the",
    "   same way; 14 scored requests carry a test_price signal (call_budget_20261213T052130Z.txt). The fix changes",
    "   every cache key, so all 8 checked requests must be re-run (8 calls); this block had 1 call left.",
    "S4 blocked: case_636 lost its test price ($25 per arm) because the extractor prompt's 'ad_N' placeholder was "
    "copied into an item that the verbatim rule then rejected; fix the prompt and re-run the 6 self-check and "
    "2 sample requests (8 calls) in the next block",
]
for l in lines:
    print(l)
OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
