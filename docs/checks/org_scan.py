"""Block 5d-finish step 3 (E76, D16): scan every file in the repository (except .git/) for the organisation-id
pattern. Prints only file paths and counts, never a match. Files under docs/checks/quarantine/ are reported
separately. The .env file is skipped by name and never opened. UTF-16 files (PowerShell '>' outputs) are decoded.
Run: python -B -I docs/checks/org_scan.py      Exit 0 when there are 0 matches outside quarantine.
"""
import os
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers.base import _ORG_SHAPES  # noqa: E402

SKIP_DIRS = {".git"}
outside, inside, scanned = {}, {}, 0
for dp, dns, fns in os.walk(ROOT):
    dns[:] = [d for d in dns if d not in SKIP_DIRS]
    for fn in fns:
        p = Path(dp) / fn
        rel = p.relative_to(ROOT).as_posix()
        if fn == ".env":
            continue
        b = p.read_bytes()
        txt = b.decode("utf-16", "ignore") if b[:2] in (b"\xff\xfe", b"\xfe\xff") else b.decode("utf-8", "ignore")
        scanned += 1
        n = len(_ORG_SHAPES.findall(txt))
        if n:
            (inside if rel.startswith("docs/checks/quarantine/") else outside)[rel] = n
print(f"files scanned: {scanned} (.git/ and .env skipped)")
print(f"matches outside docs/checks/quarantine/: {sum(outside.values())} in {len(outside)} files")
for k, v in sorted(outside.items()):
    print(f"   {k}: {v}")
print(f"matches inside docs/checks/quarantine/: {sum(inside.values())} in {len(inside)} files")
for k, v in sorted(inside.items()):
    print(f"   {k}: {v}")
sys.exit(0 if not outside else 1)
