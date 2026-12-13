"""Invariants 1-10 of docs/DESIGN.md section 3, plus I11 (shared cap stated in the question; DECISIONS_v2 D11), as code
(S3 validator).

Each check takes the request, the written row (the strings of one output.csv row), the dataset and the
candidate table of the request, and returns a CheckResult(name, ok, case_id, detail).
`validate_row` runs all ten; `validate_file` adds the file-level part of invariant 8 (LF line endings).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Union

JSON_COLS = ("allocations_json", "decision_metrics_json", "creative_recommendations_json", "comparisons_json",
             "evidence_refs_json")
INDIVISIBLE_RE = re.compile(r"no partial placement|indivisible", re.I)


@dataclass
class CheckResult:
    name: str
    ok: bool
    case_id: str
    detail: str = ""


CHECKS = [
    ("I1_budget_balance", "sum(allocation_usd) + unallocated_budget_usd = budget_usd, to the cent"),
    ("I2_scope_in_case_and_eligible", "each funded scope has case_id = the request's case_id and eligible = 1"),
    ("I3_ad_is_campaign_ad", "each funded ad has ad_source 'campaign' and the request's campaign_id"),
    ("I4_metrics_confirmed_and_meet_limit", "each funded (ad, scope): primary confirmed; secondary confirmed and meets the limit"),
    ("I5_within_ad_limit_and_scope_cap", "allocation <= effective ad limit; scope total <= scope max_spend; "
                                         "an all-or-nothing limit is booked in full or not at all"),
    ("I6_cited_records_on_or_before_as_of", "every evidence_refs source_id exists and none is dated after as_of"),
    ("I7_pending_written_as_null", "a metric whose status is not confirmed has value null, never 0"),
    ("I8_json_cells_compact_arrays", "each _json cell is a compact single-line array of objects (file: LF only)"),
    ("I9_test_cost_not_in_unallocated", "proposed test costs do not reduce unallocated_budget_usd"),
    ("I10_whole_dollar_allocations", "allocations are whole dollars when the caps are whole numbers"),
    ("I11_within_shared_cap", "the total allocated to the ads a shared cap covers is at most the cap in force at as_of "
                              "(cap stated in the question text; D11)"),
    ("I12_claims_match_computed", "every meets / does-not-meet statement matches the computed result (D19)"),
    ("I13_requested_test_present", "a question that asks for a test has a proposed comparison (D19)"),
]


def _f(x) -> Optional[float]:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _allocs(row: Mapping) -> list:
    return [(a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"]))
            for a in json.loads(row["allocations_json"])]


def record_date(ds, sid: str):
    """(exists, date or None) for a citable id. Deliveries use delivery_date; reports and limits use reported_on."""
    if sid in ds.outcomes:
        return True, ds.outcomes[sid]["reported_on"]
    if sid in ds.secondaries:
        return True, ds.secondaries[sid]["reported_on"]
    if sid in ds.limits:
        return True, ds.limits[sid]["reported_on"]
    if sid in ds.segments:
        return True, ds.segments[sid]["reported_on"]
    if sid in ds.deliveries:
        return True, ds.deliveries[sid]["delivery_date"]
    if sid in ds.comparisons:
        return True, max(r["reported_on"] for r in ds.comparisons[sid])
    arm = [r for r in ds.ab_rows if r["arm_id"] == sid]
    if arm:
        return True, max(r["reported_on"] for r in arm)
    if sid in ds.scopes or sid in ds.ads:
        return True, None
    return False, None


def _r(name, ok, cid, detail=""):
    return CheckResult(name, bool(ok), cid, detail)


def check_i1(req, row, ds, T):
    cid = req["case_id"]
    total = sum(a[2] for a in _allocs(row)) + float(row["unallocated_budget_usd"])
    budget = float(req["budget_usd"])
    return _r("I1_budget_balance", abs(total - budget) < 0.005, cid, f"allocated+unallocated={total:.2f} budget={budget:.2f}")


def check_i2(req, row, ds, T):
    cid = req["case_id"]
    bad = [s for _, s, _ in _allocs(row)
           if s not in ds.scopes or ds.scopes[s]["case_id"] != cid or ds.scopes[s]["eligible"] != 1]
    return _r("I2_scope_in_case_and_eligible", not bad, cid, f"bad scopes: {bad}" if bad else "")


def check_i3(req, row, ds, T):
    cid = req["case_id"]
    bad = [a for a, _, _ in _allocs(row)
           if a not in ds.ads or ds.ads[a]["ad_source"] != "campaign" or ds.ads[a]["campaign_id"] != req["campaign_id"]]
    return _r("I3_ad_is_campaign_ad", not bad, cid, f"bad ads: {bad}" if bad else "")


def check_i4(req, row, ds, T):
    cid = req["case_id"]
    by = {(c["ad"], c["scope"]): c for c in T}
    bad = []
    for a, s, _ in _allocs(row):
        c = by.get((a, s))
        if c is None or c["ps"] != "confirmed" or c["ss"] != "confirmed" or c["meets"] is not True:
            bad.append((a, s, None if c is None else (c["ps"], c["ss"], c["meets"])))
    return _r("I4_metrics_confirmed_and_meet_limit", not bad, cid, f"failing rows: {bad}" if bad else "")


def check_i5(req, row, ds, T):
    cid = req["case_id"]
    by = {(c["ad"], c["scope"]): c for c in T}
    bad, per_scope = [], {}
    for a, s, amt in _allocs(row):
        c = by.get((a, s))
        per_scope[s] = per_scope.get(s, 0.0) + amt
        if c is None:
            continue
        if c["ad_cap"] is not None and amt > c["ad_cap"] + 1e-9:
            bad.append(f"{a}/{s} {amt:g} > ad limit {c['ad_cap']:g} ({c['limit_id']})")
        if c["ad_cap"] is not None and c.get("limit_reason") and INDIVISIBLE_RE.search(c["limit_reason"]) \
                and amt not in (0, c["ad_cap"]):
            bad.append(f"{a}/{s} {amt:g} is a partial booking of the all-or-nothing limit {c['ad_cap']:g} ({c['limit_id']})")
    for s, tot in per_scope.items():
        cap = ds.scopes[s]["max_spend_usd"] if s in ds.scopes else None
        if cap is not None and tot > cap + 1e-9:
            bad.append(f"{s} total {tot:g} > scope max_spend {cap:g}")
    return _r("I5_within_ad_limit_and_scope_cap", not bad, cid, "; ".join(bad))


def check_i6(req, row, ds, T):
    cid = req["case_id"]
    bad = []
    for e in json.loads(row["evidence_refs_json"]):
        sid = e.get("source_id")
        if sid == cid:
            continue
        exists, date = record_date(ds, sid)
        if not exists:
            bad.append(f"{sid} unknown")
        elif date is not None and date > req["as_of"]:
            bad.append(f"{sid} dated {date} > as_of {req['as_of']}")
    return _r("I6_cited_records_on_or_before_as_of", not bad, cid, "; ".join(bad[:5]))


def check_i7(req, row, ds, T):
    cid = req["case_id"]
    bad = []
    for m in json.loads(row["decision_metrics_json"]):
        for part in ("primary", "secondary"):
            p = m.get(part) or {}
            if p.get("status") != "confirmed" and p.get("value") is not None:
                bad.append(f"{m.get('ad_variant_id')}/{(m.get('scope') or {}).get('scope_id')} {part} "
                           f"status {p.get('status')} value {p.get('value')}")
    return _r("I7_pending_written_as_null", not bad, cid, "; ".join(bad[:5]))


def check_i8(req, row, ds, T):
    cid = req["case_id"]
    bad = []
    for col in JSON_COLS:
        cell = row[col]
        try:
            v = json.loads(cell)
        except (TypeError, ValueError):
            bad.append(f"{col} is not JSON")
            continue
        if not isinstance(v, list) or not all(isinstance(x, dict) for x in v):
            bad.append(f"{col} is not an array of objects")
        if "\n" in cell or "\r" in cell:
            bad.append(f"{col} spans lines")
        if cell != json.dumps(v, separators=(",", ":"), ensure_ascii=False):
            bad.append(f"{col} is not compact")
    return _r("I8_json_cells_compact_arrays", not bad, cid, "; ".join(bad))


def check_i9(req, row, ds, T):
    """Fails only when a priced proposed test was subtracted: unallocated = budget - rollout - test cost."""
    cid = req["case_id"]
    costs = [_f(c.get("estimated_cost_usd")) for c in json.loads(row["comparisons_json"])
             if c.get("status") == "proposed" and _f(c.get("estimated_cost_usd"))]
    rollout_left = float(req["budget_usd"]) - sum(a[2] for a in _allocs(row))
    un = float(row["unallocated_budget_usd"])
    subtracted = [c for c in costs if abs(un - (rollout_left - c)) < 0.005 and c > 0]
    return _r("I9_test_cost_not_in_unallocated", not subtracted, cid,
              f"priced proposed tests: {len(costs)}" + (f"; cost {subtracted[0]:g} was subtracted" if subtracted else ""))


def check_i10(req, row, ds, T):
    cid = req["case_id"]
    by = {(c["ad"], c["scope"]): c for c in T}
    bad = []
    for a, s, amt in _allocs(row):
        c = by.get((a, s), {})
        caps = [x for x in (c.get("ad_cap"), c.get("scope_cap"), _f(req["budget_usd"])) if x is not None]
        if all(float(x).is_integer() for x in caps) and not float(amt).is_integer():
            bad.append(f"{a}/{s} {amt}")
    return _r("I10_whole_dollar_allocations", not bad, cid, "; ".join(bad))


def check_i11(req, row, ds, T):
    from solver.textcaps import shared_cap
    cid = req["case_id"]
    cap = shared_cap(req)
    if cap is None:
        return _r("I11_within_shared_cap", True, cid, "no shared cap in the question")
    tot = sum(a[2] for a in _allocs(row) if a[0] in cap.ads)
    return _r("I11_within_shared_cap", tot <= cap.amount + 1e-9, cid,
              f"covered ads {sorted(cap.ads)} total {tot:g} vs cap {cap.amount:g} (effective {cap.effective_on})")


def check_i12(req, row, ds, T):
    """I12 (D19): every 'meets' / 'does not meet' statement matches the computed result for its ad, arm and limit."""
    from planner.claims import claim_errors, facts_from_pack, texts_of_row
    errs = claim_errors(texts_of_row(row), facts_from_pack(ds, req, T))
    return _r("I12_claims_match_computed", not errs, req["case_id"], "; ".join(errs[:3]))


def check_i13(req, row, ds, T):
    """I13 (D19): a question that asks for a test has a proposed comparison in the output. A deterministic draft
    without planner text fails it by design: the test text comes from the planner."""
    from planner.claims import missing_test_error
    e = missing_test_error(req["question"], json.loads(row["comparisons_json"]))
    return _r("I13_requested_test_present", e is None, req["case_id"], e or "")


ALL = [check_i1, check_i2, check_i3, check_i4, check_i5, check_i6, check_i7, check_i8, check_i9, check_i10, check_i11,
       check_i12, check_i13]


def validate_row(req: Mapping, row: Mapping, ds, T: list) -> list:
    out = []
    for fn, (name, _) in zip(ALL, CHECKS):
        try:
            out.append(fn(req, row, ds, T))
        except Exception as e:  # noqa: BLE001 - a malformed row fails the check, it does not stop the run
            out.append(CheckResult(name, False, req["case_id"], f"check raised {type(e).__name__}: {e}"))
    return out


def validate_file(path: Union[str, Path]) -> CheckResult:
    raw = Path(path).read_bytes()
    return CheckResult("I8_file_lf_line_endings", b"\r\n" not in raw and not raw.startswith(b"\xef\xbb\xbf"), "-",
                       "CRLF or BOM found" if (b"\r\n" in raw or raw.startswith(b"\xef\xbb\xbf")) else "")
