"""Exact allocation MILP (DECISIONS_v2 D5, Fix 1).

Rows are fundable (ad, scope) pairs already filtered by eligibility, status, secondary limit and the
creative gate. Each row is a dict with:
    ad, scope   ids such as "ad_41", "scope_336"
    w           per-dollar efficiency (outcomes/spend, or net/spend)
    acap        ad-limit cap in dollars (math.inf when none)
    scap        scope cap in dollars (math.inf when NULL is read as "no stated cap")
    indiv       full booking amount when the selected limit is indivisible ("no partial placement"), else None

Model:
    x_i integer dollars, y_i binary funding flag
    x_i <= ub_i * y_i                 (ordinary row)
    x_i  = indiv_i * y_i              (indivisible row: all or nothing)
    sum_{i in scope s} x_i <= scap_s  (finite caps only)
    sum_i x_i <= budget
    maximise sum_i w_i x_i; a second solve keeps the optimum and prefers the D3 tie order.
Any status other than 0 (optimal) raises NonOptimalError. There is no silent fallback.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Callable, Optional

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

INF = math.inf


class NonOptimalError(RuntimeError):
    pass


def _num(idv: str) -> int:
    return int(re.search(r"(\d+)$", idv).group(1))


def tie_key(r: dict):
    """D3: efficiency desc, then ad_id asc, then scope_id asc (numeric suffix)."""
    return (-round(r["w"], 12), _num(r["ad"]), _num(r["scope"]))


def _check(res, label: str, status_log: Optional[Callable] = None):
    if status_log is not None:
        status_log(res.status, res.message)
    if res.status != 0:
        raise NonOptimalError(f"{label}: MILP status {res.status}: {res.message}")
    return res


def solve_rows(rows: list, budget: float, *, label: str = "", status_log: Optional[Callable] = None,
               group_caps: Optional[list] = None):
    """Return (sorted [(ad, scope, amount)], unallocated).

    group_caps: optional [(ads, cap)]; for each, the total over rows whose ad is in `ads` (any scope) is at most cap
    (shared caps stated in the question text, solver/textcaps.py, DECISIONS_v2 D11)."""
    n = len(rows)
    if n == 0:
        return [], round(budget, 2)
    ub = []
    for r in rows:
        if r.get("indiv") is not None:
            ub.append(float(r["indiv"]))
        else:
            ub.append(min(r["acap"], r["scap"], budget))
    nv = 2 * n
    A, lo, hi = [], [], []
    for i, r in enumerate(rows):
        a = np.zeros(nv); a[i] = 1; a[n + i] = -ub[i]
        A.append(a)
        if r.get("indiv") is not None:
            lo.append(0.0); hi.append(0.0)          # x_i == indiv_i * y_i
        else:
            lo.append(-np.inf); hi.append(0.0)      # x_i <= ub_i * y_i
    a = np.zeros(nv); a[:n] = 1; A.append(a); lo.append(-np.inf); hi.append(budget)
    by_scope = defaultdict(list)
    for i, r in enumerate(rows):
        by_scope[r["scope"]].append(i)
    for idx in by_scope.values():
        cap = rows[idx[0]]["scap"]
        if cap != INF:
            a = np.zeros(nv); a[idx] = 1; A.append(a); lo.append(-np.inf); hi.append(cap)
    for ads, cap in (group_caps or []):
        idx = [i for i, r in enumerate(rows) if r["ad"] in ads]
        if idx:
            a = np.zeros(nv); a[idx] = 1; A.append(a); lo.append(-np.inf); hi.append(float(cap))
    w = np.array([r["w"] for r in rows])
    integ = np.ones(nv)
    bnds = Bounds(np.zeros(nv), np.array(ub + [1] * n, dtype=float))
    res = _check(milp(np.concatenate([-w, np.zeros(n)]), constraints=LinearConstraint(np.array(A), lo, hi),
                      integrality=integ, bounds=bnds), label + " (objective)", status_log)
    z = -res.fun
    order = sorted(range(n), key=lambda i: tie_key(rows[i]))
    pref = np.zeros(n)
    for rank, i in enumerate(order):
        pref[i] = n - rank
    A2 = A + [np.concatenate([w, np.zeros(n)])]
    lo2 = lo + [z - 1e-7 * max(1.0, abs(z))]
    hi2 = hi + [np.inf]
    res2 = _check(milp(np.concatenate([-pref, np.zeros(n)]), constraints=LinearConstraint(np.array(A2), lo2, hi2),
                       integrality=integ, bounds=bnds), label + " (tie order)", status_log)
    x = res2.x[:n]
    alloc = sorted((rows[i]["ad"], rows[i]["scope"], float(round(x[i]))) for i in range(n) if round(x[i]) > 0)
    return alloc, round(budget - sum(a[2] for a in alloc), 2)
