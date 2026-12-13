"""CSV writer for output rows (S3).

- The header is exactly the header of dataset/output.csv (read at run time, not copied into code).
- LF line endings, UTF-8 without BOM, csv quoting as needed.
- Atomic: rows go to a temporary file in the target folder, which is then renamed over the target. A failure
  leaves any existing target untouched.
- The repository-root output.csv is refused unless (1) the creative-gate guard passes (code/gate/guard.py) and
  (2) the caller passes allow_final=True, which the run entry point sets only on the user's go-ahead (AGENTS.md R6).
"""
from __future__ import annotations

import csv
import os
import tempfile
from pathlib import Path
from typing import Iterable, Mapping, Optional, Sequence, Union

CODE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CODE_DIR.parent
FINAL_OUTPUT = REPO_ROOT / "output.csv"


class WriteRefused(RuntimeError):
    pass


def read_header(dataset_dir: Union[str, Path] = REPO_ROOT / "dataset") -> list:
    with open(Path(dataset_dir) / "output.csv", encoding="utf-8", newline="") as f:
        return next(csv.reader(f))


def is_final_output(path: Union[str, Path]) -> bool:
    return Path(path).resolve() == FINAL_OUTPUT.resolve()


def write_rows(path: Union[str, Path], rows: Iterable[Mapping], header: Sequence[str], *,
               requests: Optional[list] = None, allow_final: bool = False, guard_env: Optional[Mapping] = None,
               guard_dotenv=None, saved_verdicts: Optional[Mapping] = None) -> Path:
    path = Path(path)
    if is_final_output(path):
        from gate.guard import GateNotReady, check_gate_ready
        if not allow_final:
            raise WriteRefused("refusing to write the repository-root output.csv: the final run needs the user's "
                               "go-ahead (allow_final=True). Write a draft under docs/checks/ instead.")
        if requests is None:
            raise WriteRefused("refusing to write output.csv: the requests are needed to run the creative-gate guard")
        try:
            check_gate_ready(requests, env=guard_env, dotenv_path=guard_dotenv, saved_verdicts=saved_verdicts)
        except GateNotReady as e:
            raise WriteRefused(f"refusing to write output.csv: {e}") from None
    rows = list(rows)
    for r in rows:
        extra = set(r) - set(header)
        if extra:
            raise ValueError(f"row {r.get('case_id')} has columns not in the header: {sorted(extra)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(header), lineterminator="\n")
            w.writeheader()
            for r in rows:
                w.writerow({k: r.get(k, "") for k in header})
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return path
