"""Block 5a step 11: live calls still needed, per stage, and days at the daily cap. No API call.

Stage rules (from the Block 5 prompt and code, no guess):
- 5b S4 self-check re-run: at most 8 calls (prompt). 5c gate live run: at most 40. 5d planner samples: at most 40.
- Full run S4 directive extraction: requests with a directive signal (extract/signals.py), 1 call each.
- Full run S2a creative gate: text/mixed (request, ad) pairs (gate/requirements.py + classify_requirement).
- Full run S5 planner: 1 call per scored request; up to 3 attempts before the deterministic fallback.
- S6 media (D15): each unique image by sha256 once; videos: 5 frames each. Whether the vision model takes the 5
  frames in one call is not verified, so the range is 1 to 5 calls per unique video.
- S7b judge (5f): 1 call per scored request; up to 3 attempts.
- Minimum assumes every call succeeds first time; maximum assumes 3 attempts per call (the failure stop rule).
- Cache hits cost 0 calls. Calls already logged in code/traces/usage.jsonl are reported, not subtracted.
Daily cap: LLM_DAILY_REQUEST_CAP when set (value not printed), else 200.
Run: python -B -I docs/checks/remaining_calls.py
"""
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset, candidates  # noqa: E402
from extract.signals import request_signals  # noqa: E402
from gate import classify_requirement  # noqa: E402
from gate.requirements import extract_requirements  # noqa: E402
from providers import default_config  # noqa: E402


def main():
    ds = Dataset()
    reqs = ds.requests("marketing_requests.csv")
    s4 = sum(1 for r in reqs if request_signals(r))
    pairs = 0
    for r in reqs:
        rq = extract_requirements(r["question"])
        if not rq:
            continue
        ads = {c["ad"] for c in candidates(ds, r)
               if c["elig"] == 1 and c["src"] == "campaign" and c["camp"] == r["campaign_id"]}
        for _, phrase in rq:
            if classify_requirement(phrase)[0] in ("text", "mixed"):
                pairs += len(ads)
    media = sorted((ROOT / "dataset" / "media").rglob("*.*"))
    uniq = {}
    for m in media:
        uniq.setdefault(hashlib.sha256(m.read_bytes()).hexdigest(), m.suffix.lower())
    img = sum(1 for s in uniq.values() if s == ".jpg")
    vid = sum(1 for s in uniq.values() if s == ".mp4")
    n = len(reqs)
    stages = [
        ("5b S4 self-check + 2 samples", 8, 8),
        ("5c gate live run", 40, 40),
        ("5d planner on 37 samples", 37, 40),
        ("5e S6 images (unique sha256)", img, img * 3),
        ("5e S6 videos (5 frames each)", vid, vid * 5 * 3),
        ("5f judge on 37 samples", 37, 37 * 3),
        ("5i S4 directive extraction", s4, s4 * 3),
        ("5i S2a creative gate pairs", pairs, pairs * 3),
        ("5i S5 planner", n, n * 3),
        ("5i S7b judge", n, n * 3),
    ]
    cfg = default_config()
    cap, src = 200, "not set; default 200"
    if cfg.is_set("LLM_DAILY_REQUEST_CAP"):
        try:
            cap, src = int(cfg.get_value("LLM_DAILY_REQUEST_CAP")), "LLM_DAILY_REQUEST_CAP set (value used)"
        except ValueError:
            src = "set but not a whole number; default 200"
    used = Counter()
    up = ROOT / "code" / "traces" / "usage.jsonl"
    if up.exists():
        for ln in up.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                used[json.loads(ln).get("status", "?")] += 1
    print(f"media files {len(media)}, unique by sha256 {len(uniq)} (images {img}, videos {vid})")
    print(f"daily cap: {cap} ({src})")
    print(f"usage.jsonl lines so far: {sum(used.values())} {dict(used)}")
    print(f"{'stage':34s} {'min':>6s} {'max':>6s} {'days min':>9s} {'days max':>9s}")
    tmin = tmax = 0
    for name, lo, hi in stages:
        tmin += lo
        tmax += hi
        print(f"{name:34s} {lo:6d} {hi:6d} {math.ceil(lo / cap):9d} {math.ceil(hi / cap):9d}")
    print(f"{'TOTAL':34s} {tmin:6d} {tmax:6d} {math.ceil(tmin / cap):9d} {math.ceil(tmax / cap):9d}")
    print("days per stage are rounded up separately; the total row is the total calls divided by the cap")


if __name__ == "__main__":
    main()
