"""From evidence-pack rows to an allocation plan (S2 entry point).

Ported from docs/checks/decisions.py (`kind`, `text_values`, `fundable`, `alt_options`, `solve_alternatives`) and
docs/checks/fix_ab.py (all-or-nothing rows). The MILP itself is solver/milp.py.

Rules (DECISIONS.md D2, D5; DECISIONS_v2.md Fix A, D1, D3):
- fundable: eligible client-campaign rows of the request's campaign whose secondary limit check passes, with
  confirmed outcomes and positive spend; weight = outcomes/spend, net/spend, or text-value net/spend.
- NULL scope cap = no scope cap (D1); ad limits and the budget still bind.
- a row whose selected limit says "no partial placement" or "indivisible" is all-or-nothing (Fix A).
- "full-budget alternatives" requests: at most one option, net > 0, secondary passes, price <= budget (D2).
- creative gate verdicts (optional): only (case_id, ad_id) pairs with verdict "pass" stay fundable (D3); pairs not
  in the verdict map are not gated.
"""
from __future__ import annotations

import math
import re
from typing import Mapping, Optional

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from .milp import NonOptimalError, solve_rows
from .textcaps import shared_cap

INF = math.inf
ALT_RE = re.compile(r"full-budget alternatives", re.I)
BOOK_RE = re.compile(r"full \$(\d+(?:\.\d+)?) booking", re.I)
CONTRIB_RE = re.compile(r"[Cc]ontribution (?:is )?\$(\d+(?:\.\d+)?)")
TEXTVAL_RE = re.compile(r"\$(\d+(?:\.\d+)?) per qualifying unit for (ad_\d+) and \$(\d+(?:\.\d+)?) for (ad_\d+)")
TEXTEFF_RE = re.compile(r"published and effective on (\d{4}-\d{2}-\d{2})")
INDIVISIBLE_RE = re.compile(r"no partial placement|indivisible", re.I)


def _f(x) -> Optional[float]:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def kind(req: Mapping) -> str:
    if req["objective"] == "net_value" and not req["outcome_value_usd"] and ALT_RE.search(req["question"]):
        return "alternatives"
    if req["objective"] == "net_value" and not req["outcome_value_usd"] and TEXTVAL_RE.search(req["question"]):
        return "text_values"
    return "standard"


def text_values(req: Mapping):
    m = TEXTVAL_RE.search(req["question"])
    e = TEXTEFF_RE.search(req["question"])
    return {m.group(2): float(m.group(1)), m.group(4): float(m.group(3))}, (e.group(1) if e else None)


def _client_row(req: Mapping, c: dict) -> bool:
    return c["elig"] == 1 and c["src"] == "campaign" and c["camp"] == req["campaign_id"]


def fundable(req: Mapping, rows: list) -> list:
    out = []
    tv, tv_eff = text_values(req) if kind(req) == "text_values" else ({}, None)
    for c in rows:
        if not (_client_row(req, c) and c["meets"] is True):
            continue
        if c["ps"] != "confirmed" or c["spend"] <= 0:
            continue
        if kind(req) == "text_values":
            if c["ad"] not in tv or (tv_eff and tv_eff > req["as_of"]):
                continue
            w = (c["outs"] * tv[c["ad"]] - c["spend"]) / c["spend"]
        elif req["objective"] == "net_value":
            if c["net"] is None:
                continue
            w = c["net"] / c["spend"]
        else:
            # D13 (block 5a): a row with zero outcomes cannot meet a cost-per-outcome target; it is not fundable.
            # Its cost per outcome is written as null with status "confirmed" (writer/format.py).
            if not c["outs"]:
                continue
            w = c["outs"] / c["spend"]
        scap = INF if c["scope_cap"] is None else c["scope_cap"]
        acap = c["ad_cap"] if c["ad_cap"] is not None else INF
        indiv = c["ad_cap"] if (c.get("limit_reason") and INDIVISIBLE_RE.search(c["limit_reason"])) else None
        out.append(dict(c, w=w, scap=scap, acap=acap, indiv=indiv))
    return out


def alt_options(req: Mapping, rows: list) -> list:
    inc = _f(req["incentive_cost_usd"]) or 0.0
    opts = []
    for c in rows:
        if not _client_row(req, c) or not c.get("limit_reason"):
            continue
        mb, mc = BOOK_RE.search(c["limit_reason"]), CONTRIB_RE.search(c["limit_reason"])
        if not (mb and mc):
            continue
        price, contrib = float(mb.group(1)), float(mc.group(1))
        proj = math.floor(price * c["outs"] / c["spend"]) if c["ps"] == "confirmed" and c["spend"] > 0 else None
        net = None if proj is None else proj * contrib - proj * inc - price
        opts.append(dict(ad=c["ad"], scope=c["scope"], limit_id=c["limit_id"], price=price, contrib=contrib, proj=proj,
                         net=None if net is None else round(net, 2), rate=c["rate"], ss=c["ss"], meets=c["meets"],
                         outs=c["outs"], spend=c["spend"]))
    return opts


def solve_alternatives(req: Mapping, opts: list):
    budget = _f(req["budget_usd"])
    ok = [o for o in opts if o["net"] is not None and o["net"] > 0 and o["meets"] is True and o["price"] <= budget]
    if not ok:
        return [], round(budget, 2)
    n = len(ok)
    cons = [LinearConstraint(np.ones((1, n)), -np.inf, 1),
            LinearConstraint(np.array([[o["price"] for o in ok]]), -np.inf, budget)]
    res = milp(-np.array([o["net"] for o in ok]), constraints=cons, integrality=np.ones(n),
               bounds=Bounds(np.zeros(n), np.ones(n)))
    if res.status != 0:
        raise NonOptimalError(f"{req['case_id']} (alternatives): MILP status {res.status}: {res.message}")
    pick = [ok[i] for i in range(n) if round(res.x[i]) == 1]
    alloc = sorted((o["ad"], o["scope"], o["price"]) for o in pick)
    return alloc, round(budget - sum(a[2] for a in alloc), 2)


def plan_request(req: Mapping, rows: list, verdicts: Optional[Mapping] = None, status_log=None):
    """Return (sorted [(ad_id, scope_id, amount)], unallocated). Deterministic for the same inputs.
    A shared cap stated in the question (solver/textcaps.py) is a hard constraint on the named ads (D11)."""
    cap = shared_cap(req)
    if kind(req) == "alternatives":
        if cap is not None:
            raise NotImplementedError(f"{req['case_id']}: shared cap on a full-budget-alternatives request; "
                                      f"no such request exists in the data (block 4d step 4)")
        return solve_alternatives(req, alt_options(req, rows))
    fr = fundable(req, rows)
    if verdicts is not None:
        fr = [r for r in fr if verdicts.get((req["case_id"], r["ad"]), "pass") == "pass"]
    groups = [(cap.ads, cap.amount)] if cap is not None else None
    return solve_rows(fr, _f(req["budget_usd"]), label=req["case_id"], status_log=status_log, group_caps=groups)
