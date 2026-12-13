"""Print the cached raw extractor reply for named cases (no API call; reads code/cache/llm only).

The cache key is rebuilt from the same inputs the extractor used (provider, model, temperature, max_tokens, prompt).
The model id is read through the loader and is not printed.
Run: python -B -I docs/checks/extract_cache_inspect.py case_636 [...]
Writes docs/checks/extract_cache_inspect_<stamp>.txt (new file each run).
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset  # noqa: E402
from extract.extractor import SYSTEM, build_user_prompt  # noqa: E402
from providers import DiskCache, cache_key, default_config  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"extract_cache_inspect_{STAMP}.txt"
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


model = default_config().groq_model("text").strip()
ds = Dataset()
reqs = {r["case_id"]: r for r in ds.requests("marketing_requests.csv") + ds.requests("sample_marketing_requests.csv")}
cache = DiskCache()
for cid in sys.argv[1:]:
    k = cache_key("groq", model, 0, 2000, SYSTEM, build_user_prompt(reqs[cid]))
    hit = cache.get(k)
    out(f"{cid}: cache entry {'found' if hit else 'MISSING'} (key {k[:12]}…)")
    if hit:
        try:
            out(json.dumps(json.loads(hit["text"]), indent=1, ensure_ascii=False))
        except ValueError:
            out(hit["text"])
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
