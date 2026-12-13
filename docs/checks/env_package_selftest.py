"""Block 2c step 3: copy the repo to a temporary folder, put .env files holding a fake value into the copy, run the
dry-run package build against the copy, and confirm the .env files are refused and not listed for packing.

The fake value is the literal TEST_DUMMY_NOT_A_KEY. It is never printed (the check prints whether it appears in the
build output, not the value). Only the temporary folder created here is deleted at the end.

Run: python -B -I docs/checks/env_package_selftest.py
Writes docs/checks/env_package_selftest_<UTC stamp>.txt (new file each run).
"""
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"env_package_selftest_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
DUMMY = "TEST_DUMMY_NOT_A_KEY"
LINES = []


def out(s=""):
    print(s)
    LINES.append(s)


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
tmp = Path(tempfile.mkdtemp(prefix="envselftest_"))
try:
    copy = tmp / "repo"
    shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns(".git", "graph", "__pycache__"))
    out(f"copied the repo (without .git, docs/graph, __pycache__) to a temporary folder: {sum(1 for _ in copy.rglob('*'))} entries")
    planted = [copy / ".env", copy / "code" / ".env", copy / "code" / "providers" / ".env.local"]
    for p in planted:
        p.write_text(f"GROQ_API_KEY={DUMMY}\n", encoding="utf-8")
    (copy / "code" / ".env.example").write_text("GROQ_API_KEY=\n", encoding="utf-8")
    out("planted (names only): " + str([p.relative_to(copy).as_posix() for p in planted]) + " plus code/.env.example (empty value)")

    r = subprocess.run([sys.executable, "-B", "-I", str(copy / "docs" / "checks" / "package_code_zip.py"),
                        "--root", str(copy), "--dry-run"], capture_output=True, text=True, encoding="utf-8")
    listing = (r.stdout + r.stderr).replace(str(copy.as_posix()), "<tmp>/repo").replace(str(copy), "<tmp>/repo")
    out("---- dry-run listing (against the temporary copy)")
    for line in listing.rstrip().splitlines():
        out(line)
    out("---- checks")
    packed_lines = [l for l in listing.splitlines() if l.startswith("   + ")]
    env_in_pack = [l for l in packed_lines if l.strip()[2:].split("/")[-1] in (".env", ".env.local")]
    out(f"dry-run exit code: {r.returncode} (3 = stopped because env files were found)")
    out(f".env or .env.local listed for packing: {len(env_in_pack)} {env_in_pack}")
    out(f"refusal names code/.env and providers/.env.local: "
        f"{'! .env' in listing and '! providers/.env.local' in listing}")
    root_env_reported = "['.env']" in listing
    out(f"root .env reported as outside the packed tree: {root_env_reported}")
    out(f".env.example is packed: {any(l.strip() == '+ .env.example' for l in packed_lines)}")
    out(f"the fake value appears in the build output: {DUMMY in listing}")
    ok = (r.returncode == 3 and not env_in_pack and "! .env" in listing and "! providers/.env.local" in listing
          and DUMMY not in listing)
    out("ENV PACKAGE SELF-TEST: " + ("PASS" if ok else "FAIL"))
finally:
    shutil.rmtree(tmp)
    out(f"temporary folder removed: {not tmp.exists()}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
