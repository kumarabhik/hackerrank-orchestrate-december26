"""Block 5d-finish step 2 (E76): move the three files that hold an organisation id to docs/checks/quarantine/, and
write redacted copies (ids replaced by "<redacted-org>") under new clock-stamped names. Nothing is deleted; no
match is printed (only paths, sha256 and counts). Refuses to run twice (the sources must exist, targets must not).
Run: python -B -I docs/checks/quarantine_e76.py
"""
import hashlib
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers.base import _ORG_SHAPES, redact_org  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
Q = ROOT / "docs" / "checks" / "quarantine"
FILES = [
    (ROOT / "docs/checks/planner_samples_20261213T065841Z.txt", Q / "planner_samples_20261213T065841Z.txt",
     ROOT / f"docs/checks/planner_samples_20261213T065841Z_redacted_{STAMP}.txt"),
    (ROOT / "code/traces/runs/20261213T065841Z/case_01.json", Q / "runs_20261213T065841Z/case_01.json",
     ROOT / f"code/traces/runs/20261213T065841Z_redacted_{STAMP}/case_01.json"),
    (ROOT / "code/traces/runs/20261213T065841Z/case_02.json", Q / "runs_20261213T065841Z/case_02.json",
     ROOT / f"code/traces/runs/20261213T065841Z_redacted_{STAMP}/case_02.json"),
]
for src, dst, red in FILES:
    if not src.exists() or dst.exists() or red.exists():
        sys.exit(f"refusing: source missing or target exists for {src.relative_to(ROOT).as_posix()}")
print(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
for src, dst, red in FILES:
    b = src.read_bytes()
    h = hashlib.sha256(b).hexdigest()
    n = len(_ORG_SHAPES.findall(b.decode("utf-8")))
    dst.parent.mkdir(parents=True, exist_ok=True)
    red.parent.mkdir(parents=True, exist_ok=True)
    red.write_text(redact_org(b.decode("utf-8")), encoding="utf-8", newline="\n")
    shutil.move(str(src), str(dst))
    moved_ok = hashlib.sha256(dst.read_bytes()).hexdigest() == h
    print(f"{src.relative_to(ROOT).as_posix()}  sha256 {h}  id matches {n}")
    print(f"   moved to {dst.relative_to(ROOT).as_posix()} (hash unchanged {moved_ok})")
    print(f"   redacted copy {red.relative_to(ROOT).as_posix()} (id matches {len(_ORG_SHAPES.findall(red.read_text(encoding='utf-8')))})")
left = Path(ROOT / "code/traces/runs/20261213T065841Z")
print(f"original run folder now holds: {sorted(p.name for p in left.iterdir()) if left.exists() else 'folder absent'}")
