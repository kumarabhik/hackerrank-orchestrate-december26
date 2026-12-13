"""Builds (or lists, with --dry-run) code.zip from the contents of code/, following SUBMISSION.md and README.md.

  python -B -I docs/checks/package_code_zip.py --dry-run              list what would be packed, and what is excluded
  python -B -I docs/checks/package_code_zip.py --self-test            build a temp tree with decoy files and check they are excluded
  python -B -I docs/checks/package_code_zip.py --write code.zip       write the archive (NOT run in block 2a.5)

The archive root is the contents of code/, so evaluation/evaluation.md and evaluation/usage_report.md land at the root.
It stops with exit code 2 if any packed file looks like it holds an API key.
"""
import argparse
import fnmatch
import re
import sys
import tempfile
import zipfile
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[2]

EXCLUDED_DIRS_ANYWHERE = {"__pycache__", ".venv", "venv", "env", "node_modules", ".git", ".idea", ".vscode",
                          ".pytest_cache", ".mypy_cache", ".ruff_cache", "build", "dist"}
EXCLUDED_TOP_LEVEL_DIRS = {"cache"}                    # code/cache/ (LLM cache). code/traces/ IS packed (E36, D7)
EXCLUDED_FILE_PATTERNS = ["*.pyc", "*.pyo", "*.log", "log.txt", "*.key", "*.pem", "*.p12", "*.pfx", "id_rsa*",
                          "*secret*", "*credential*", "*.zip", "output.csv", "*.swp", ".DS_Store"]
KEY_RX = re.compile(r"sk-[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----")
EXIT_ENV_FILE = 3


def is_env_file(name: str) -> bool:
    """.env, .env.<anything> and <anything>.env are refused, except .env.example (names only; never opened)."""
    n = name.lower()
    if n == ".env.example":
        return False
    return n == ".env" or n.startswith(".env.") or n.endswith(".env")


def exclusion_reason(rel: Path):
    parts = rel.parts
    for d in parts[:-1]:
        if d in EXCLUDED_DIRS_ANYWHERE:
            return f"directory {d}/"
    if len(parts) > 1 and parts[0] in EXCLUDED_TOP_LEVEL_DIRS:
        return f"top-level directory code/{parts[0]}/"
    name = parts[-1]
    for pat in EXCLUDED_FILE_PATTERNS:
        if fnmatch.fnmatch(name.lower(), pat.lower()):
            return f"file pattern {pat}"
    return None


def plan(code_dir: Path):
    """Return (packed, skipped, refused). Env files are refused before any other rule and are never read."""
    packed, skipped, refused = [], [], []
    for p in sorted(code_dir.rglob("*")):
        if p.is_dir():
            continue
        rel = p.relative_to(code_dir)
        if is_env_file(rel.name):
            refused.append(rel)
            continue
        why = exclusion_reason(rel)
        (skipped if why else packed).append((rel, why) if why else rel)
    return packed, skipped, refused


def key_scan(code_dir: Path, packed):
    hits = []
    for rel in packed:
        try:
            if KEY_RX.search((code_dir / rel).read_text(encoding="utf-8", errors="ignore")):
                hits.append(rel.as_posix())
        except OSError:
            pass
    return hits


def report(code_dir: Path):
    packed, skipped, refused = plan(code_dir)
    print(f"code dir: {code_dir.as_posix()}")
    print(f"WOULD PACK ({len(packed)} files):")
    for rel in packed:
        print("   +", rel.as_posix())
    print(f"EXCLUDED ({len(skipped)} files):")
    for rel, why in skipped:
        print("   -", rel.as_posix(), f"  [{why}]")
    print(f"REFUSED env files ({len(refused)}; names only, contents not read):")
    for rel in refused:
        print("   !", rel.as_posix())
    root_env = sorted(p.name for p in code_dir.parent.iterdir() if p.is_file() and is_env_file(p.name))
    print(f"env files at the repository root, outside the packed tree (not packed, not read): {root_env}")
    hits = key_scan(code_dir, packed)
    print("key-pattern hits in packed files:", len(hits), hits)
    return packed, skipped, hits, refused


def self_test():
    with tempfile.TemporaryDirectory() as t:
        code = Path(t) / "code"
        keep = ["main.py", "solver/milp.py", "evaluation/evaluation.md", "providers/models.json", "requirements.txt",
                "traces/usage.jsonl", "traces/agent/case_1.json"]
        decoys = ["__pycache__/a.cpython-311.pyc", "solver/__pycache__/m.cpython-311.pyc",
                  "cache/llm/abc.json", "run.log", "log.txt", "keys.key", "private.pem", ".env", ".env.local",
                  "my_secret.txt", "old/code.zip", "output.csv", ".venv/lib/x.py", "node_modules/p/i.js"]
        for rel in keep + decoys:
            f = code / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("x\n", encoding="utf-8")
        print("-- self-test 1: temporary tree with decoys (the real repo is not touched)")
        packed, skipped, hits, refused = report(code)
        got = {p.as_posix() for p in packed}
        bad_in = sorted(got - set(keep))
        missing = sorted(set(keep) - got)
        print(f"decoys that were packed: {bad_in}")
        print(f"files that should be packed but were not: {missing}")
        refused_names = sorted(r.as_posix() for r in refused)
        print(f"env decoys refused: {refused_names}")
        ok1 = not bad_in and not missing and not hits and refused_names == [".env", ".env.local"]
        print("SELF-TEST 1 (exclusions; traces packed; env files refused):", "PASS" if ok1 else "FAIL")
        # self-test 2: a key-shaped string inside a packed trace must be caught. The fake value is assembled at
        # run time so this source file holds no key-shaped literal; it is never printed.
        leak = code / "traces" / "agent" / "leak.json"
        leak.write_text('{"note": "' + "gs" + "k_" + "Z" * 40 + '"}\n', encoding="utf-8")
        print("-- self-test 2: a packed trace containing a key-shaped string")
        _, _, hits2, _ = report(code)
        ok2 = hits2 == ["traces/agent/leak.json"]
        print("SELF-TEST 2 (key scan catches a leak in traces/):", "PASS" if ok2 else "FAIL")
        ok = ok1 and ok2
        print("SELF-TEST:", "PASS" if ok else "FAIL")
        return ok


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--write", metavar="OUT.zip")
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)
    code_dir = Path(a.root) / "code"
    packed, skipped, hits, refused = report(code_dir)
    if refused:
        print(f"STOP: env file(s) found in the build tree: {[r.as_posix() for r in refused]}. "
              f"They were not read and nothing was written. Move them out of code/.")
        sys.exit(EXIT_ENV_FILE)
    if hits:
        print("STOP: a packed file matches a key pattern")
        sys.exit(2)
    if a.write:
        out = Path(a.write)
        if out.exists():
            sys.exit(f"refusing to overwrite {out}; move the old archive aside first")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in packed:
                z.write(code_dir / rel, rel.as_posix())
        print("wrote", out)
    elif not a.dry_run:
        print("nothing written (use --write OUT.zip)")
