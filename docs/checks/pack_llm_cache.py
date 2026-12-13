"""Copy the cached model replies the planner and directive stages used into code/traces/llm_cache/ (packed in
code.zip), so the offline run reproduces the LLM rows with no call. Source: code/cache/llm/<prompt_hash>.json for
every usage.jsonl line of stage planner or directive_extract. Existing target files are not overwritten. Each copy
is scanned for key patterns and organisation ids (counts only).
Run: python -B -I docs/checks/pack_llm_cache.py
"""
import json
import re
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers.base import _ORG_SHAPES  # noqa: E402

KEY_RX = re.compile(r"sk-[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}")
SRC, DST = ROOT / "code/cache/llm", ROOT / "code/traces/llm_cache"
hashes = {json.loads(l)["prompt_hash"] for l in (ROOT / "code/traces/usage.jsonl").read_text(encoding="utf-8").splitlines()
          if l.strip() and json.loads(l).get("stage") in ("planner", "directive_extract") and json.loads(l).get("prompt_hash")}
DST.mkdir(parents=True, exist_ok=True)
copied = present = missing = k = o = 0
for h in sorted(hashes):
    s, d = SRC / f"{h}.json", DST / f"{h}.json"
    if not s.exists():
        missing += 1
        continue
    if d.exists():
        present += 1
    else:
        shutil.copyfile(s, d)
        copied += 1
    t = d.read_text(encoding="utf-8")
    k += len(KEY_RX.findall(t))
    o += len(_ORG_SHAPES.findall(t))
print(f"prompt hashes {len(hashes)}; copied {copied}; already present {present}; not in the cache (failed calls) "
      f"{missing}; key patterns {k}; organisation ids {o}")
sys.exit(0 if k == o == 0 else 1)
