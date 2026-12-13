"""Block 4b step 5: run the directive extractor (S4) on named requests with the live text model.

  python -B -I docs/checks/extract_run.py --cap N case_36 case_44 ... case_28 case_636

Guards, all before any call:
- GROQ_API_KEY and GROQ_TEXT_MODEL set (presence by name only; no value is printed);
- GROQ_TEXT_MODEL is in the most recent saved live list, and the most recent groq_live_check output printed
  "GROQ_TEXT_MODEL: match" (block 4b format) or the block 3 format with the id;
- one provider with live_call_cap=N and max_attempts=1; the extractor retries at most 3 times per case, and every
  attempt counts against N, so the run can never pass N calls.
Requests are looked up in both the scored and the sample files. Results: docs/checks/extract_run_<stamp>.json and
docs/checks/extract_run_<stamp>.txt (new files each run). The model id is not printed.
"""
import argparse
import json
import re
import sys
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset  # noqa: E402
from extract import DirectiveExtractor  # noqa: E402
from providers import GroqProvider, default_config  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--cap", type=int, required=True)
ap.add_argument("--prefix", default="extract_run", help="output file name prefix (a clock stamp is added)")
ap.add_argument("cases", nargs="+")
a = ap.parse_args()
if not re.fullmatch(r"[a-z0-9_]+", a.prefix):
    sys.exit("prefix must be lower-case letters, digits or _")
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
JSON_OUT, OUT = CHK / f"{a.prefix}_{STAMP}.json", CHK / f"{a.prefix}_{STAMP}.txt"
for p in (JSON_OUT, OUT):
    if p.exists():
        sys.exit(f"refusing to overwrite {p.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


def finish(code):
    OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
    sys.exit(code)


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
cfg = default_config()
for n in ("GROQ_API_KEY", "GROQ_TEXT_MODEL"):
    out(f"{n}: {' / '.join(cfg.status(n))}")
    if not cfg.is_set(n):
        out(f"Blocked: this step needs {n}. No call made.")
        finish(2)
model = cfg.groq_model("text").strip()
lists = sorted(CHK.glob("groq_models_2*.txt"))
checks = sorted(CHK.glob("groq_live_check_2*.txt"))
live_ids = {json.loads(l)["id"] for l in lists[-1].read_text(encoding="utf-8").splitlines() if l.startswith("{")}
last = checks[-1].read_text(encoding="utf-8")
confirmed = model in live_ids and ("GROQ_TEXT_MODEL: match" in last or f"GROQ_TEXT_MODEL = {model}: match" in last) \
    and "RESULT text=ok" in last
out(f"latest live list {lists[-1].name}: GROQ_TEXT_MODEL in it: {model in live_ids}")
out(f"latest live check {checks[-1].name}: text model matched and replied: {confirmed}")
if not confirmed:
    out("Blocked: GROQ_TEXT_MODEL is not a live-confirmed id. No call made.")
    finish(2)

ds = Dataset()
reqs = {r["case_id"]: r for r in ds.requests("marketing_requests.csv") + ds.requests("sample_marketing_requests.csv")}
missing = [c for c in a.cases if c not in reqs]
if missing:
    out(f"unknown case_ids: {missing}. No call made.")
    finish(2)
prov = GroqProvider(live_call_cap=a.cap, max_attempts=1, env_config=cfg)
ex = DirectiveExtractor(provider=prov, model=model)
out(f"live-call cap for this run: {a.cap}")
for cid in a.cases:
    r = ex.extract(reqs[cid])
    out(f"   {cid:9s} signals={r.signals} status={r.status} attempts={r.attempts} live={r.live_calls} "
        f"cache_hit={r.cache_hit} rejected={len(r.rejected)} {r.error[:100]}")
    for fld, why in r.rejected:
        out(f"      rejected {fld}: {why}")
s = ex.summary()
JSON_OUT.write_text(json.dumps({"created": STAMP, "summary": s, "results": [asdict(r) for r in ex.results]},
                               indent=1, ensure_ascii=False, default=list) + "\n", encoding="utf-8", newline="\n")
out(f"requests {s['requests']}; with a signal {s['with_signal']}; ok {s['ok']}; failed cases {s['failed']}")
out(f"calls made: {prov.live_calls} (cap {a.cap}); cache hits: {s['cache_hits']}; "
    f"values rejected for not being verbatim: {s['rejected_values']}")
out(f"saved: {JSON_OUT.relative_to(ROOT).as_posix()}")
finish(0 if not s["failed"] else 1)
