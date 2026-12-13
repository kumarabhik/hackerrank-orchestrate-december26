"""Read-only check of the saved Fix A plan files. No solver is run; nothing under docs/checks is overwritten.

Run: python -B -I docs/checks/verify_saved_plans.py
Writes docs/checks/verify_saved_plans_<UTC clock stamp>.txt (a new file each run) and prints the same text.
"""
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")

ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = CHK / f"verify_saved_plans_{stamp}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
lines = []


def out(s=""):
    print(s)
    lines.append(s)


def num(c):
    return int(re.search(r"(\d+)$", c).group(1))


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
EXPECTED = ["case_54", "case_63", "case_197", "case_247", "case_307", "case_308", "case_440", "case_477", "case_520", "case_586"]
FILES = ["plans_before_fixA.json", "plans_after_fixA.json", "plans_fixA_output.txt"]

# recorded values: the 'saved ... sha256' lines in plans_fixA_output.txt, and any 64-hex value in log.txt / DECISIONS_v2.md
saved_out = (CHK / "plans_fixA_output.txt").read_text(encoding="utf-8")
recorded = {m.group(1): m.group(2) for m in re.finditer(r"saved \d+ plans to docs/checks/(\S+)\s+sha256 ([0-9a-f]{64})", saved_out)}
other_text = (ROOT / "log.txt").read_text(encoding="utf-8") + (ROOT / "docs" / "DECISIONS_v2.md").read_text(encoding="utf-8")

out("\n== STEP 2. sha256 of the saved files, compared with the recorded values")
for name in FILES:
    p = CHK / name
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    mt = datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec = recorded.get(name)
    if rec:
        res = "MATCH" if rec == h else "MISMATCH"
        src = "plans_fixA_output.txt 'saved ... sha256' line"
    else:
        prefix_hits = sorted({x for x in re.findall(r"[0-9a-f]{8}", other_text) if h.startswith(x)})
        res = f"no full recorded hash; 8-char prefixes found in log.txt/DECISIONS_v2.md that match: {prefix_hits or 'none'}"
        src = "-"
    out(f"{name}: sha256 {h}  modified {mt}")
    out(f"   recorded: {rec or 'none'} ({src}) -> {res}")
    if name.endswith(".json"):
        data = json.loads(p.read_text(encoding="utf-8"))
        ids = [x["case_id"] for x in data]
        out(f"   cases: {len(data)} (unique {len(set(ids))}) -> {'OK' if len(data) == 500 == len(set(ids)) else 'NOT 500'}")

out("\n== STEP 3. Diff of the two saved JSON files (no solver run)")
fb = {x["case_id"]: x for x in json.loads((CHK / "plans_before_fixA.json").read_text(encoding="utf-8"))}
fa = {x["case_id"]: x for x in json.loads((CHK / "plans_after_fixA.json").read_text(encoding="utf-8"))}
out(f"same case_id set: {set(fb) == set(fa)}")


def fmt(x):
    return "; ".join(f"{a['ad_id']}/{a['scope_id']}=${a['allocation_usd']:.0f}" for a in x["allocations"]) + \
        f"  unallocated ${x['unallocated_usd']:.0f}"


diff = sorted((c for c in fb if fb[c] != fa.get(c)), key=num)
for c in diff:
    out(f"  {c:9s} before: {fmt(fb[c]):50s} after: {fmt(fa[c])}")
out(f"differing case_ids: {len(diff)} {diff}")
ok = diff == sorted(EXPECTED, key=num)
out(f"matches the expected 10: {ok}" + ("" if ok else
    f"  extra={sorted(set(diff) - set(EXPECTED))} missing={sorted(set(EXPECTED) - set(diff))}"))

OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: docs/checks/{OUT.name}")
sys.exit(0 if ok else 2)
