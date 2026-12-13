"""Block 2b part 1, step 8: the ported requirement extractor matches finalise.py, and code/main.py stops without a key.

Run: python -B -I docs/checks/guard_check.py
Writes docs/checks/guard_check_<UTC stamp>.txt (new file each run). Makes no API call; writes no output.csv.
"""
import contextlib
import importlib.util
import io
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path.cwd()
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"guard_check_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    LINES.append(s)


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
sys.path.insert(0, str(ROOT / "code"))
spec = importlib.util.spec_from_file_location("fin", "docs/checks/finalise.py")
fin = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(fin)
from gate.guard import text_or_mixed_requirements  # noqa: E402
from gate.requirements import extract_requirements  # noqa: E402

ported = {r["case_id"]: extract_requirements(r["question"]) for r in fin.ALL}
ported = {c: v for c, v in ported.items() if v}
same = ported == dict(fin.REQS)
out(f"ported extractor: {sum(len(v) for v in ported.values())} requirements in {len(ported)} requests; "
    f"finalise.py: {sum(len(v) for v in fin.REQS.values())} in {len(fin.REQS)}; identical: {same}")
tm = text_or_mixed_requirements(fin.SCORED)
out(f"text or mixed requirements in the scored file: {len(tm)} in {len({c for c, _, _ in tm})} requests")

out("-- python -B code/main.py with GROQ_API_KEY and OPENAI_API_KEY removed from the environment and --dotenv "
    "pointing at a file that does not exist (so the repo-root .env is not used)")
env = {k: v for k, v in os.environ.items() if k not in ("GROQ_API_KEY", "OPENAI_API_KEY")}
before = sorted(p.name for p in ROOT.iterdir())
r = subprocess.run([sys.executable, "-B", "code/main.py", "--dotenv", str(ROOT / "docs" / "checks" / "no-such.env")],
                   cwd=str(ROOT), env=env, capture_output=True, text=True)
after = sorted(p.name for p in ROOT.iterdir())
out(f"exit code: {r.returncode}")
out(f"stdout: {r.stdout.strip() or '(empty)'}")
out(f"stderr: {r.stderr.strip()}")
out(f"files added at the repo root: {sorted(set(after) - set(before))}; output.csv exists: {(ROOT / 'output.csv').exists()}")
ok = same and r.returncode == 2 and "GROQ_API_KEY is not set" in r.stderr and not (ROOT / "output.csv").exists()
out("-- python -B code/main.py with the repo-root .env (key presence checked by name only; no API call is made)")
r2 = subprocess.run([sys.executable, "-B", "code/main.py"], cwd=str(ROOT), env=env, capture_output=True, text=True)
out(f"exit code: {r2.returncode} (3 = guard passed, pipeline stops before writing)")
out(f"stdout: {r2.stdout.strip() or '(empty)'}")
out(f"stderr: {r2.stderr.strip()}")
out(f"output.csv exists: {(ROOT / 'output.csv').exists()}")
out("GUARD CHECK:", "PASS" if ok else "FAIL")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
