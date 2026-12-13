"""Block 4c step 1: which modules under code/ have tests, measured by execution, plus a full offline run.

For each test file (code/**/test_*.py) a separate process runs its tests with a profiler hook that records every
code/ file whose functions are called. A module counts as tested by a test file only if that file runs its code.
"direct" means the test file imports the module by name; "indirect" means it is only reached through another module.
No API call: the tests use fake clients, and the provider tests never read the real .env.
Run: python -B -I docs/checks/test_inventory.py      Writes docs/checks/test_inventory_<stamp>.txt (new file).
"""
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
CODE = ROOT / "code"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"test_inventory_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


RUNNER = r"""
import io, json, sys, unittest
from pathlib import Path
code = Path(sys.argv[1]).resolve()
test = Path(sys.argv[2]).resolve()
seen = set()
def prof(frame, event, arg):
    if event == "call":
        f = frame.f_code.co_filename
        if f.startswith(str(code)):
            seen.add(f)
sys.setprofile(prof)
buf = io.StringIO()
res = unittest.TextTestRunner(stream=buf, verbosity=0).run(
    unittest.defaultTestLoader.discover(str(test.parent), pattern=test.name, top_level_dir=str(test.parent)))
sys.setprofile(None)
print("@@" + json.dumps({"run": res.testsRun, "failures": len(res.failures), "errors": len(res.errors),
                         "files": sorted(seen)}))
"""
SUBPROC_HINT = {"code/main.py": "code/gate/test_guard.py",              # run as a subprocess, so the profiler cannot see it
                "code/evaluation/main.py": "code/evaluation/test_main.py"}

out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
tests = sorted(p for p in CODE.rglob("test_*.py") if "__pycache__" not in p.parts)
modules = sorted(p for p in CODE.rglob("*.py") if "__pycache__" not in p.parts and not p.name.startswith("test_"))
runs, covered = {}, {}
for t in tests:
    r = subprocess.run([sys.executable, "-B", "-I", "-c", RUNNER, str(CODE), str(t)], capture_output=True, text=True,
                       cwd=str(ROOT))
    line = next((l for l in r.stdout.splitlines() if l.startswith("@@")), None)
    if line is None:
        out(f"RUN ERROR {t.relative_to(ROOT).as_posix()}: {r.stderr.strip()[-300:]}")
        continue
    d = json.loads(line[2:])
    rel_t = t.relative_to(ROOT).as_posix()
    runs[rel_t] = d
    for f in d["files"]:
        covered.setdefault(Path(f).resolve().relative_to(ROOT).as_posix(), []).append(rel_t)


def imports(test_rel, mod_rel):
    """True when the test file names the module in an import (e.g. 'from solver.allocate import' or 'import x')."""
    src = (ROOT / test_rel).read_text(encoding="utf-8")
    parts = Path(mod_rel).with_suffix("").parts[1:]          # drop "code"
    dotted = ".".join(p for p in parts if p != "__init__")
    pkg = parts[0]
    names = re.findall(r"^\s*from\s+([\w.]+)\s+import|^\s*import\s+([\w.]+)", src, re.M)
    mods = {a or b for a, b in names}
    return dotted in mods or (parts[-1] == "__init__" and pkg in mods) or (len(parts) == 1 and dotted in src)


out("\n== Test files (last full run = this run)")
total = ok_total = 0
for t, d in runs.items():
    ok = d["failures"] == 0 and d["errors"] == 0
    total += d["run"]
    ok_total += d["run"] if ok else d["run"] - d["failures"] - d["errors"]
    out(f"   {t:38s} tests {d['run']:3d}  {'passed' if ok else 'FAILED'}")
out(f"full offline suite: {ok_total} of {total} tests passed across {len(runs)} test files")

out("\n== Modules under code/ (one row per file)")
out(f"   {'module':32s} {'tested':7s} {'how':9s} test files (tests in them; passed)")
untested = []
for m in modules:
    rel = m.relative_to(ROOT).as_posix()
    ts = sorted(set(covered.get(rel, [])))
    if rel in SUBPROC_HINT and not ts:
        ts = [SUBPROC_HINT[rel]]
        how = "subprocess"
    elif ts:
        how = "direct" if any(imports(t, rel) for t in ts) else "indirect"
    else:
        how = "-"
    desc = "; ".join(f"{Path(t).name} ({runs[t]['run']}; {'yes' if runs[t]['failures'] + runs[t]['errors'] == 0 else 'NO'})"
                     for t in ts if t in runs)
    out(f"   {rel:32s} {'yes' if ts else 'no':7s} {how:9s} {desc or '-'}")
    if not ts:
        untested.append(rel)
out(f"\nmodules: {len(modules)}; with tests: {len(modules) - len(untested)}; without: {len(untested)} {untested}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
