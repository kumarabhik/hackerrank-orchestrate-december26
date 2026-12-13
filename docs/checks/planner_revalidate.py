"""Block 5d-final step 7: apply the D19 rules to the completed cases of a traced planner run by re-validating their
cached raw replies. No live call (planner/replay.py: provider live_call_cap 0).

Per case: rebuild each sent prompt, read the cached reply, check it with the current rules (planner.check_reply:
ids, numbers with the derived list, 600-character rationale, I12, I13, dropped ids). The first attempt that passes
is merged into the writer row; then the validator (I1-I13) and the evaluator (with the dropped ids) run on it. A case
with no passing attempt fails and is listed with its reasons.
Run: python -B -I docs/checks/planner_revalidate.py code/traces/runs/<stamp>
Writes docs/checks/planner_revalidate_<stamp>.txt and .json (accepted rows and failures).
"""
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "code" / "evaluation"))
from evaluator import evaluate  # noqa: E402
from planner import check_reply, merge  # noqa: E402
from planner.planner import _ids  # noqa: E402
import planner.replay as rp  # noqa: E402
from planner.replay import cached_attempts, case_context, s4_directives  # noqa: E402
from providers import GroqProvider, default_config  # noqa: E402
from validator import validate_row  # noqa: E402
from writer import build_row  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT, JOUT = CHK / f"planner_revalidate_{STAMP}.txt", CHK / f"planner_revalidate_{STAMP}.json"
LINES = []


def out(s=""):
    print(s, flush=True)
    LINES.append(str(s))


folder = ROOT / sys.argv[1]
cfg = default_config()
prov = GroqProvider(live_call_cap=0, max_attempts=1, env_config=cfg)
model = (cfg.groq_model("text") or "").strip()
traces = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("case_*.json"))]
traces = [t for t in traces if t["planner_status"] in ("ok", "fallback")]
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}; trace folder "
    f"{folder.relative_to(ROOT).as_posix()}; completed cases {len(traces)}")
res, cnt, ev = {}, Counter(), Counter()
for tr in sorted(traces, key=lambda t: int(t["case_id"].split("_")[1])):
    cid = tr["case_id"]
    req, t, plan, _ = case_context(cid)
    ctx = case_context(cid, s4_directives(req, prov, model))[3]
    base = build_row(rp._DS, req, t, plan)
    replies = cached_attempts(tr, provider=prov, model=model)
    misses = sum(1 for txt, hit in replies if txt is None)
    accepted, last_reasons = None, []
    for k, (txt, hit) in enumerate(replies):
        m = re.search(r"\{.*\}", txt or "", re.S)
        try:
            obj = json.loads(m.group(0)) if m else None
        except json.JSONDecodeError:
            obj = None
        reasons = check_reply(obj, ctx)
        if not reasons:
            accepted = (k + 1, obj)
            break
        last_reasons = reasons
    if accepted is None:
        cnt["failed"] += 1
        cnt["I12 in rejections"] += any(r.startswith("I12") for r in last_reasons)
        cnt["I13 in rejections"] += any(r.startswith("I13") for r in last_reasons)
        res[cid] = {"status": "failed", "reasons": last_reasons, "cache_misses": misses}
        out(f"   {cid:9s} FAILED (no cached attempt passes; cache misses {misses}): {last_reasons[:3]}")
        continue
    k, obj = accepted
    known = _ids(ctx)
    dropped = [e.get("source_id") for e in obj.get("evidence_refs") or [] if e.get("source_id") not in known]
    row = merge(base, obj, ctx)
    vfail = [r.name for r in validate_row(req, row, rp._DS, t) if not r.ok]
    v = evaluate(rp._DS, req, row, expected=rp._DS.sample_output().get(cid),
                 done_stages=frozenset({"S2a"}), dropped_ids=dropped)
    ev[v.verdict] += 1
    cnt["I12 validator failures"] += "I12_claims_match_computed" in vfail
    cnt["I13 validator failures"] += "I13_requested_test_present" in vfail
    cnt["dropped-id WARN"] += bool(dropped)
    res[cid] = {"status": "ok", "attempt": k, "dropped": dropped, "validator_failures": vfail, "verdict": v.verdict,
                "reason": v.reason, "row": row}
    out(f"   {cid:9s} ok (cached attempt {k}); dropped ids {dropped}; validator failures {vfail}; evaluator {v.verdict}"
        + (f": {v.reason[:100]}" if v.verdict in ("WARN", "FAIL") else ""))
out(f"\ncases: {len(traces)}; accepted from the cache {len(traces) - cnt['failed']}; failed {cnt['failed']} "
    f"{[c for c, r in res.items() if r['status'] == 'failed']}")
out(f"I12 failures: validator {cnt['I12 validator failures']}, among the failed cases' last reasons {cnt['I12 in rejections']}")
out(f"missing-test (I13) failures: validator {cnt['I13 validator failures']}, among the failed cases' last reasons "
    f"{cnt['I13 in rejections']}")
out(f"dropped-id WARNs: {cnt['dropped-id WARN']}")
out(f"evaluator on the accepted rows: PASS {ev['PASS']}, PENDING {ev['PENDING']}, WARN {ev['WARN']}, FAIL {ev['FAIL']}")
out("live calls: 0 (cache only)")
JOUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"written: {OUT.relative_to(ROOT).as_posix()} and {JOUT.name}")
