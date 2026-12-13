"""Planner context (S5 input, block 5d): everything the planner may cite, built by code from records dated on or
before as_of. The planner never sees or writes amounts, statuses or metric values it could change: the decision
(allocations, unallocated budget) is passed as fixed, and every number it may mention is in this context.

Parts:
- request fields and the campaign brief (dataset/campaign_briefs/<file>.md, matched by its "Campaign ID" line);
- the fixed decision; candidate rows (evidence pack) with their scope dimensions and record ids;
- the case's ads (copy, CTA, media path, source, creative-gate verdict);
- completed A/B comparisons whose arm deliveries are in the case's scopes, reported and delivered by as_of, with
  each arm's spend, qualifying outcomes, cost per outcome and secondary counts recomputed by code;
- video segments of the case's deliveries reported by as_of, with windows as mm:ss and CTA clicks per 100 starts;
- test feasibility when the directive extractor found a per-arm test price: estimated cost of two arms, the budget
  left after the rollout, and whether the test fits (unallocated_budget_usd is not reduced; invariant 9).
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Mapping, Optional

from evidence.pack import pick

BRIEFS = Path(__file__).resolve().parents[2] / "dataset" / "campaign_briefs"
CAMPAIGN_LINE = re.compile(r"\*\*Campaign ID\*\*\s*`(campaign_\d+)`")


@lru_cache(maxsize=1)
def _brief_index() -> dict:
    out = {}
    for p in sorted(BRIEFS.glob("*.md")):
        m = CAMPAIGN_LINE.search(p.read_text(encoding="utf-8"))
        if m:
            out[m.group(1)] = p
    return out


def brief_for(campaign_id: str) -> Optional[dict]:
    p = _brief_index().get(campaign_id)
    return None if p is None else {"file": f"campaign_briefs/{p.name}", "text": p.read_text(encoding="utf-8").strip()}


def mmss(ms: int) -> str:
    s = ms / 1000
    whole = int(s)
    frac = round(s - whole, 1)
    base = f"{whole // 60:02d}:{whole % 60:02d}"
    return base if frac == 0 else f"{base}{str(frac)[1:]}"


def _num(x):
    if x is None:
        return None
    return int(x) if float(x).is_integer() else round(float(x), 2)


def _arm_result(ds, req, delivery_id: str) -> dict:
    a = req["as_of"]
    d = ds.deliveries[delivery_id]
    o = pick([x for x in ds.outcomes_by_delivery[delivery_id] if x["event"] == req["success_event"]], a)
    s = pick([x for x in ds.secondaries_by_delivery[delivery_id] if x["metric"] == req["secondary_metric"]], a)
    ps = "unavailable" if o is None else ("pending" if o["count"] is None else "confirmed")
    ss = "unavailable" if s is None else ("pending" if s["numerator"] is None else
                                          "unavailable" if not s["denominator"] else "confirmed")
    outs = o["count"] if ps == "confirmed" else None
    rate = round(s["numerator"] / s["denominator"] * 100, 2) if ss == "confirmed" else None
    lim, op = float(req["secondary_limit_pct"]), req["secondary_operator"]
    return {"delivery_id": delivery_id, "ad": d["ad_id"], "scope": d["scope_id"], "delivery_date": d["delivery_date"],
            "spend_usd": _num(d["spend_usd"]), "qualifying_outcomes": outs, "primary_status": ps,
            "cost_per_outcome_usd": _num(d["spend_usd"] / outs) if outs else None,
            "secondary_numerator": s["numerator"] if ss == "confirmed" else None,
            "secondary_denominator": s["denominator"] if ss == "confirmed" else None,
            "secondary_rate_pct": _num(rate), "secondary_status": ss,
            "meets_limit": None if rate is None else (rate <= lim if op == "<=" else rate >= lim),
            "outcome_report_id": o["report_id"] if o else None, "secondary_report_id": s["report_id"] if s else None,
            "secondary_expected_note": None if ss != "pending" else f"reported {s['reported_on']}, still pending"}


def comparisons_for(ds, req) -> list:
    a = req["as_of"]
    case_scopes = {s["scope_id"] for s in ds.scopes_by_case[req["case_id"]]}
    out = []
    for cid, arms in sorted(ds.comparisons.items()):
        if any(r["delivery_id"] not in ds.deliveries for r in arms):
            continue
        if not all(ds.deliveries[r["delivery_id"]]["scope_id"] in case_scopes for r in arms):
            continue
        if any(r["reported_on"] > a or ds.deliveries[r["delivery_id"]]["delivery_date"] > a for r in arms):
            continue
        res = []
        for r in sorted(arms, key=lambda r: r["arm_id"]):
            x = _arm_result(ds, req, r["delivery_id"])
            x.update(arm_id=r["arm_id"], changed_element=r["changed_element"], held_fixed=r["held_fixed"],
                     assignment_method=r["assignment_method"])
            res.append(x)
        derived = {}
        if len(res) == 2 and all(x["qualifying_outcomes"] for x in res):
            o1, o2 = res[0]["qualifying_outcomes"], res[1]["qualifying_outcomes"]
            hi, lo = max(o1, o2), min(o1, o2)
            derived["outcome_lift_pct_higher_vs_lower"] = _num((hi - lo) / lo * 100)
            derived["outcome_difference"] = hi - lo
        if len(res) == 2 and all(x["cost_per_outcome_usd"] for x in res):
            derived["cost_per_outcome_difference_usd"] = _num(abs(res[0]["cost_per_outcome_usd"] - res[1]["cost_per_outcome_usd"]))
        out.append({"comparison_id": cid, "reported_on": max(r["reported_on"] for r in arms), "arms": res,
                    "derived": derived})
    return out


def segments_for(ds, req, delivery_ids) -> list:
    a = req["as_of"]
    out = []
    for did in delivery_ids:
        for s in sorted(ds.segments_by_delivery.get(did, []), key=lambda s: s["segment_start_ms"]):
            if s["reported_on"] > a:
                continue
            st = s["playbacks_at_start"]
            out.append({"segment_report_id": s["segment_report_id"], "delivery_id": did,
                        "ad": ds.deliveries[did]["ad_id"],
                        "window": f"{mmss(s['segment_start_ms'])}\u2013{mmss(s['segment_end_ms'])}",
                        "start": mmss(s["segment_start_ms"]), "end": mmss(s["segment_end_ms"]),
                        "playbacks_at_start": st, "playbacks_at_end": s["playbacks_at_end"],
                        "cta_clicks": s["cta_clicks"],
                        "cta_clicks_per_100_starts": _num(s["cta_clicks"] / st * 100) if st else None})
    return out


def feasibility(directives: Optional[Mapping], unallocated: float) -> Optional[dict]:
    """Code-computed test cost. Only when the extractor found exactly one per-arm price (two arms assumed, as in the
    question's 'each arm' wording the prompt asks for); otherwise None."""
    prices = sorted({float(str(p["amount_usd_per_arm"]).replace(",", "")) for p in (directives or {}).get("test_prices", [])})
    if len(prices) != 1:
        return None
    est = prices[0] * 2
    return {"per_arm_usd": _num(prices[0]), "arms": 2, "estimated_cost_usd": _num(est),
            "available_for_test_usd": _num(unallocated), "fits_budget": est <= unallocated + 1e-9,
            "shortfall_usd": _num(max(0.0, est - unallocated)), "room_above_test_usd": _num(max(0.0, unallocated - est)),
            "per_arm_affordable_usd": _num(unallocated / 2)}


VIDEO_Q = re.compile(r"opening|timestamp|segment|playback|\bshot\b|scene|\bcut\b|\bCTA click", re.I)
STATUS_CODE = {"confirmed": "c", "pending": "p", "unavailable": "u", "partial_window": "w"}


def segments_shown(ctx: dict) -> bool:
    """D17: video segments go into the prompt (and count as citable) only when the question is about video
    playback, openings, timestamps or CTA clicks."""
    return bool(ctx["video_segments"]) and bool(VIDEO_Q.search(ctx["request"]["question"]))


def _ids_cell(ids: list):
    return ids[0] if len(ids) == 1 else (" ".join(ids) if ids else None)


def _sentences(text: str) -> list:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def _brief_compact(text: str) -> str:
    """The brief without markdown marks, headings or the campaign-id line, as one line."""
    keep = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("#") or "Campaign ID" in ln:
            continue
        keep.append(re.sub(r"[*`]", "", ln).lstrip("- ").strip())
    return " ".join(keep)


def compact(ctx: dict) -> dict:
    """D17 (block 5d-finish): the prompt form of the context. Same ids, timestamps and numbers the planner's check
    uses; repeated text removed: tables carry one header row, scope dimensions appear once per scope, sentences shared
    by both arms of a comparison appear once, null fields and the brief's markdown are dropped."""
    r = ctx["request"]
    req = {"case": r["case_id"], "question": r["question"], "as_of": r["as_of"], "deadline": r["decision_deadline"],
           "budget": r["budget_usd"], "objective": r["objective"], "outcome": r["success_event"],
           "secondary": f"{r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%"}
    for k, src in (("value_per_outcome", "outcome_value_usd"), ("incentive", "incentive_cost_usd")):
        if r[src]:
            req[k] = r[src]
    scopes = {}
    cols = ["ad", "scope", "spend", "outs", "cpo", "net", "s_num", "s_den", "s_pct", "meets", "st",
            "ad_limit", "limit", "funded", "deliv", "out_rep", "sec_rep"]
    rows = []
    for c in ctx["candidates"]:
        if c["scope"] not in scopes:
            dims = "/".join(str(c[k]) for k in ("country", "region", "language", "channel", "os", "age_band"))
            cap = "" if c["scope_cap_usd"] is None else f"; cap {c['scope_cap_usd']}"
            scopes[c["scope"]] = f"{dims}; {c['audience']}; {'eligible' if c['eligible'] == 1 else 'NOT eligible'}{cap}"
        st = c["primary_status"] if c["primary_status"] == c["secondary_status"] else \
            f"{c['primary_status']}/{c['secondary_status']}"
        st = "/".join(STATUS_CODE.get(x, x) for x in st.split("/"))
        elig = c["eligible"] == 1
        rows.append([c["ad"], c["scope"], c["spend_usd"],
                     c["qualifying_outcomes"], c["cost_per_outcome_usd"], c["net_value_usd"], c["secondary_numerator"],
                     c["secondary_denominator"], c["secondary_rate_pct"], c["meets_limit"], st, c["ad_limit_usd"],
                     c["limit_id"], c["funded_usd"], _ids_cell(c["delivery_ids"]) if elig else None,
                     _ids_cell(c["outcome_report_ids"]) if elig else None,
                     _ids_cell(c["secondary_report_ids"]) if elig else None])
    keep = [i for i in range(len(cols)) if any(r[i] is not None for r in rows)]
    cols, rows = [cols[i] for i in keep], [[r[i] for i in keep] for r in rows]
    for r in rows:                                   # trailing empty cells: the header still fixes each position
        while r and r[-1] is None:
            r.pop()
    by_text = {}
    for a, x in ctx["ads"].items():
        v = (x["ad_copy"], x["cta"]) + ((x["creative_gate"],) if x["creative_gate"] != "not gated" else ())
        by_text.setdefault(v, []).append(a)
    ads = {",".join(ids): list(v) for v, ids in by_text.items()}     # identical copy listed once
    ab = []
    for cmp in ctx["completed_comparisons"]:
        sent = [set(_sentences(a["changed_element"])) for a in cmp["arms"]]
        shared = set.intersection(*sent) if sent else set()
        fixed = _sentences(cmp["arms"][0]["held_fixed"]) if cmp["arms"] else []
        arms = []
        for a in cmp["arms"]:
            arms.append([a["arm_id"], a["delivery_id"], a["ad"], a["scope"], a["spend_usd"], a["qualifying_outcomes"],
                         a["cost_per_outcome_usd"], a["secondary_numerator"], a["secondary_denominator"],
                         a["secondary_rate_pct"], a["meets_limit"],
                         f"{STATUS_CODE.get(a['primary_status'], a['primary_status'])}/"
                         f"{STATUS_CODE.get(a['secondary_status'], a['secondary_status'])}",
                         a["outcome_report_id"], a["secondary_report_id"],
                         " ".join(s for s in _sentences(a["changed_element"]) if s not in shared)])
        ab.append({"id": cmp["comparison_id"], "reported_on": cmp["reported_on"],
                   "changed_in_both": " ".join(s for s in _sentences(cmp["arms"][0]["changed_element"]) if s in shared),
                   "held_fixed": " ".join(fixed[:1]),
                   "arm_cols": ["arm", "delivery", "ad", "scope", "spend", "outcomes", "cpo", "sec_num", "sec_den",
                                "sec_pct", "meets", "status", "outcome_report", "secondary_report", "arm_change"],
                   "arms": arms, **({"derived": cmp["derived"]} if cmp["derived"] else {})})
    elig_dids = {d for c in ctx["candidates"] if c["eligible"] == 1 for d in c["delivery_ids"]}
    segs = [[s["segment_report_id"], s["ad"], s["start"], s["end"], s["playbacks_at_start"], s["cta_clicks"],
             s["cta_clicks_per_100_starts"]] for s in ctx["video_segments"] if s["delivery_id"] in elig_dids]
    out = {"request": req, "brief": _brief_compact((ctx["brief"] or {}).get("text", "")),
           "fixed_plan": {"alloc": [[x["ad"], x["scope"], x["usd"]] for x in ctx["decision_fixed"]["allocations"]],
                          "unallocated": ctx["decision_fixed"]["unallocated_usd"]},
           "scopes(country/region/lang/channel/os/age)": scopes, "st": "c confirmed, p pending, u unavailable, w partial_window",
           "row_cols": cols, "rows": rows, "ads(copy,cta,gate)": ads}
    peers = sorted({c["ad"] for c in ctx["candidates"] if c["ad_source"] == "peer"})
    if peers:
        out["peer_ads"] = peers
    if ab:
        out["completed_tests"] = ab
    if segs and segments_shown(ctx):
        out["seg_cols"] = ["segment", "ad", "start", "end", "starts", "cta_clicks", "per_100_starts"]
        out["video_segments"] = segs
    if ctx.get("test_feasibility"):
        out["test_cost"] = ctx["test_feasibility"]
    return out


def build_context(ds, req: Mapping, rows: list, plan: tuple, *, directives: Optional[Mapping] = None,
                  verdicts: Optional[Mapping] = None) -> dict:
    alloc, un = plan
    funded = {(a, s): amt for a, s, amt in alloc}
    case_rows = [c for c in rows if c["camp"] == req["campaign_id"] or c["src"] == "peer"]
    cands = []
    for c in case_rows:
        sc = ds.scopes[c["scope"]]
        cands.append({
            "ad": c["ad"], "scope": c["scope"], "ad_source": c["src"], "eligible": c["elig"],
            "country": sc["country"], "region": sc["region"], "language": sc["language"], "audience": sc["audience"],
            "platform": sc["platform"], "channel": sc["channel"], "os": sc["os"], "age_band": sc["age_band"],
            "scope_cap_usd": _num(c["scope_cap"]), "spend_usd": _num(c["spend"]),
            "qualifying_outcomes": c["outs"] if c["ps"] == "confirmed" else None, "primary_status": c["ps"],
            "cost_per_outcome_usd": _num(c["cpo"]), "net_value_usd": _num(c["net"]),
            "secondary_rate_pct": _num(c["rate"]), "secondary_numerator": c["sec_num"] if c["ss"] == "confirmed" else None,
            "secondary_denominator": c["sec_den"] if c["ss"] == "confirmed" else None,
            "secondary_status": c["ss"], "meets_limit": c["meets"], "ad_limit_usd": _num(c["ad_cap"]),
            "limit_id": c["limit_id"], "limit_reason": c["limit_reason"], "delivery_ids": c["delivery_ids"],
            "outcome_report_ids": c["outcome_report_ids"], "secondary_report_ids": c["secondary_report_ids"],
            "funded_usd": _num(funded.get((c["ad"], c["scope"]), 0))})
    ads = {}
    for ad_id in sorted({c["ad"] for c in case_rows}):
        ad = ds.ads[ad_id]
        ads[ad_id] = {"ad_copy": ad["ad_copy"], "cta": ad["cta"], "media_path": ad["media_path"],
                      "ad_source": ad["ad_source"], "brand": ad["brand"],
                      "creative_gate": (verdicts or {}).get((req["case_id"], ad_id), "not gated")}
    dids = [d for c in case_rows for d in c["delivery_ids"]]
    return {
        "request": {k: req[k] for k in ("case_id", "campaign_id", "question", "as_of", "decision_deadline", "budget_usd",
                                         "objective", "success_event", "outcome_value_usd", "incentive_cost_usd",
                                         "secondary_metric", "secondary_operator", "secondary_limit_pct")},
        "brief": brief_for(req["campaign_id"]),
        "decision_fixed": {"allocations": [{"ad": a, "scope": s, "usd": _num(amt)} for a, s, amt in alloc],
                           "unallocated_usd": _num(un)},
        "candidates": cands,
        "ads": ads,
        "completed_comparisons": comparisons_for(ds, req),
        "video_segments": segments_for(ds, req, dids),
        "test_feasibility": feasibility(directives, un),
    }
