"""Run entry point (E50 closed): one command reproduces output.csv.

    python -B code/main.py                       offline: no API call; planner text from template (labelled)
    python -B code/main.py --mode live --live-cap 40      planner calls up to the cap, template text after it

Steps per scored request, in case_id order: evidence pack -> solver (exact MILP, shared caps, saved creative-gate
verdicts) -> writer row -> planner text (live mode) or template text -> validator (I1-I13) -> evaluator.
A trace per case goes to code/traces/runs/run_<stamp>/. evaluation/evaluation.md gets one verdict per case.

output.csv at the repository root is written only when all of these hold: one row per scored case_id (no sample id,
no duplicate, none missing); the header equals dataset/output.csv; validator 0 failures; evaluator 0 FAIL; the
creative-gate guard passes. Otherwise the rows go to docs/checks/output_partial_<stamp>.csv and the exit code is 1.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

CODE = Path(__file__).resolve().parent
ROOT = CODE.parent
sys.path.insert(0, str(CODE))
sys.path.insert(0, str(CODE / "evaluation"))

from gate.guard import EXIT_GATE_NOT_READY, GateNotReady, check_gate_ready  # noqa: E402

EXIT_PIPELINE_MISSING = 3          # kept for the guard tests; no longer returned
OFFLINE_TEXT_MODEL = "openai/gpt-oss-120b"   # D9 final; the model the packed cached replies were made with


def load_requests(path: Path) -> list:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Campaign allocation run")
    ap.add_argument("--requests", default=str(ROOT / "dataset" / "marketing_requests.csv"))
    ap.add_argument("--dotenv", default=None, help="path of the .env fallback (default: .env at the repository root)")
    ap.add_argument("--mode", choices=("offline", "live"), default="offline")
    ap.add_argument("--live-cap", type=int, default=0, help="live planner calls allowed in live mode")
    ap.add_argument("--no-final", action="store_true", help="never write the repository-root output.csv")
    ap.add_argument("--use-saved-verdicts", action="store_true",
                    help="accept the saved creative-gate verdicts (code/traces/gate/) instead of a GROQ_API_KEY; with "
                         "--mode offline the run then needs no key at all")
    ap.add_argument("--live-tests-first", action="store_true",
                    help="in live mode, send only requests whose question asks for a test (creative or test-price "
                         "rows) to the planner; the others get template text")
    a = ap.parse_args(argv)
    path = Path(a.requests)
    if not path.exists():
        print(f"STOPPED: requests file not found: {path}. No output was written.", file=sys.stderr)
        return 1
    requests = load_requests(path)
    saved = None
    if a.use_saved_verdicts:
        from pipeline import gate_verdicts as _gv
        saved = _gv()
    try:
        summary = check_gate_ready(requests, dotenv_path=a.dotenv, saved_verdicts=saved)
    except GateNotReady as e:
        print(str(e), file=sys.stderr)
        return EXIT_GATE_NOT_READY
    print(f"pre-flight passed: {summary}")

    from evaluator import evaluate
    from evidence import Dataset
    from pipeline import gate_verdicts, run_case
    from validator import validate_row
    from writer import FINAL_OUTPUT, read_header, write_rows
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ds = Dataset()
    verdicts = gate_verdicts()
    planner, s4p, model = None, None, ""
    try:
        import os
        import time
        from planner import Planner
        from providers import DiskCache, EnvConfig, GroqProvider, TokenPacer, default_config
        from providers.budget import tokens_per_minute
        cfg = default_config()
        model = (cfg.groq_model("text") or "").strip()
        if a.mode == "offline":
            # no request can be sent (live-call cap 0); replies come from the packed cache code/traces/llm_cache/
            env = dict(os.environ)
            model = model or OFFLINE_TEXT_MODEL
            env.setdefault("GROQ_TEXT_MODEL", model)        # the cache key includes the model id
            ocfg = EnvConfig(environ=env, dotenv_path=a.dotenv) if a.dotenv else EnvConfig(environ=env)
            cache = DiskCache(CODE / "traces" / "llm_cache")
            s4p = GroqProvider(live_call_cap=0, max_attempts=1, env_config=ocfg, cache=cache)
            planner = Planner(GroqProvider(live_call_cap=0, max_attempts=1, env_config=ocfg, cache=cache), model)
        elif cfg.is_set("GROQ_API_KEY") and model:
            s4p = GroqProvider(live_call_cap=0, max_attempts=1, env_config=cfg)     # directives: cache only
            if a.live_cap > 0:
                pp = GroqProvider(live_call_cap=a.live_cap, max_attempts=1, env_config=cfg)
                pp.token_pacer = TokenPacer(tokens_per_minute(cfg)[0])
                planner = Planner(pp, model, sleep=time.sleep)
    except Exception as e:  # noqa: BLE001 - the run continues with template text
        print(f"provider not available ({type(e).__name__}); template text for every case")
    trace_dir = CODE / "traces" / "runs" / f"run_{stamp}"
    trace_dir.mkdir(parents=True, exist_ok=False)
    worked = ds.sample_output()
    rows, vfail, ev, text = [], Counter(), Counter(), Counter()
    verdict_lines = []
    for req in sorted(requests, key=lambda r: int(r["case_id"].split("_")[1])):
        use = planner
        if planner is not None and a.live_tests_first:
            from planner.claims import test_required
            use = planner if test_required(req["question"]) else None
        res = run_case(ds, req, verdicts=verdicts, planner=use, s4_provider=s4p, model=model)
        row, t = res["row"], res["candidates"]
        bad = [r.name for r in validate_row(req, row, ds, t) if not r.ok]
        for b in bad:
            vfail[b] += 1
        v = evaluate(ds, req, row, expected=worked.get(req["case_id"]), done_stages=frozenset({"S2a"}),
                     dropped_ids=res["dropped"])
        ev[v.verdict] += 1
        text["llm" if res["text"] == "llm" else "template"] += 1
        rows.append(row)
        verdict_lines.append((req["case_id"], v.verdict, v.reason, v.steps, res["text"]))
        (trace_dir / f"{req['case_id']}.json").write_text(json.dumps(
            {"case_id": req["case_id"], "text": res["text"], "attempts": res["attempts"], "dropped": res["dropped"],
             "validator_failures": bad, "verdict": v.verdict, "reason": v.reason, "steps": v.steps, "row": row},
            ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        if a.mode == "live" and planner is not None and getattr(planner.provider, "live_calls", 0) >= a.live_cap:
            planner = None                                  # cap reached: template text from here on
        if a.mode == "live" and planner is not None and res["text"] in ("template (call_failed)", "template (stopped)"):
            print(f"planner stopped at {req['case_id']} ({res['text']}); template text from here on")
            planner = None
    header = read_header()
    ids = [r["case_id"] for r in rows]
    scored = {r["case_id"] for r in requests}
    sample_ids = {r["case_id"] for r in load_requests(ROOT / "dataset" / "sample_marketing_requests.csv")}
    ok_ids = len(ids) == len(set(ids)) == len(scored) and set(ids) == scored and not (set(ids) & sample_ids - scored)
    ok_header = header == list(rows[0].keys()) if rows else False
    print(f"rows {len(rows)}; ids match the scored file {ok_ids}; header exact {ok_header}")
    print(f"text: LLM {text['llm']}, template {text['template']}")
    print(f"validator failures: {sum(vfail.values())} {dict(vfail)}")
    print(f"evaluator: PASS {ev['PASS']}, PENDING {ev['PENDING']}, WARN {ev['WARN']}, FAIL {ev['FAIL']}")
    md = ["# Evaluation: one verdict per scored case", "",
          f"Run {stamp}, mode {a.mode}. Verdicts: PASS {ev['PASS']}, PENDING {ev['PENDING']}, WARN {ev['WARN']}, "
          f"FAIL {ev['FAIL']}. Text: LLM {text['llm']}, template {text['template']}. Validator failures "
          f"{sum(vfail.values())}.", "",
          "PASS: every check passes and no unfinished stage is involved. PENDING: the checks pass but the case depends on "
          "a stage not run for it (directive extraction S4, media S6, or planner text S5 where template text was used). "
          "WARN: needs a look (no allocation without a worked sample, or dropped evidence ids). FAIL: a check failed.", "",
          "| case_id | verdict | text | reason | steps |", "|---|---|---|---|---|"]
    md += [f"| {c} | {v} | {tx} | {r.replace('|', '/')} | {'; '.join(s).replace('|', '/')} |"
           for c, v, r, s, tx in verdict_lines]
    (CODE / "evaluation" / "evaluation.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(f"written: code/evaluation/evaluation.md ({len(verdict_lines)} verdicts); traces {trace_dir.relative_to(ROOT).as_posix()}")
    gate_ok = ok_ids and ok_header and not vfail and ev["FAIL"] == 0
    if gate_ok and not a.no_final:
        write_rows(FINAL_OUTPUT, rows, header, requests=requests, allow_final=True, guard_dotenv=a.dotenv,
                   saved_verdicts=saved)
        print(f"written: output.csv ({len(rows)} rows)")
        return 0
    draft = ROOT / "docs" / "checks" / f"output_partial_{stamp}.csv"
    write_rows(draft, rows, header)
    print(f"final-run gate {'passed but --no-final set' if gate_ok else 'FAILED'}; draft written: "
          f"{draft.relative_to(ROOT).as_posix()}")
    return 0 if gate_ok else 1


if __name__ == "__main__":
    sys.exit(main())
