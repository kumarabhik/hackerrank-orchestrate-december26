"""Block 4 step 6: run the directive extractor (S4) on the 37 sample requests with the live text model.

Guards, all checked before any call:
- GROQ_API_KEY and GROQ_TEXT_MODEL are set (presence by name only);
- GROQ_TEXT_MODEL appears in the most recent saved live list (docs/checks/groq_models_<stamp>.txt), and the most
  recent groq_live_check output prints "match" for it; otherwise the run stops with "Blocked" and makes no call;
- one provider with live_call_cap=40 and max_attempts=1; the extractor retries at most 3 times per case.
Writes docs/checks/extract_samples_<stamp>.json and docs/checks/extract_samples_run_<stamp>.txt (new files).
Run: python -B -I docs/checks/extract_samples_run.py
"""
import json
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

CAP = 40
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
JSON_OUT, OUT = CHK / f"extract_samples_{STAMP}.json", CHK / f"extract_samples_run_{STAMP}.txt"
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
live_ids = {json.loads(l)["id"] for l in lists[-1].read_text(encoding="utf-8").splitlines() if l.startswith("{")} if lists else set()
last_check = checks[-1].read_text(encoding="utf-8") if checks else ""
in_list = model in live_ids
checked = f"GROQ_TEXT_MODEL = {model}: match" in last_check
out(f"latest live list: {lists[-1].name if lists else 'none'}; GROQ_TEXT_MODEL in it: {in_list}")
out(f"latest live check: {checks[-1].name if checks else 'none'}; it printed 'match' for this id: {checked}")
if not (in_list and checked):
    out("Blocked: GROQ_TEXT_MODEL is not a live-confirmed id. Save the chosen id in .env, re-run "
        "docs/checks/groq_live_check.py, then this script. No call made.")
    out("live calls in this run: 0")
    finish(2)

prov = GroqProvider(live_call_cap=CAP, max_attempts=1, env_config=cfg)
ex = DirectiveExtractor(provider=prov, model=model)
ds = Dataset()
for r in ds.requests("sample_marketing_requests.csv"):
    res = ex.extract(r)
    if res.status != "no_signal":
        out(f"   {res.case_id:9s} signals={res.signals} status={res.status} attempts={res.attempts} "
            f"live={res.live_calls} cache_hit={res.cache_hit} rejected={len(res.rejected)} {res.error[:80]}")
s = ex.summary()
JSON_OUT.write_text(json.dumps({"model": model, "summary": s, "results": [asdict(r) for r in ex.results]},
                               indent=1, ensure_ascii=False, default=list) + "\n", encoding="utf-8", newline="\n")
out(f"requests {s['requests']}; with a signal {s['with_signal']}; ok {s['ok']}; failed {s['failed']}")
out(f"live calls: {s['live_calls']} (cap {CAP}); cache hits: {s['cache_hits']}; rejected values: {s['rejected_values']}")
out(f"saved: {JSON_OUT.relative_to(ROOT).as_posix()}")
finish(0 if not s["failed"] else 1)
