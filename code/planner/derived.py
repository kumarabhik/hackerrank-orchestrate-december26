"""Derived values (D19, block 5d-final): every number the planner may state that is not a raw record value is computed
here, with an id, a name and its formula, and listed in the planner's evidence. The planner may cite only listed
values (or the context's own numbers).

Computed per case:
- budget, funded total (sum of allocations), unallocated (budget - funded), funded share of the budget;
- per allocation: its share of the budget;
- per eligible client row: cost per outcome (spend / outcomes), outcomes per $100 of spend, secondary rate
  (numerator / denominator x 100), and the secondary limit margin (limit - rate);
- totals over eligible client rows: spend, outcomes, and pooled cost per outcome;
- per completed comparison: each arm's cost per outcome and secondary rate, the outcome difference and lift, and the
  cost-per-outcome difference;
- test costs when the extractor found a per-arm price: two-arm cost, budget left after rollout, shortfall or room.
"""
from __future__ import annotations


def _r(x):
    x = round(float(x), 2)
    return int(x) if x.is_integer() else x


def derived_values(ctx: dict) -> list:
    out = []

    def add(name, formula, value):
        if value is None:
            return
        out.append({"id": f"derived_{len(out) + 1}", "name": name, "formula": formula, "value": _r(value)})

    req = ctx["request"]
    budget = float(req["budget_usd"])
    alloc = ctx["decision_fixed"]["allocations"]
    funded = sum(a["usd"] for a in alloc)
    add("budget", "request budget_usd", budget)
    add("funded total", " + ".join(f"{a['usd']}" for a in alloc) or "0", funded)
    add("unallocated", f"{_r(budget)} - {_r(funded)}", budget - funded)
    if budget:
        add("funded share of budget %", f"{_r(funded)} / {_r(budget)} x 100", funded / budget * 100)
        for a in alloc:
            add(f"{a['ad']} in {a['scope']} share of budget %", f"{a['usd']} / {_r(budget)} x 100", a["usd"] / budget * 100)
    lim = float(req["secondary_limit_pct"])
    rows = [c for c in ctx["candidates"] if c["eligible"] == 1 and c["ad_source"] == "campaign"]
    ts = to = 0.0
    for c in rows:
        tag = f"{c['ad']} in {c['scope']}"
        sp, o = c["spend_usd"], c["qualifying_outcomes"]
        if o:
            add(f"{tag} cost per outcome", f"{sp} / {o}", sp / o)
        if sp and o is not None:
            add(f"{tag} outcomes per $100 spend", f"{o} / {sp} x 100", o / sp * 100)
        if c["secondary_denominator"]:
            rate = c["secondary_numerator"] / c["secondary_denominator"] * 100
            add(f"{tag} secondary rate %", f"{c['secondary_numerator']} / {c['secondary_denominator']} x 100", rate)
            add(f"{tag} secondary limit margin (points)", f"{_r(lim)} - {_r(rate)}", lim - rate)
        if o is not None and c["primary_status"] == "confirmed":
            ts += sp
            to += o
    if rows:
        add("eligible client spend total", "sum of spend over eligible client rows", ts)
        add("eligible client outcomes total", "sum of outcomes over eligible client rows", to)
        if to:
            add("eligible client pooled cost per outcome", f"{_r(ts)} / {_r(to)}", ts / to)
    by_ad = {}
    for c in rows:
        by_ad.setdefault(c["ad"], []).append(c)
    for ad, rs in sorted(by_ad.items()):              # per ad across its eligible scopes (block 5d-final, case_06)
        if len(rs) < 2:
            continue
        sp = [c["spend_usd"] for c in rs]
        os_ = [c["qualifying_outcomes"] for c in rs if c["qualifying_outcomes"] is not None]
        add(f"{ad} spend across its eligible scopes", " + ".join(str(x) for x in sp), sum(sp))
        if len(os_) == len(rs):
            add(f"{ad} outcomes across its eligible scopes", " + ".join(str(x) for x in os_), sum(os_))
            if sum(os_):
                add(f"{ad} pooled cost per outcome", f"{_r(sum(sp))} / {sum(os_)}", sum(sp) / sum(os_))
    for cmp in ctx["completed_comparisons"]:
        arms = cmp["arms"]
        for a in arms:
            tag = f"{cmp['comparison_id']} {a['arm_id']}"
            if a["qualifying_outcomes"]:
                add(f"{tag} cost per outcome", f"{a['spend_usd']} / {a['qualifying_outcomes']}",
                    a["spend_usd"] / a["qualifying_outcomes"])
            if a["secondary_denominator"]:
                add(f"{tag} secondary rate %", f"{a['secondary_numerator']} / {a['secondary_denominator']} x 100",
                    a["secondary_numerator"] / a["secondary_denominator"] * 100)
        if len(arms) == 2 and all(a["qualifying_outcomes"] for a in arms):
            o1, o2 = arms[0]["qualifying_outcomes"], arms[1]["qualifying_outcomes"]
            hi, lo = max(o1, o2), min(o1, o2)
            add(f"{cmp['comparison_id']} outcome difference", f"{hi} - {lo}", hi - lo)
            add(f"{cmp['comparison_id']} outcome lift % (higher vs lower)", f"({hi} - {lo}) / {lo} x 100", (hi - lo) / lo * 100)
            c1, c2 = (a["spend_usd"] / a["qualifying_outcomes"] for a in arms)
            add(f"{cmp['comparison_id']} cost per outcome difference", f"|{_r(c1)} - {_r(c2)}|", abs(c1 - c2))
    f = ctx.get("test_feasibility")
    if f:
        add("test cost (2 arms)", f"2 x {f['per_arm_usd']}", f["estimated_cost_usd"])
        add("budget left after rollout", f"{_r(budget)} - {_r(funded)}", f["available_for_test_usd"])
        add("test shortfall", f"max(0, {f['estimated_cost_usd']} - {f['available_for_test_usd']})", f["shortfall_usd"])
        add("room above the test", f"max(0, {f['available_for_test_usd']} - {f['estimated_cost_usd']})", f["room_above_test_usd"])
        add("affordable per arm", f"{f['available_for_test_usd']} / 2", f["per_arm_affordable_usd"])
    return out


def find_value(derived: list, x: float):
    """The derived entries whose value, rounded to 0, 1 or 2 decimals, equals x."""
    return [d for d in derived if x in {round(float(d["value"]), 2), round(float(d["value"]), 1),
                                        float(round(float(d["value"])))}]
