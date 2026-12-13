"""sha256 of protected files (everything under dataset/, docs/DESIGN.md, DECISIONS.md, VERIFICATION.md).

  python -I docs/checks/protected_hashes.py write   -> docs/checks/protected_sha256_kiro_start.txt
  python -I docs/checks/protected_hashes.py verify  -> compares the current files with that list
"""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LIST = ROOT / "docs" / "checks" / "protected_sha256_kiro_start.txt"


def current():
    files = [p for p in (ROOT / "dataset").rglob("*") if p.is_file()]
    files += [ROOT / "docs" / n for n in ("DESIGN.md", "DECISIONS.md", "VERIFICATION.md")]
    return {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}


mode = sys.argv[1] if len(sys.argv) > 1 else "verify"
cur = current()
if mode == "write":
    LIST.write_text("".join(f"{h}  {n}\n" for n, h in cur.items()), encoding="utf-8", newline="\n")
    print(f"wrote {len(cur)} hashes to {LIST.relative_to(ROOT).as_posix()}")
else:
    old = {}
    for ln in LIST.read_text(encoding="utf-8").splitlines():
        h, n = ln.split("  ", 1)
        old[n] = h
    changed = [n for n in old if cur.get(n) != old[n]]
    added = [n for n in cur if n not in old]
    print(f"listed={len(old)} current={len(cur)} changed_or_missing={len(changed)} added={len(added)}")
    for n in changed + added:
        print("DIFF", n)
    print("PROTECTED FILES:", "ALL MATCH" if not changed and not added else "MISMATCH")
