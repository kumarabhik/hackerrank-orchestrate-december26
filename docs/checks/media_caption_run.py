"""S6 vision pass (block 6 step 1): caption unique images by sha256, at most --cap live calls.
Order: images of ads in requests with a creative requirement first (the creative gate needs them), then the rest by
sha256. Guards: key and model by name only; GROQ_VISION_MODEL in the latest saved live list; daily cap.
Run: python -B -I docs/checks/media_caption_run.py --cap 25
Writes docs/checks/media_caption_run_<stamp>.txt.
"""
import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from gate.requirements import extract_requirements  # noqa: E402
from media.captions import caption, stored, unique_images  # noqa: E402
from providers import GroqProvider, TokenPacer, default_config, redact_org  # noqa: E402
from providers.budget import daily_cap, live_calls_on, tokens_per_minute  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--cap", type=int, required=True)
a = ap.parse_args()
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = CHK / f"media_caption_run_{STAMP}.txt"
LINES = []


def out(s=""):
    print(s, flush=True)
    LINES.append(str(s))


def finish(code):
    OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    print(f"written: {OUT.relative_to(ROOT).as_posix()}")
    sys.exit(code)


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
cfg = default_config()
for n in ("GROQ_API_KEY", "GROQ_VISION_MODEL"):
    out(f"{n}: {' / '.join(cfg.status(n))}")
    if not cfg.is_set(n):
        out(f"Blocked: this step needs {n}. Please set it in .env on your machine and tell me when it is set. "
            f"I will not ask you to paste the value.")
        finish(2)
vid = cfg.groq_model("vision").strip()
lists = sorted(CHK.glob("groq_models_2*.txt"))
live = {json.loads(l)["id"] for l in lists[-1].read_text(encoding="utf-8").splitlines() if l.startswith("{")}
out(f"GROQ_VISION_MODEL in the latest live list ({lists[-1].name}): {vid in live}")
if vid not in live:
    out("Blocked: GROQ_VISION_MODEL is not in the live model list. No call made.")
    finish(2)
cap_day, _ = daily_cap(cfg)
today = live_calls_on(ROOT / "code" / "traces" / "usage.jsonl")
run_cap = min(a.cap, cap_day - today)
out(f"live calls today {today} of {cap_day}; run cap {run_cap}")
ds = Dataset()
gated_media = set()
for r in ds.requests("marketing_requests.csv") + ds.requests("sample_marketing_requests.csv"):
    if extract_requirements(r["question"]):
        for c in candidates(ds, r):
            if c["src"] == "campaign" and c["camp"] == r["campaign_id"]:
                gated_media.add(ds.ads[c["ad"]]["media_path"])
imgs = unique_images()
order = sorted(imgs, key=lambda s: (not any(p in gated_media for p in imgs[s]), s))
out(f"unique images {len(imgs)}; of them used by ads in requests with a creative requirement "
    f"{sum(1 for s in imgs if any(p in gated_media for p in imgs[s]))}; already stored {sum(1 for s in imgs if stored(s))}")
prov = GroqProvider(live_call_cap=run_cap, max_attempts=1, env_config=cfg, vision_confirmed=True)
tpm, _ = tokens_per_minute(cfg)
prov.token_pacer = TokenPacer(tpm)
st = Counter()
for sha in order:
    if prov.live_calls >= run_cap and not stored(sha):
        st["not reached (cap)"] += 1
        continue
    try:
        r = caption(prov, vid, sha, imgs[sha])
    except Exception as e:  # noqa: BLE001 - provider errors are redacted
        st["failed"] += 1
        out(redact_org(f"   {sha[:12]} FAILED: {type(e).__name__}: {str(e)[:120]}"))
        if type(e).__name__ == "CallCapExceeded":
            st["failed"] -= 1
            st["not reached (cap)"] += 1
        continue
    st[r["status"]] += 1
    if r["status"] == "stored":
        out(f"   {sha[:12]} stored ({r['output_tokens']} output tokens, finish {r['finish_reason']}): "
            f"{r['caption'][:90].replace(chr(10), ' ')}")
    elif r["status"] == "failed":
        out(f"   {sha[:12]} FAILED: {r['reason']}")
done = sum(1 for s in imgs if stored(s))
out(f"\nresult: {dict(st)}; live calls {prov.live_calls}; 429 waits {len(prov.rate_limit_waits)}")
out(f"images captioned (stored) now: {done} of {len(imgs)}; remaining images {len(imgs) - done}; videos not started "
    f"(only after all images)")
finish(0)
