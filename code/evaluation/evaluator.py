"""Deterministic evaluator (S7, no LLM). One verdict per case: PASS, PENDING, WARN or FAIL, with a reason and steps.

The numbers are recomputed straight from the raw tables (code/evidence/data.py), not through the evidence pack,
so the evaluator does not just repeat the writer's arithmetic.

Checks (FAIL when any fails):
- E1 cited ids exist: every evidence_refs source_id (other than the case_id) and every id in the allocation and
  metric rows is a known record.
- E2 cited records on or before as_of: no cited report, limit, segment, test or delivery is dated after as_of.
- E3 funded scopes belong to the case and are eligible.
- E4 numbers recompute within 0.01: spend, qualifying outcomes, the primary value and the secondary rate of every
  decision-metric row; and allocations + unallocated = budget. A pending value must be null (a 0 fails).
- E7 budget: total allocation <= budget and unallocated >= 0 (block 4f).
- E8 shared cap: the total allocated to the ads a shared cap covers, across the case's scopes, is at most the cap in
  force at as_of, read by the evaluator's own parser from the question (block 4f, E68).
Labels (Block 4):
- FAIL: any of E1-E4 fails.
- WARN: the plan may be wrong and needs a look: no allocation while the worked sample funds something, or no
  allocation with no worked sample to compare.
- PENDING: every built check passes, but a check needs a stage not built yet (creative recommendations and
  comparisons both empty while the question asks for a test or a creative change; stage S5).
- PASS: every check passes and the case depends on no unfinished stage (E9, block 5a, E70). A request with no
  allocation that matches its worked sample (allocations [] and the same unallocated budget) is PASS.
- E9 stage dependencies: a case depends on the creative gate (S2a) when its question states a creative requirement,
  on directive extraction (S4) when a directive signal fires, and on media (S6) when a visual or mixed requirement
  or a visual word appears. A stage counts as finished only when the caller says so (done_stages), i.e. the run
  that produced the CSV executed it. A dependency on an unfinished stage makes the verdict PENDING, never PASS.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from extract.signals import request_signals
from gate import classify_requirement
from gate.requirements import extract_requirements
from validator import record_date

ASKS_TEXT = re.compile(r"\btest\b|\bA/B\b|experiment|creative|brief|opening|cut\b|headline", re.I)
MEDIA_WORDS = re.compile(r"\b(?:video|image|opening|frame|scene|visual|footage|still|close-up)\b", re.I)
STAGES = ("S2a", "S4", "S6")


def stage_dependencies(req) -> list:
    """Unfinished-stage candidates for this request (same rules as docs/checks/pending_breakdown.py)."""
    kinds = [classify_requirement(p)[0] for _, p in extract_requirements(req["question"])]
    deps = []
    if kinds:
        deps.append("S2a")
    if request_signals(req):
        deps.append("S4")
    if any(k in ("visual", "mixed") for k in kinds) or MEDIA_WORDS.search(req["question"]):
        deps.append("S6")
    return deps
# E8: the evaluator's own reading of the shared cap (deliberately not imported from solver.textcaps)
CAP_COVERS = re.compile(r"\bshared cap covers ((?:ad_\d+(?:,\s*|\s+and\s+))+ad_\d+) together", re.I)
CAP_DATED = re.compile(r"\bshared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$(\d+(?:\.\d+)?)", re.I)


def shared_cap_check(ds, req, allocs):
    """None when the question states no shared cap in force; else (ok, detail).
    The cap comes from the question's own sentences (latest effective date on or before as_of). The covered scopes are
    the case's scopes in the raw case_scopes table; the raw delivery_report is used to list where the named ads
    delivered. The spend checked is the draft's allocation to the named ads in those scopes."""
    q = req["question"]
    cov = CAP_COVERS.findall(q)
    dated = sorted((d, float(a)) for d, a in CAP_DATED.findall(q))
    if not cov and not dated:
        return None
    if len(cov) != 1 or not dated:
        return False, f"shared cap stated but not readable (coverage sentences {len(cov)}, dated amounts {len(dated)})"
    ads = set(re.findall(r"ad_\d+", cov[0]))
    inforce = [x for x in dated if x[0] <= req["as_of"]]
    if not inforce:
        return None
    cap_d, cap = inforce[-1]
    case_scopes = {s["scope_id"] for s in ds.scopes_by_case[req["case_id"]]}
    delivered = sorted({d["scope_id"] for d in ds.deliveries.values()
                        if d["ad_id"] in ads and d["scope_id"] in case_scopes and d["delivery_date"] <= req["as_of"]})
    total = sum(amt for a, s, amt in allocs if a in ads and s in case_scopes)
    ok = total <= cap + 1e-9
    return ok, (f"shared cap ${cap:g} (effective {cap_d}) on {sorted(ads)} across scopes {sorted(case_scopes)} "
                f"(named ads delivered in {delivered}): allocated {total:g}")


@dataclass
class Verdict:
    case_id: str
    verdict: str
    reason: str
    steps: list = field(default_factory=list)


def _latest(rows, as_of):
    vis = [x for x in rows if x["reported_on"] <= as_of]
    return max(vis, key=lambda x: (x["reported_on"], x["report_id"])) if vis else None


def recompute(ds, req, ad, scope):
    """Independent recomputation of one (ad, scope) row at as_of from the raw tables."""
    a = req["as_of"]
    dels = [d for d in ds.deliveries.values() if d["scope_id"] == scope and d["ad_id"] == ad and d["delivery_date"] <= a]
    spend = sum(d["spend_usd"] for d in dels)
    outs, ps, num, den, ss = 0, "confirmed", 0, 0, "confirmed"
    for d in dels:
        o = _latest([x for x in ds.outcomes.values() if x["delivery_id"] == d["delivery_id"]
                     and x["event"] == req["success_event"]], a)
        if o is None:
            ps = "unavailable"
        elif o["count"] is None:
            ps = "pending" if ps == "confirmed" else ps
        else:
            outs += o["count"]
        s = _latest([x for x in ds.secondaries.values() if x["delivery_id"] == d["delivery_id"]
                     and x["metric"] == req["secondary_metric"]], a)
        if s is None:
            ss = "unavailable"
        elif s["numerator"] is None:
            ss = "pending" if ss == "confirmed" else ss
        elif not s["denominator"]:
            ss = "unavailable"
        else:
            num += s["numerator"]
            den += s["denominator"]
    rate = round(num / den * 100, 2) if den and ss == "confirmed" else None
    ov = float(req["outcome_value_usd"]) if req["outcome_value_usd"] else None
    ic = float(req["incentive_cost_usd"]) if req["incentive_cost_usd"] else 0.0
    return {"spend": spend, "outs": outs, "ps": ps, "ss": ss, "rate": rate,
            "cost_per_outcome": round(spend / outs, 2) if outs and ps == "confirmed" else None,
            "net_value": round(outs * ov - spend - ic, 2) if ov is not None and ps == "confirmed" else None,
            # null unless confirmed (invariant 7, output_json.md): a pending count is not reported as a value
            "max_confirmed_outcomes": outs if ps == "confirmed" else None}


def _close(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 0.011


def evaluate(ds, req, row, expected=None, done_stages=frozenset(), dropped_ids=()) -> Verdict:
    """expected: the worked sample row for this case_id (dataset/sample_output.csv), when one exists.
    done_stages: the stages (subset of STAGES) the producing run executed; default none.
    dropped_ids: evidence ids the planner wrote that are not in the evidence (dropped before writing; D19 -> WARN)."""
    cid, a = req["case_id"], req["as_of"]
    steps, fails = [], []
    allocs = [(x["ad_variant_id"], x["scope"]["scope_id"], float(x["allocation_usd"])) for x in json.loads(row["allocations_json"])]
    metrics = json.loads(row["decision_metrics_json"])
    refs = json.loads(row["evidence_refs_json"])
    # E1, E2
    cited = [e["source_id"] for e in refs if e.get("source_id") != cid]
    cited += [x for al in allocs for x in al[:2]] + [x for m in metrics for x in (m["ad_variant_id"], m["scope"]["scope_id"])]
    unknown, late = [], []
    for sid in dict.fromkeys(cited):
        ok, date = record_date(ds, sid)
        if not ok:
            unknown.append(sid)
        elif date is not None and date > a:
            late.append(f"{sid}@{date}")
    steps.append(f"E1 cited ids exist: {len(set(cited)) - len(unknown)}/{len(set(cited))}")
    steps.append(f"E2 cited records on or before as_of {a}: {'ok' if not late else 'late ' + ', '.join(late[:3])}")
    if unknown:
        fails.append(f"unknown ids {unknown[:3]}")
    if late:
        fails.append(f"records after as_of {late[:3]}")
    # E3
    bad_scope = [s for _, s, _ in allocs if s not in ds.scopes or ds.scopes[s]["case_id"] != cid or ds.scopes[s]["eligible"] != 1]
    steps.append(f"E3 funded scopes in the case and eligible: {len(allocs) - len(bad_scope)}/{len(allocs)}")
    if bad_scope:
        fails.append(f"funded scope not in the case or not eligible: {bad_scope}")
    # E4
    off = []
    for m in metrics:
        rc = recompute(ds, req, m["ad_variant_id"], m["scope"]["scope_id"])
        p, s = m["primary"], m["secondary"]
        checks = [("spend_usd", m.get("spend_usd"), rc["spend"]) if "spend_usd" in m else None,
                  ("qualifying_outcomes", m.get("qualifying_outcomes"), rc["outs"]) if "qualifying_outcomes" in m else None,
                  ("primary.value", p.get("value"), rc.get(p.get("name"))),
                  ("secondary.value", s.get("value"), rc["rate"])]
        for chk in filter(None, checks):
            if not _close(chk[1], chk[2]):
                off.append(f"{m['ad_variant_id']}/{m['scope']['scope_id']} {chk[0]} {chk[1]} vs {chk[2]}")
        if p.get("status") != rc["ps"] or s.get("status") != rc["ss"]:
            off.append(f"{m['ad_variant_id']}/{m['scope']['scope_id']} status {p.get('status')}/{s.get('status')} "
                       f"vs {rc['ps']}/{rc['ss']}")
    bal = sum(x[2] for x in allocs) + float(row["unallocated_budget_usd"]) - float(req["budget_usd"])
    if abs(bal) >= 0.005:
        off.append(f"allocations + unallocated - budget = {bal:.2f}")
    steps.append(f"E4 numbers recomputed within 0.01: {len(metrics)} metric rows, {len(off)} differences")
    if off:
        fails.append("; ".join(off[:3]))
    # E7 budget: the total allocation never exceeds the budget, and unallocated is never negative
    tot, budget, un = sum(x[2] for x in allocs), float(req["budget_usd"]), float(row["unallocated_budget_usd"])
    over_budget = tot > budget + 0.005 or un < -0.005
    steps.append(f"E7 total allocation {tot:g} within budget {budget:g} and unallocated {un:g} >= 0: "
                 f"{'no' if over_budget else 'ok'}")
    if over_budget:
        fails.append(f"total allocation {tot:g} above the budget {budget:g} (unallocated {un:g})")
    # E8 shared cap stated in the question (block 4f, E68)
    sc = shared_cap_check(ds, req, allocs)
    if sc is not None:
        steps.append(f"E8 {sc[1]}: {'ok' if sc[0] else 'OVER'}")
        if not sc[0]:
            fails.append(f"over the shared cap: {sc[1]}")
    if fails:
        return Verdict(cid, "FAIL", " | ".join(fails), steps)
    notes, pending, warn = [], [], []
    if not allocs:
        if expected is not None:
            exp_alloc = json.loads(expected["allocations_json"])
            exp_un = float(expected["unallocated_budget_usd"])
            if exp_alloc == [] and abs(exp_un - float(row["unallocated_budget_usd"])) < 0.005:
                notes.append("no allocation, matching the worked sample")
                steps.append("E5 no allocation: matches the worked sample (allocations [] and the same unallocated)")
            else:
                warn.append("no allocation, but the worked sample funds something")
        else:
            warn.append("no allocation (no worked sample to compare)")
    if json.loads(row["creative_recommendations_json"]) == [] and json.loads(row["comparisons_json"]) == [] \
            and ASKS_TEXT.search(req["question"]):
        pending.append("question asks for a test or creative change; needs the text stage (S5), not built yet")
        steps.append("E6 creative/test text: PENDING (stage S5 not built)")
    deps = stage_dependencies(req)
    open_deps = [d for d in deps if d not in done_stages]
    steps.append(f"E9 stage dependencies {deps or 'none'}; unfinished {open_deps or 'none'}")
    if open_deps:
        pending.append(f"depends on unfinished stage(s) {', '.join(open_deps)}")
    if dropped_ids:
        warn.append(f"E10 {len(dropped_ids)} evidence id(s) written by the planner are not in the evidence and were "
                    f"dropped: {list(dropped_ids)[:5]}")
    steps.append(f"E10 dropped evidence ids: {len(dropped_ids)}")
    if warn:
        return Verdict(cid, "WARN", "; ".join(warn + pending), steps)
    if pending:
        return Verdict(cid, "PENDING", "; ".join(pending + notes), steps)
    return Verdict(cid, "PASS", "; ".join(notes) or "evidence, eligibility and numbers check out", steps)
