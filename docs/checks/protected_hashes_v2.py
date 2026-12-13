"""v2 protected-file baseline = the 136 files of v1 + the 11 pre-v3 check files that AS4 treats as protected.

  python -I docs/checks/protected_hashes_v2.py write   -> docs/checks/protected_sha256_kiro_start_v2.txt
  python -I docs/checks/protected_hashes_v2.py verify
It never overwrites protected_sha256_kiro_start.txt.
"""
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V1 = ROOT / "docs" / "checks" / "protected_sha256_kiro_start.txt"
V2 = ROOT / "docs" / "checks" / "protected_sha256_kiro_start_v2.txt"
EXTRA = ["docs/CHALLENGE.md",
         "docs/checks/challenge.py", "docs/checks/challenge_output.txt",
         "docs/checks/decisions.py", "docs/checks/decisions_output.txt",
         "docs/checks/finalise.py", "docs/checks/finalise_output.txt",
         "docs/checks/verify_dataset.py", "docs/checks/verify_output.txt",
         "docs/checks/provider_smoke.py", "docs/checks/provider_tests_output.txt"]


def sha(rel):
    return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()


mode = sys.argv[1] if len(sys.argv) > 1 else "verify"
if mode == "write":
    v1 = V1.read_text(encoding="utf-8").splitlines()
    names = [l.split("  ", 1)[1] for l in v1]
    missing_from_v1 = [e for e in EXTRA if e not in names]
    print("files missing from the v1 baseline:", len(missing_from_v1))
    for e in missing_from_v1:
        print("  ", e)
    lines = list(v1) + [f"{sha(e)}  {e}" for e in missing_from_v1]
    if V2.exists():
        sys.exit("refusing to overwrite " + V2.name)
    V2.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print("v1 count:", len(v1), "| v2 count:", len(lines))
else:
    bad = 0
    n = 0
    for l in V2.read_text(encoding="utf-8").splitlines():
        h, name = l.split("  ", 1)
        n += 1
        p = ROOT / name
        if not p.exists() or hashlib.sha256(p.read_bytes()).hexdigest() != h:
            bad += 1
            print("DIFF", name)
    print(f"checked={n} differing_or_missing={bad}")
    print("PROTECTED FILES (v2 baseline):", "ALL MATCH" if bad == 0 else "MISMATCH")
