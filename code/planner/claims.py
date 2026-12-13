"""Deterministic claim checks (D19, block 5d-final). Used by the planner's reply check and by the validator.

I12 claim check. A statement that something meets, or does not meet, the secondary limit must match the computed
result. A clause is a claim when it has a polarity word and a secondary-limit cue (the word limit, secondary, rate,
a % sign, or <= / >=). Its subject is found in this order:
  1. ids in the clause (ad_N, also written "Ad N"; arm_N; delivery_N; scope_N narrows an ad to one scope);
  2. a percent in the clause equal to a computed secondary rate (the limit's own value is ignored);
  3. for a completed-test finding, both arms of that test.
A clause with no subject is not checked. A positive claim fails if any subject does not meet the limit (or is not
measured); a negative claim fails if every subject meets it. Conditional text (decision rules of proposed tests) is
not checked.

I13 required test. When the question asks for a test (propose, design, draft, sketch, specify, recommend, suggest,
plan, outline or write ... a test, experiment or follow-up; or "test next"), the output must contain a proposed
comparison.
"""
from __future__ import annotations

import re

NEG = re.compile(r"\b(?:does not|doesn't|do not|did not|not) (?:meet|pass|satisfy)\b|\b(?:miss(?:es|ed)?|fails?|failed|"
                 r"exceeds?|exceeded|breach\w*|violat\w*)\b|\b(?:above|over|outside) the (?:\S+ )?limit\b", re.I)
POS = re.compile(r"\b(?:meets?|met|within|pass(?:es|ed)?|satisf(?:y|ies|ied)|compl(?:y|ies))\b|"
                 r"\b(?:below|under) the (?:\S+ )?limit\b", re.I)
CUE = re.compile(r"\blimit\b|%|\bsecondary\b|\brate\b|<=|>=|\u2264|\u2265", re.I)
SPLIT = re.compile(r"[.;]\s+|[.;]$|,\s*(?:but|while|whereas)\s+|\s+(?:but|while|whereas)\s+|,\s+")
AD = re.compile(r"\bad[_\s\u00a0\u202f]?(\d+)\b", re.I)
ARM = re.compile(r"\barm[_\s]?(\d+)\b", re.I)
SCOPE = re.compile(r"\bscope_(\d+)\b")
PCT = re.compile(r"(\d+(?:\.\d+)?)\s*%")
TEST_ASK = re.compile(r"\b(?:propose|design|draft|sketch|specify|recommend|suggest|plan|outline|write)\b[^.?!]{0,90}?"
                      r"\b(?:test|experiment|follow-up)\b|\btest next\b|\bwhat to test\b|\btestable\b", re.I)


def facts(ctx: dict) -> dict:
    """Computed results: client candidate rows and completed-test arms, each with ids, region, rate and meets."""
    rows = [{"ad": c["ad"], "scope": c["scope"], "arm": None, "delivery": set(c["delivery_ids"]),
             "region": str(c.get("region") or ""), "country": str(c.get("country") or ""),
             "rate": c["secondary_rate_pct"], "meets": c["meets_limit"]} for c in ctx["candidates"]]
    reg = {r["scope"]: (r["region"], r["country"]) for r in rows}
    arms = {cmp["comparison_id"]: [{"ad": a["ad"], "scope": a["scope"], "arm": a["arm_id"], "delivery": {a["delivery_id"]},
                                    "region": reg.get(a["scope"], ("", ""))[0], "country": reg.get(a["scope"], ("", ""))[1],
                                    "rate": a["secondary_rate_pct"], "meets": a["meets_limit"]} for a in cmp["arms"]]
            for cmp in ctx["completed_comparisons"]}
    return {"rows": rows, "arms": arms, "limit": float(ctx["request"]["secondary_limit_pct"])}


def _narrow(hit: list, clause: str) -> list:
    """An ad named without a scope: keep the rows whose region (or country) the clause names; if the results still
    differ, the subject is ambiguous and the clause is not checked."""
    if len({(x["scope"], x["arm"]) for x in hit}) <= 1:
        return hit
    low = clause.lower()
    named = [x for x in hit if (x["region"] and x["region"].lower() in low) or
             (x["country"] and re.search(rf"\b{re.escape(x['country'].lower())}\b", low))]
    hit = named or hit
    if len({x["meets"] for x in hit}) > 1:
        return []
    return hit


def _subjects(clause: str, f: dict, cmp_id=None):
    pool = f["rows"] + [a for v in f["arms"].values() for a in v]
    if cmp_id:
        pool = f["arms"].get(cmp_id, []) + f["rows"]
    ads = {f"ad_{m}" for m in AD.findall(clause)}
    arms_ = {f"arm_{int(m):02d}" for m in ARM.findall(clause)} | {f"arm_{m}" for m in ARM.findall(clause)}
    scopes = {f"scope_{m}" for m in SCOPE.findall(clause)}
    dels = set(re.findall(r"\bdelivery_\d+\b", clause))
    if ads or arms_ or dels:
        hit = [x for x in pool if (x["ad"] in ads and (not scopes or x["scope"] in scopes))
               or (x["arm"] and x["arm"] in arms_) or (x["delivery"] & dels)]
        if cmp_id and arms_:
            hit = [x for x in hit if x["arm"] in arms_]
        if not scopes and not arms_ and not dels:
            hit = _narrow(hit, clause)
        return hit
    pcts = [float(p) for p in PCT.findall(clause) if abs(float(p) - f["limit"]) > 1e-9]
    if pcts:
        return [x for x in pool if x["rate"] is not None and any(abs(x["rate"] - p) < 0.06 for p in pcts)]
    if cmp_id:
        return f["arms"].get(cmp_id, [])
    return []


def claim_errors(texts: list, f: dict) -> list:
    """texts: [(where, text, comparison_id or None)]. Returns I12 failures as strings."""
    errs = []
    for where, text, cmp_id in texts:
        for clause in SPLIT.split(text or ""):
            if not clause.strip() or not CUE.search(clause):
                continue
            neg, pos = bool(NEG.search(clause)), bool(POS.search(clause))
            if not (neg or pos):
                continue
            subj = _subjects(clause, f, cmp_id)
            if not subj:
                continue
            if neg:
                bad = all(x["meets"] is True for x in subj)
            else:
                bad = any(x["meets"] is not True for x in subj)
            if bad:
                who = ", ".join(sorted({x["arm"] or f"{x['ad']}/{x['scope']}" for x in subj}))[:80]
                state = ", ".join(f"{x['rate']}% meets={x['meets']}" for x in subj)[:80]
                errs.append(f"I12 {where}: '{clause.strip()[:90]}' says {'does not meet' if neg else 'meets'} the "
                            f"{f['limit']:g}% limit, but computed: {who} {state}")
    return errs


def texts_of(obj: dict) -> list:
    """The checkable texts of a planner reply or a merged row's parsed cells."""
    out = [("rationale", obj.get("rationale") or "", None)]
    for i, c in enumerate(obj.get("comparisons") or []):
        if c.get("status") == "analyzed":
            out.append((f"comparisons[{i}].finding", c.get("finding") or "", c.get("comparison_id")))
    for i, c in enumerate(obj.get("creative_recommendations") or []):
        out.append((f"creative_recommendations[{i}].reason", c.get("reason") or "", None))
    return out


def facts_from_pack(ds, req, T: list) -> dict:
    """The same facts as facts(ctx), built from the evidence pack rows (for the validator, which has no context)."""
    from .context import comparisons_for
    ctx = {"candidates": [{"ad": c["ad"], "scope": c["scope"], "delivery_ids": c["delivery_ids"],
                           "region": ds.scopes[c["scope"]]["region"], "country": ds.scopes[c["scope"]]["country"],
                           "secondary_rate_pct": c["rate"], "meets_limit": c["meets"]} for c in T],
           "completed_comparisons": comparisons_for(ds, req), "request": req}
    return facts(ctx)


def texts_of_row(row) -> list:
    import json
    return texts_of({"rationale": row["rationale"], "comparisons": json.loads(row["comparisons_json"]),
                     "creative_recommendations": json.loads(row["creative_recommendations_json"])})


def test_required(question: str) -> bool:
    return bool(TEST_ASK.search(question or ""))


def missing_test_error(question: str, comparisons: list):
    if test_required(question) and not any(c.get("status") == "proposed" for c in comparisons or []):
        return "I13 the question asks for a test, but comparisons has no proposed test"
    return None
