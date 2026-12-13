"""Block 5d-final step 2: find any length limit on the rationale in problem_statement.md, SUBMISSION.md and README.md.
Prints every line that mentions the rationale, and every line that pairs a length word with a number. Read-only.
Run: python -B -I docs/checks/rationale_limit_trace.py
"""
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
LEN = re.compile(r"\b(characters?|chars?|words?|sentences?|lines?|length|at most|no more than|maximum|limit)\b", re.I)
found = []
for name in ("problem_statement.md", "SUBMISSION.md", "README.md"):
    for i, ln in enumerate((ROOT / name).read_text(encoding="utf-8").splitlines(), 1):
        if re.search(r"rationale", ln, re.I):
            print(f"{name}:{i}: {ln.strip()}")
            if LEN.search(ln) and re.search(r"\d", ln):
                found.append((name, i, ln.strip()))
print("lines that mention the rationale AND a length word with a number:", len(found))
for f in found:
    print("   ", f)
print("RESULT:", "limit stated" if found else "no limit stated")
