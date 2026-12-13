"""Deterministic cell builders for output.csv (S3). Formats follow dataset/output_json.md and the worked samples.

Rules derived from the 37 samples (docs/checks/dm_rules_probe_20261212T200413Z.txt):
- decision_metrics_json reports every eligible candidate row of the case (37/37 samples), ordered by first
  delivery (delivery_date, delivery_id) (36/37 samples);
- primary: name = the request objective; unit USD, or "count" for max_confirmed_outcomes; value = cost per
  outcome, net value or confirmed outcomes; status = primary status (270/270 rows);
- secondary: name = request secondary_metric, unit "percent", value = pooled rate, status, limit, operator,
  meets_limit (270/270 rows); numerator and denominator (the pooled counts behind the rate) are always written,
  as null when the rate is not confirmed (4 sample rows carry them; output_json.md asks for the counts behind a
  rate when needed to check it; docs/checks/sample_writer_check output);
- spend_usd and qualifying_outcomes are included (266 of 270 sample rows carry them).
JSON cells are compact single-line UTF-8: json.dumps(separators=(",", ":"), ensure_ascii=False). Whole-dollar
amounts are written as integers.
"""
from __future__ import annotations

import json
from typing import Mapping, Optional

from solver.rationale import build_rationale

PRIMARY = {"cost_per_outcome": ("cost_per_outcome", "USD", "cpo"),
           "net_value": ("net_value", "USD", "net"),
           "max_confirmed_outcomes": ("max_confirmed_outcomes", "count", "outs")}


def dumps(obj) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def money(x):
    """77.0 -> 77; 77.5 -> 77.5 (rounded to cents)."""
    if x is None:
        return None
    v = round(float(x), 2)
    return int(v) if v == int(v) else v


def allocations_cell(alloc: list) -> str:
    return dumps([{"ad_variant_id": a, "scope": {"scope_id": s}, "allocation_usd": money(amt)} for a, s, amt in alloc])


def first_delivery_key(ds, row: dict):
    return min((ds.deliveries[d]["delivery_date"], d) for d in row["delivery_ids"])


def metric_rows(ds, req: Mapping, rows: list) -> list:
    name, unit, field = PRIMARY[req["objective"]]
    limit = float(req["secondary_limit_pct"])
    out = []
    for c in sorted((c for c in rows if c["elig"] == 1), key=lambda c: first_delivery_key(ds, c)):
        out.append({
            "ad_variant_id": c["ad"], "scope": {"scope_id": c["scope"]},
            "spend_usd": round(float(c["spend"]), 2), "qualifying_outcomes": c["outs"],
            # a value whose status is not confirmed is null, never 0 (invariant 7); cpo and net are already None then,
            # but the outcome count is not (found by the validator on case_597, block 4d)
            "primary": {"name": name, "unit": unit, "value": c[field] if c["ps"] == "confirmed" else None,
                        "status": c["ps"]},
            "secondary": {"name": req["secondary_metric"], "unit": "percent", "value": c["rate"],
                          "numerator": c["sec_num"] if c["ss"] == "confirmed" else None,
                          "denominator": c["sec_den"] if c["ss"] == "confirmed" else None,
                          "status": c["ss"], "limit": limit, "operator": req["secondary_operator"],
                          "meets_limit": c["meets"]},
        })
    return out


def evidence_refs(req: Mapping, rows: list, alloc: list) -> list:
    """Source ids behind the decision: the request, each reported row's scope, reports and limits, in table order."""
    refs = [{"source_id": req["case_id"], "detail": f"request: objective {req['objective']}, budget "
                                                   f"${money(req['budget_usd'])}, as_of {req['as_of']}"}]
    funded = {(a, s) for a, s, _ in alloc}
    seen = {req["case_id"]}

    def add(sid, detail):
        if sid and sid not in seen:
            seen.add(sid)
            refs.append({"source_id": sid, "detail": detail})

    for c in (c for c in rows if c["elig"] == 1):
        tag = "funded" if (c["ad"], c["scope"]) in funded else "not funded"
        add(c["scope"], f"eligible scope; max_spend_usd {'none stated' if c['scope_cap'] is None else money(c['scope_cap'])}")
        for rid in c["outcome_report_ids"]:
            add(rid, f"{c['ad']} in {c['scope']} ({tag}): {req['success_event']} snapshot on or before as_of")
        for rid in c["secondary_report_ids"]:
            add(rid, f"{c['ad']} in {c['scope']} ({tag}): {req['secondary_metric']} counts on or before as_of")
        if c["limit_id"]:
            add(c["limit_id"], f"{c['ad']} in {c['scope']}: ad limit ${money(c['ad_cap'])} in force at as_of")
    return refs


def rationale_text(req: Mapping, rows: list, alloc: list, unallocated: float) -> str:
    by = {(c["ad"], c["scope"]): c for c in rows}
    parts = []
    for a, s, amt in alloc:
        c = by.get((a, s))
        parts.append(build_rationale(a, s, amt, scope_max_spend=c["scope_cap"] if c else None,
                                     historical_spend_usd=c["spend"] if c else None).rstrip("."))
    head = (f"Objective {req['objective']}; {req['secondary_metric']} must be {req['secondary_operator']} "
            f"{money(req['secondary_limit_pct'])}%. ")
    if not parts:
        return head + f"No eligible ad passed every check, so the ${money(unallocated)} budget stays unallocated."
    return head + "; ".join(parts) + f". Unallocated: ${money(unallocated)}."


def build_row(ds, req: Mapping, rows: list, plan: tuple, *, creative: Optional[list] = None,
              comparisons: Optional[list] = None) -> dict:
    alloc, un = plan
    return {
        "case_id": req["case_id"],
        "allocations_json": allocations_cell(alloc),
        "unallocated_budget_usd": str(money(un)),
        "decision_metrics_json": dumps(metric_rows(ds, req, rows)),
        "creative_recommendations_json": dumps(creative or []),
        "comparisons_json": dumps(comparisons or []),
        "evidence_refs_json": dumps(evidence_refs(req, rows, alloc)),
        "rationale": rationale_text(req, rows, alloc, un),
    }
