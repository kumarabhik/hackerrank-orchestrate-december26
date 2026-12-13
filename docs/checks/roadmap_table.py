"""Block 4d step 14: print every roadmap item with its status, every open E-item, and the items that block the final
500-row run. Reads docs/roadmap.md, docs/system.md and docs/PIPELINE_PLAN.md; no API call.

Blocking rule (stated, not hidden): an item blocks the final 500-row run when it is a stage or check that the final
run needs and it is not done: a pipeline stage (PIPELINE_PLAN S1-S7) not built or not passed, the final-run items
(P6.x), the creative gate's live run, the run entry point (E50), and any open E-item that would change allocations or
the deliverable (E34, E61, E63, E50, E54, E36/D7). Low-severity test gaps (E65, E68, untested CLI) are listed but do
not block.
Run: python -B -I docs/checks/roadmap_table.py      Writes docs/checks/roadmap_table_<stamp>.txt (new file).
"""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"roadmap_table_{STAMP}.txt"
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


MARK = {"[x]": "done", "[~]": "partial", "[ ]": "not started"}
rm = (ROOT / "docs" / "roadmap.md").read_text(encoding="utf-8")
items = re.findall(r"^- (\[[ x~]\]) \*\*([^*]+)\*\*(.*)$", rm, re.M)
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
cur = re.search(r"- \*\*Current step:\*\* (.*)", rm)
out(f"What I am doing now: {cur.group(1) if cur else '?'}")
out(f"\n== Roadmap status table ({len(items)} items)")
out(f"   {'item':10s} {'status':12s} {'owner':12s} title")
for mark, iid, rest in items:
    owner = re.search(r"Owner: ([\w+\- ]+?)[.\s]", rest)
    title = re.sub(r"\s+", " ", rest).strip()
    title = re.split(r"(?<=\.)\s|Owner:|Check:", title)[0][:110]
    out(f"   {iid:10s} {MARK[mark]:12s} {(owner.group(1).strip() if owner else '-'):12s} {title}")

sysmd = (ROOT / "docs" / "system.md").read_text(encoding="utf-8")
open_e = []
for line in sysmd.splitlines():
    m = re.match(r"^\| (E\d+) \| (.*)\| ([^|]*) \|$", line)
    if m and m.group(3).strip().lower().startswith(("open", "blocked")):
        open_e.append((m.group(1), m.group(2).split("|")[0].strip()[:120], m.group(3).strip()[:70]))
out(f"\n== Open E-items in docs/system.md ({len(open_e)})")
for e, what, st in open_e:
    out(f"   {e:4s} [{st}] {what}")

pp = (ROOT / "docs" / "PIPELINE_PLAN.md").read_text(encoding="utf-8")
stages = re.findall(r"^\| (S\d+a?) \| ([^|]+)\| ([^|]+)\|", pp, re.M)
out("\n== Pipeline stages (docs/PIPELINE_PLAN.md)")
for s, name, status in stages:
    out(f"   {s:4s} {status.strip()[:80]:80s} {name.strip()[:60]}")

BLOCK_E = {"E61": "S4 directive extractor fails its live check (self-check 4 of 6)",
           "E63": "S4 regression on case_28 gate not yet tested",
           "E50": "code/main.py is not wired end to end; no run command writes the 500 rows",
           "E34": "Fix B flag reaches output.csv only through the final run",
           "E54": "call budget 803 to 4803 live calls (5 to 25 days at 200/day) must be planned",
           "E36": "traces packaging decision D7 is provisional until a real run",
           "E70": "evaluator PASS overstates readiness: 108 PASS cases depend on S4 or S6"}
out("\n== Items that block the final 500-row run")
n = 0
for s, name, status in stages:
    st = status.lower()
    if "built" in st and "not built" not in st and "fail" not in st and "partial" not in st and "deterministic part" not in st:
        continue
    n += 1
    out(f"   {n:2d}. stage {s}: {status.strip()[:100]}")
for e, why in BLOCK_E.items():
    if any(x[0] == e for x in open_e) or e == "E36":
        n += 1
        out(f"   {n:2d}. {e}: {why}")
for mark, iid, rest in items:
    if iid.startswith("P6.") and mark != "[x]":
        n += 1
        out(f"   {n:2d}. {iid}: {re.split(r'Owner:|Check:', rest)[0].strip()[:110]}")
out("   (not blocking, listed for completeness: E65 sample gap for shared caps, E71 status of undefined cost per outcome, "
    "E25 __pycache__ folders)")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
