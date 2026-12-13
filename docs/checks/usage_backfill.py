"""Block 4c step 3: reconcile code/traces/usage.jsonl with the block reports and append one backfill line.

Reported live calls before this block: block 3: 1 (models.list); block 4: 1 (models.list); block 4b: 12 (models.list,
text check, vision check that failed with HTTP 400, 8 extractions, vision re-check). Total 14. The failed block 4b
vision call raised before the logger ran, so the file has 13 lines. This script appends exactly one line for it
(status "failed (backfilled)", error_code 400, timestamp = the clock now; the original call time was not logged;
the source is groq_live_check_20261213T053027Z.txt). Earlier lines are not changed: the script checks that the
first N bytes are identical before and after. The model id is read through the loader and is not printed.
Run once: python -B -I docs/checks/usage_backfill.py     Writes docs/checks/usage_backfill_<stamp>.txt.
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers import UsageLog, default_config  # noqa: E402

LOG = ROOT / "code" / "traces" / "usage.jsonl"
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"usage_backfill_{STAMP}.txt"
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


REPORTED = {"block 3": 1, "block 4": 1, "block 4b": 12}
raw = LOG.read_bytes()
recs = [json.loads(l) for l in raw.decode("utf-8").splitlines()]
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
out(f"usage.jsonl lines before: {len(recs)}; cache-hit lines: {sum(1 for r in recs if r.get('cache_hit'))}; "
    f"by stage: {dict(sorted({r['stage']: sum(1 for x in recs if x['stage'] == r['stage']) for r in recs}.items()))}")
out(f"live calls in the block reports: {REPORTED} -> total {sum(REPORTED.values())}")
already = [r for r in recs if r.get("status") == "failed (backfilled)"]
if already:
    out(f"a backfill line already exists ({len(already)}); nothing appended")
else:
    vision = (default_config().groq_model("vision") or "").strip()
    UsageLog(LOG).write(provider="groq", model=vision, stage="model_check_vision", case_id="", input_tokens=0,
                        output_tokens=0, latency_s=None, cache_hit=False, prompt_hash="",
                        status="failed (backfilled)", error_code=400)
    out("appended 1 line: provider groq, model from GROQ_VISION_MODEL (not printed), stage model_check_vision, "
        "status 'failed (backfilled)', error_code 400, source groq_live_check_20261213T053027Z.txt")
after = LOG.read_bytes()
out(f"earlier bytes unchanged: {hashlib.sha256(after[:len(raw)]).hexdigest() == hashlib.sha256(raw).hexdigest()}")
recs2 = [json.loads(l) for l in after.decode("utf-8").splitlines()]
live = [r for r in recs2 if not r.get("cache_hit")]
out(f"usage.jsonl lines after: {len(recs2)}; live-call lines (not cache hits): {len(live)}; "
    f"reported live calls: {sum(REPORTED.values())}; match: {len(live) == sum(REPORTED.values())}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
