"""End-to-end pipeline (E50): evidence -> solver (with the creative-gate verdicts) -> writer row -> directives ->
planner text (or template text) -> validator -> evaluator. One row per request, in case_id order.

Planner text:
- mode "live": one planner call per case (code/planner/), at most `live_cap` live calls; cached replies cost nothing;
- mode "offline": no call at all; every case gets template text.
A case whose planner text is not available (offline, cap reached, or 3 failed attempts) gets TEMPLATE TEXT, and its
rationale says so. Template text never states a result the code did not compute: it reuses the writer's
deterministic rationale, and when the question asks for a test it adds a proposed comparison built from the
request's own primary metric and secondary limit (test costs come from code when the directive extractor found a
per-arm price).

Directives: read from the provider cache only (no S4 call is made by this module).
Gate verdicts: code/traces/gate/verdicts_<stamp>.json (the D3 live run, saved), so a run needs no gate call.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from evidence import Dataset, candidates
from planner import Planner, build_context, merge
from planner.claims import test_required
from solver.allocate import plan_request
from writer import build_row

CODE = Path(__file__).resolve().parent
TEMPLATE_NOTE = ("Template text: no LLM planner text for this case (live-call budget); the plan, metrics and "
                 "citations are computed by code.")
OBJECTIVE_WORDS = {"cost_per_outcome": "the cost per qualifying outcome falls",
                   "net_value": "the net value per dollar rises",
                   "max_confirmed_outcomes": "confirmed qualifying outcomes rise"}


def gate_verdicts(path: Optional[Path] = None) -> dict:
    files = sorted((CODE / "traces" / "gate").glob("verdicts_*.json")) if path is None else [Path(path)]
    if not files:
        return {}
    return {(v["case_id"], v["ad_id"]): v["verdict"] for v in json.loads(files[-1].read_text(encoding="utf-8"))}


def template_reply(req: dict, row: dict) -> dict:
    cmps = []
    if test_required(req["question"]):
        cmps.append({"status": "proposed", "comparison_id": None,
                     "arms": ["current creative", "creative with the change the request names"],
                     "varied": ["the creative element named in the request"],
                     "held_fixed": ["audience", "placement", "offer", "spend per arm"],
                     "decision_rule": f"Switch only if {OBJECTIVE_WORDS.get(req['objective'], 'the primary metric improves')} "
                                      f"and {req['secondary_metric']} stays {req['secondary_operator']} "
                                      f"{req['secondary_limit_pct']}% after both arms settle."})
    rationale = f"{row['rationale']} {TEMPLATE_NOTE}"
    if cmps:
        rationale += " The proposed test is a template."
    return {"creative_recommendations": [], "comparisons": cmps, "evidence_refs": [], "rationale": rationale}


def s4_cached(req, provider, model):
    if provider is None:
        return None
    from extract import DirectiveExtractor
    d = DirectiveExtractor(provider=provider, model=model, sleep=lambda s: None).extract(req)
    return d.directives if d.status == "ok" else None


def run_case(ds: Dataset, req: dict, *, verdicts: dict, planner: Optional[Planner] = None, s4_provider=None,
             model: str = "") -> dict:
    t = candidates(ds, req)
    plan = plan_request(req, t, verdicts=verdicts)
    base = build_row(ds, req, t, plan)
    ctx = build_context(ds, req, t, plan, directives=s4_cached(req, s4_provider, model), verdicts=verdicts)
    status, attempts, dropped = "template", [], []
    row = None
    if planner is not None:
        r = planner.plan(base, ctx)
        attempts = r.attempts
        if r.status == "ok":
            row, status = r.row, "llm"
            last = r.attempts[-1] if r.attempts else {}
            dropped = last.get("dropped_refs") or []
        elif r.status in ("stopped", "call_failed"):
            status = f"template ({r.status})"
        else:
            status = "template (fallback)"
    if row is None:
        row = merge(base, template_reply(req, base), ctx)
    return {"case_id": req["case_id"], "row": row, "text": status, "attempts": attempts, "dropped": dropped,
            "candidates": t}
