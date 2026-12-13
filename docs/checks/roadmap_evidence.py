"""Block 4f step 10: for each roadmap item corrected in block 4d, print the file and line that prove the new status.
An item whose every evidence pattern is missing prints "NO EVIDENCE" (the caller then reverts it).
Read-only; no API call. Run: python -B -I docs/checks/roadmap_evidence.py
Writes docs/checks/roadmap_evidence_<stamp>.txt (new file).
"""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
C = "docs/checks/"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / C / f"roadmap_evidence_{STAMP}.txt"
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


ITEMS = {
    ("P0.9", "done", "partial"): [
        (C + "env_presence_20261212T195702Z.txt", r"^GROQ_API_KEY\s+set\s+\.env"),
        ("docs/system.md", r"^\| E42 .*openai 3\.68\.0"),
        ("docs/DECISIONS_v2.md", r"Status: final \(Block 4b\)\.\*\* Text: `openai/gpt-oss-120b`")],
    ("P1.3", "done", "not started"): [
        (C + "evidence_port_check_20261212T200255Z.txt", r"0 differences"),
        (C + "evidence_port_check_20261212T200255Z.txt", r"sample allocations 37/37"),
        (C + "sample_writer_check_20261213T060042Z.txt", r"metric rows equal on every sample field: 270")],
    ("P1.4", "done", "not started"): [
        ("code/evidence/test_evidence.py", r"def test_snapshot_after_as_of_is_ignored"),
        ("code/evidence/test_evidence.py", r"def test_limit_effective_after_as_of_is_ignored"),
        ("code/evidence/test_evidence.py", r"def test_delivery_after_as_of_is_dropped"),
        (C + "test_inventory_20261213T060433Z.txt", r"code/evidence/test_evidence\.py\s+tests\s+8\s+passed")],
    ("P3.2", "done", "not started"): [
        ("docs/DECISIONS_v2.md", r"Status: final \(Block 4b\)"),
        (C + "groq_live_check_20261213T053027Z.txt", r"^GROQ_TEXT_MODEL: match"),
        (C + "vision_recheck_20261213T053348Z.txt", r"RESULT vision=ok")],
    ("P1.5", "partial", "not started"): [
        ("code/extract/extractor.py", r'^PROMPT_VERSION = "extract-v3"'),
        (C + "s4_decision_4c_20261213T054633Z.txt", r"^S4 blocked")],
    ("P2.4", "partial", "not started"): [
        (C + "validator_500_20261213T060021Z.txt", r"VALIDATOR 500: PASS"),
        ("code/validator/checks.py", r'"I11_within_shared_cap"')],
    ("P2.5", "partial", "not started"): [
        ("code/solver/test_milp.py", r"def test_plan_over_the_cap_is_reduced_to_fit"),
        (C + "test_inventory_20261213T060433Z.txt", r"code/solver/test_milp\.py\s+tests\s+9\s+passed")],
    ("P6.2", "partial", "not started"): [
        (C + "evaluator_tests_output_20261213T061330Z.txt", r"^Ran 12 tests"),
        (C + "evaluator_scored_20261213T061439Z.txt", r"^TOTAL cases 500")],
}
# evidence that the "partial" items are not yet done (what is still missing)
MISSING = {
    "P2.4": ("repair loop", lambda: not any(re.search(r"\brepair\b", p.read_text(encoding="utf-8"))
                                            for p in (ROOT / "code").rglob("*.py") if "test_" not in p.name)),
    "P6.2": ("code/evaluation/evaluation.md for the 500-row run", lambda: (ROOT / "code/evaluation/evaluation.md").stat().st_size == 0),
    "P1.5": ("a passing live check", lambda: "S4 blocked" in (ROOT / C / "s4_decision_4c_20261213T054633Z.txt").read_text(encoding="utf-8")),
    "P2.5": ("unit tests for budget, scope caps and ties", lambda: not any(re.search(r"def test_\w*(?:budget|scope_cap|tie)", p.read_text(encoding="utf-8")) for p in (ROOT / "code" / "solver").glob("test_*.py"))),
}
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
revert = []
for (item, new, old), evs in ITEMS.items():
    found = 0
    out(f"\n{item}: corrected to {new} (earlier {old})")
    for f, pat in evs:
        p = ROOT / f
        hit = None
        if p.exists():
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(pat, line):
                    hit = (i, line.strip())
                    break
        if hit:
            found += 1
            out(f"   {f}:{hit[0]}: {hit[1][:150]}")
        else:
            out(f"   {f}: pattern not found ({pat})")
    if item in MISSING:
        what, test = MISSING[item]
        out(f"   still missing (why partial, not done): {what}: {'confirmed missing' if test() else 'NOT missing - review'}")
    verdict = "supported" if found == len(evs) else ("partly supported" if found else "NO EVIDENCE")
    out(f"   -> {verdict} ({found} of {len(evs)} evidence lines)")
    if found == 0:
        revert.append((item, old))
out(f"\nitems to revert: {revert or 'none'}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
