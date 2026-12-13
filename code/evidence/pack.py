"""Evidence pack (S1): the candidate table of each request as of its as_of date.

Ported from docs/checks/challenge.py (`pick`, `eff_limit`, `candidates`, cutoff mode only). The cutoff rules:
- a delivery counts only if delivery_date <= as_of;
- for each delivery and event (or metric) the latest snapshot with reported_on <= as_of is used; ties on
  reported_on are broken by report_id;
- an ad limit applies only if reported_on <= as_of and effective_on <= as_of; the latest by
  (effective_on, reported_on, limit_id) wins.
Each row also lists the record ids it was built from, so the writer and the evaluator can cite and check them.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Optional

from .data import Dataset, fnum


def pick(snaps: list, as_of: str) -> Optional[dict]:
    vis = [x for x in snaps if x["reported_on"] <= as_of]
    return max(vis, key=lambda x: (x["reported_on"], x["report_id"])) if vis else None


def effective_limit(ds: Dataset, scope_id: str, ad_id: str, as_of: str) -> Optional[dict]:
    ls = ds.limits_by_pair.get((scope_id, ad_id), [])
    vis = [l for l in ls if l["reported_on"] <= as_of and l["effective_on"] <= as_of]
    return max(vis, key=lambda l: (l["effective_on"], l["reported_on"], l["limit_id"])) if vis else None


def candidates(ds: Dataset, req: dict) -> list:
    """One row per (scope of the case, ad with a delivery in that scope on or before as_of)."""
    a = req["as_of"]
    ov, ic = fnum(req["outcome_value_usd"]), fnum(req["incentive_cost_usd"]) or 0.0
    limit_pct, op = fnum(req["secondary_limit_pct"]), req["secondary_operator"]
    metric = req["secondary_metric"]
    rows = []
    for s in ds.scopes_by_case[req["case_id"]]:
        by_ad = defaultdict(list)
        for d in ds.deliveries_by_scope[s["scope_id"]]:
            if d["delivery_date"] <= a:
                by_ad[d["ad_id"]].append(d)
        for ad_id, dels in by_ad.items():
            spend = sum(d["spend_usd"] for d in dels)
            outs, ps, num, den, ss, windows = 0, "confirmed", 0, 0, "confirmed", set()
            out_ids, sec_ids = [], []
            for d in dels:
                o = pick([x for x in ds.outcomes_by_delivery[d["delivery_id"]] if x["event"] == req["success_event"]], a)
                if o is None:
                    ps = "unavailable"
                elif o["count"] is None:
                    ps = "pending" if ps == "confirmed" else ps
                    out_ids.append(o["report_id"])
                else:
                    outs += o["count"]
                    out_ids.append(o["report_id"])
                r2 = pick([x for x in ds.secondaries_by_delivery[d["delivery_id"]] if x["metric"] == metric], a)
                if r2 is None:
                    ss = "unavailable"
                elif r2["numerator"] is None:
                    ss = "pending" if ss == "confirmed" else ss
                    sec_ids.append(r2["report_id"])
                elif not r2["denominator"]:
                    ss = "unavailable"
                    sec_ids.append(r2["report_id"])
                else:
                    num += r2["numerator"]
                    den += r2["denominator"]
                    windows.add(r2["window_days"])
                    sec_ids.append(r2["report_id"])
            rate = round(num / den * 100, 2) if den and ss == "confirmed" else None
            meets = None if rate is None else (rate <= limit_pct if op == "<=" else rate >= limit_pct)
            lm = effective_limit(ds, s["scope_id"], ad_id, a)
            ad = ds.ads[ad_id]
            rows.append(dict(
                ad=ad_id, scope=s["scope_id"], elig=s["eligible"], src=ad["ad_source"], camp=ad["campaign_id"],
                spend=spend, outs=outs, ps=ps, ss=ss, rate=rate, meets=meets,
                cpo=round(spend / outs, 2) if outs and ps == "confirmed" else None,
                net=round(outs * ov - spend - ic, 2) if ov is not None and ps == "confirmed" else None,
                scope_cap=s["max_spend_usd"], ad_cap=lm["max_spend_usd"] if lm else None,
                cap_units=lm["remaining_capacity"] if lm else None, limit_id=lm["limit_id"] if lm else None,
                n_deliv=len(dels), windows=windows,
                # citation trail (not in challenge.py; extra keys only)
                delivery_ids=[d["delivery_id"] for d in dels], outcome_report_ids=out_ids,
                secondary_report_ids=sec_ids, sec_num=num, sec_den=den,
                limit_reason=lm["reason"] if lm else None))
    return rows


PARITY_KEYS = ("ad", "scope", "elig", "src", "camp", "spend", "outs", "ps", "ss", "rate", "meets", "cpo", "net",
               "scope_cap", "ad_cap", "cap_units", "limit_id", "n_deliv", "windows")
