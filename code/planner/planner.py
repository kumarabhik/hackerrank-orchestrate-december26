"""Planner (S5, block 5d): one text-model call per case writes the creative recommendations, comparisons, extra
evidence notes and the rationale. It cannot change the decision.

Rules
- Input: the context from planner/context.py. Output: one JSON object with creative_recommendations, comparisons,
  evidence_refs and rationale. The allocations, unallocated budget and decision metrics are never in the reply; the
  row keeps the writer's cells for them, so amounts, statuses and metric values cannot change.
- Checks on the reply (any failure rejects the attempt):
  * ids: every ad_variant_id is a campaign ad of the case (or null for a new creative); every source_id and
    comparison_id is an id present in the context (so it exists and is dated on or before as_of);
  * analyzed comparisons name a completed comparison of the context; their arms are set by code from it;
  * proposed comparisons have comparison_id null, at least two arms, varied, held_fixed and a decision_rule;
  * timestamps (mm:ss) in a creative reference are window bounds of a video segment in the context;
  * numbers: every number written in the text is a number of the context or the question (rounded to 0, 1 or 2
    decimals), or a whole number from 0 to 12;
  * test cost fields are written by code only (from context.test_feasibility); the model's are discarded.
- Attempts: at most 3 calls per case. A rejected attempt is retried with the reasons; after 3 failures the row keeps
  the deterministic text and the rationale records "planner text unavailable after 3 failed attempts".
- The provider caches by prompt hash, so a re-run with the same context costs no calls.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Optional

from providers.base import estimate_tokens, redact_org
from solver.flags import FLAG_ABOVE_HISTORY

from .claims import claim_errors, facts, missing_test_error, texts_of
from .context import compact, segments_shown
from .derived import derived_values

PROMPT_VERSION = "planner-v4.1"
MAX_ATTEMPTS = 3
MAX_TOKENS = 1500                  # D17: output cap (reasoning plus JSON)
MAX_INPUT_TOKENS = 2000            # D17: estimate_tokens(system + user) per call
# D19: no length limit is stated for the rationale in problem_statement.md, SUBMISSION.md or README.md (only "brief";
# rationale_limit_trace_20261213T100741Z.txt), so the limit is 600 characters; the earlier 300 had no source.
RATIONALE_MAX = 600
FALLBACK_NOTE = "Planner text unavailable after 3 failed attempts; creative and test fields left empty."

SYSTEM = (
    "Write the explanation parts of a campaign budget plan. fixed_plan is final: never change amounts. Use only "
    "the context JSON. Reply with one JSON object only:\n"
    '{"creative_recommendations":[{"ad_variant_id","element","proposed_change","reference","reason","source_id"}],'
    '"comparisons":[...],"evidence_refs":[{"source_id","detail"}],"rationale":"..."}\n'
    "creative_recommendations: only if the question asks for a creative edit, new creative or creative test; "
    "ad_variant_id from the context or null for a new creative; reference = a start\u2013end window from "
    "video_segments, an exact copy line or an image detail; source_id = its segment or ad id.\n"
    "comparisons: completed test {status:'analyzed',comparison_id,varied,held_fixed,finding}, where comparison_id is "
    "an id listed in completed_tests (no completed_tests: no analyzed entry); the finding gives both arms' primary "
    "and secondary results, which meet the limit (use each row's meets value), what is pending, whether the plan "
    "changes; credit one element only if isolated. If the question asks for a test, add {status:'proposed',"
    "comparison_id:null,arms,varied,held_fixed,decision_rule}. No comparison needed: []. Lists hold short strings. "
    "Language: check copy and audience language. Peers: ideas only.\n"
    "evidence_refs: source_id is exactly one record id from the context (for example scope_12 or outcome-report_40).\n"
    "rationale: 2 to 4 short sentences, at most 600 characters: fit to goal, budget and secondary limit; what would "
    "change the plan.\n"
    "Shapes (copy them): analyzed {\"status\":\"analyzed\",\"comparison_id\":\"ab-test_1\",\"varied\":[\"attachment\"],"
    "\"held_fixed\":[\"copy\",\"audience\"],\"finding\":\"...\"}; proposed {\"status\":\"proposed\",\"comparison_id\":null,"
    "\"arms\":[\"current opening\",\"new opening\"],\"varied\":[\"opening scene\"],\"held_fixed\":[\"audience\"],"
    "\"decision_rule\":\"Switch if ...\"}.\n"
    "Numbers: copy them from the context, the question or the derived list (computed values with their formulas). "
    "Never compute a new number, never invent ids, dates, prices or results, never write test costs."
)

NUM = re.compile(r"(?<![\w.])\d+(?:,\d{3})*(?:\.\d+)?")
STAMP = re.compile(r"\b\d{2}:\d{2}(?:\.\d)?\b")
TEXT_KEYS = ("element", "proposed_change", "reference", "reason", "finding", "decision_rule", "detail")
COST_KEYS = ("estimated_cost_usd", "available_for_test_usd", "fits_budget", "fits_deadline")


ID_RX = re.compile(r"\b(?:case|scope|ad|delivery|arm|ab-test|outcome-report|secondary-report|ad-limit|video-segment)_\d+\b")


def _ids(ctx: dict) -> set:
    """D17: the ids the check accepts are exactly the record ids shown in the prompt (compact context)."""
    return set(ID_RX.findall(_dumps(compact(ctx))))


def _ids_full(ctx: dict) -> set:
    out = {ctx["request"]["case_id"]} | set(ctx["ads"])
    for c in ctx["candidates"]:
        out |= {c["scope"], c["ad"], *(c["delivery_ids"]), *(c["outcome_report_ids"]), *(c["secondary_report_ids"])}
        if c["limit_id"]:
            out.add(c["limit_id"])
    for cmp in ctx["completed_comparisons"]:
        out.add(cmp["comparison_id"])
        for a in cmp["arms"]:
            out |= {a["arm_id"], a["delivery_id"], a["ad"], a["scope"]}
            out |= {x for x in (a["outcome_report_id"], a["secondary_report_id"]) if x}
    for s in (ctx["video_segments"] if segments_shown(ctx) else []):
        out |= {s["segment_report_id"], s["delivery_id"]}
    return out


def _numbers(text: str) -> list:
    return [float(x.replace(",", "")) for x in NUM.findall(text or "")]


def allowed_numbers(ctx: dict) -> set:
    """Numbers the model saw: the compact prompt context (which holds the question) and the derived list (D19)."""
    vals = set(_numbers(json.dumps(compact(ctx), ensure_ascii=False)))
    vals |= {float(d["value"]) for d in derived_values(ctx)}
    out = set()
    for v in vals:
        out |= {round(v, 2), round(v, 1), float(round(v))}
    return out


AD_WORD = re.compile(r"\b[Aa]d[\s\u00a0\u202f]+(\d+)\b")


def _strip_ad_words(text: str, ids: set) -> str:
    """D19: 'Ad 87' (any space, including U+202F) is the id ad_87 when ad_87 is in the evidence, not a value."""
    return AD_WORD.sub(lambda m: "ad" if f"ad_{m.group(1)}" in ids else m.group(0), text or "")


PER_100 = re.compile(r"\bper \$?100\b", re.I)


def per_100_listed(ctx: dict) -> bool:
    """The evidence lists a per-100 measure: the video-segment column per_100_starts is shown, or the question
    itself asks for a figure per 100 (for example 'claims per $100 of observed ad spend')."""
    c = compact(ctx)
    return "per_100_starts" in (c.get("seg_cols") or []) or bool(PER_100.search(c["request"]["question"]))


def _strip_per_100(text: str, ctx: dict) -> str:
    """Step 7 (block 5d-finish): '100' in the unit phrase 'per 100' is a unit, not a value, when the evidence lists
    a per-100 measure. Any other 100, and every other number, is still checked."""
    return PER_100.sub("per", text or "") if per_100_listed(ctx) else (text or "")


def _num_ok(x: float, allowed: set) -> bool:
    return (x.is_integer() and 0 <= x <= 12) or round(x, 2) in allowed


def _strings(v) -> bool:
    return isinstance(v, list) and v and all(isinstance(x, str) and x.strip() for x in v)


def check_reply(obj, ctx: dict) -> list:
    """Reasons the reply is rejected ([] = accepted)."""
    if not isinstance(obj, dict):
        return ["reply is not a JSON object"]
    errs = []
    ids, allowed = _ids(ctx), allowed_numbers(ctx)
    campaign_ads = {a for a, x in ctx["ads"].items() if x["ad_source"] == "campaign"}
    bounds = {x for s in (compact(ctx).get("video_segments") or []) for x in (s[2], s[3])}
    done_ids = {c["comparison_id"] for c in ctx["completed_comparisons"]}
    texts = []
    for k in ("creative_recommendations", "comparisons", "evidence_refs"):
        if not isinstance(obj.get(k), list) or not all(isinstance(x, dict) for x in obj.get(k)):
            errs.append(f"{k} must be a list of objects")
    if not isinstance(obj.get("rationale"), str) or not obj["rationale"].strip():
        errs.append("rationale must be a non-empty string")
    elif len(obj["rationale"]) > RATIONALE_MAX:
        errs.append(f"rationale is {len(obj['rationale'])} characters (at most {RATIONALE_MAX})")
    if errs:
        return errs
    texts.append(obj["rationale"])
    for i, cr in enumerate(obj["creative_recommendations"]):
        ad = cr.get("ad_variant_id")
        if ad is not None and ad not in campaign_ads:
            errs.append(f"creative_recommendations[{i}].ad_variant_id {ad!r} is not a campaign ad of this case")
        for k in ("element", "proposed_change"):
            if not isinstance(cr.get(k), str) or not cr[k].strip():
                errs.append(f"creative_recommendations[{i}].{k} is missing")
        if cr.get("source_id") is not None and cr["source_id"] not in ids:
            errs.append(f"creative_recommendations[{i}].source_id {cr['source_id']!r} is not in the context")
        for st in STAMP.findall(str(cr.get("reference") or "")):
            if st not in bounds:
                errs.append(f"creative_recommendations[{i}].reference timestamp {st} is not a segment bound in the context")
        texts += [str(cr.get(k) or "") for k in TEXT_KEYS if k != "reference" or not STAMP.search(str(cr.get(k) or ""))]
    for i, c in enumerate(obj["comparisons"]):
        st = c.get("status")
        if st == "analyzed":
            if c.get("comparison_id") not in done_ids:
                errs.append(f"comparisons[{i}] analyzed comparison_id {c.get('comparison_id')!r} is not a completed comparison in the context")
            if not isinstance(c.get("finding"), str) or not c["finding"].strip():
                errs.append(f"comparisons[{i}].finding is missing")
        elif st == "proposed":
            if c.get("comparison_id") is not None:
                errs.append(f"comparisons[{i}] proposed comparison_id must be null")
            if not _strings(c.get("arms")) or len(c["arms"]) < 2:
                errs.append(f"comparisons[{i}].arms must list at least two arms")
            if not isinstance(c.get("decision_rule"), str) or not c["decision_rule"].strip():
                errs.append(f"comparisons[{i}].decision_rule is missing")
        else:
            errs.append(f"comparisons[{i}].status must be 'analyzed' or 'proposed'")
        for k in ("varied", "held_fixed"):
            if not _strings(c.get(k)):
                errs.append(f"comparisons[{i}].{k} must be a list of strings")
        texts += [str(c.get(k) or "") for k in TEXT_KEYS]
        texts += [x for k in ("arms", "varied", "held_fixed") for x in (c.get(k) or []) if isinstance(x, str)]
    dropped = [e.get("source_id") for e in obj["evidence_refs"] if e.get("source_id") not in ids]
    for i, e in enumerate(obj["evidence_refs"]):
        if e.get("source_id") not in ids:
            continue            # block 5d-close: dropped in merge (never cited), counted; not a reason to reject
        texts.append(str(e.get("detail") or ""))
    # D19: a rationale that refers to a dropped evidence id is rejected
    for d in dropped:
        if d and str(d) in obj["rationale"]:
            errs.append(f"rationale refers to {d!r}, an evidence id that is not in the context")
    bad = sorted({n for t in texts for n in _numbers(_strip_per_100(_strip_ad_words(t, ids), ctx))
                  if not _num_ok(n, allowed)})
    if bad:
        errs.append(f"numbers not in the context, the request or the derived list: "
                    f"{[int(x) if x.is_integer() else x for x in bad][:8]}")
    # D19: I12 claim check and I13 required test, here so that a live retry can fix them
    errs += claim_errors(texts_of(obj), facts(ctx))
    mt = missing_test_error(ctx["request"]["question"], obj["comparisons"])
    if mt:
        errs.append(mt)
    return errs


def merge(row: dict, obj: dict, ctx: dict) -> dict:
    """The accepted reply into the row. Decision cells are untouched; test costs and analyzed arms come from code."""
    out = dict(row)
    arms_by = {c["comparison_id"]: [a["arm_id"] for a in c["arms"]] for c in ctx["completed_comparisons"]}
    feas = ctx.get("test_feasibility")
    cmps, priced = [], False
    for c in obj["comparisons"]:
        c = {k: v for k, v in c.items() if k not in COST_KEYS}
        if c["status"] == "analyzed":
            c = {"status": "analyzed", "comparison_id": c["comparison_id"], "arms": arms_by[c["comparison_id"]],
                 "varied": c["varied"], "held_fixed": c["held_fixed"], "finding": c["finding"]}
        else:
            c = {"status": "proposed", "comparison_id": None, "arms": c["arms"], "varied": c["varied"],
                 "held_fixed": c["held_fixed"], "decision_rule": c["decision_rule"]}
            if feas and not priced:
                c.update(estimated_cost_usd=feas["estimated_cost_usd"],
                         available_for_test_usd=feas["available_for_test_usd"], fits_budget=feas["fits_budget"])
                priced = True
        cmps.append(c)
    crs = []
    for cr in obj["creative_recommendations"]:
        x = {"ad_variant_id": cr.get("ad_variant_id"), "element": cr["element"], "proposed_change": cr["proposed_change"]}
        for k in ("reference", "reason", "source_id"):
            if cr.get(k):
                x[k] = cr[k]
        crs.append(x)
    refs = json.loads(row["evidence_refs_json"])
    seen = {r["source_id"] for r in refs}
    known = _ids(ctx)
    for e in obj["evidence_refs"]:
        if e.get("source_id") not in known:
            continue                    # an id that is not in the evidence is never written
        if e["source_id"] not in seen:
            refs.append({"source_id": e["source_id"], "detail": str(e.get("detail") or "")})
            seen.add(e["source_id"])
    for c in cmps:
        if c["status"] == "analyzed" and c["comparison_id"] not in seen:
            refs.append({"source_id": c["comparison_id"], "detail": "completed comparison analyzed in comparisons_json"})
            seen.add(c["comparison_id"])
    for cr in crs:
        if cr.get("source_id") and cr["source_id"] not in seen:
            refs.append({"source_id": cr["source_id"], "detail": f"source of the {cr['element']} recommendation"})
            seen.add(cr["source_id"])
    rationale = obj["rationale"].strip()
    if FLAG_ABOVE_HISTORY in row["rationale"]:
        rationale += f" Review flag: {FLAG_ABOVE_HISTORY}."
    out.update(creative_recommendations_json=_dumps(crs), comparisons_json=_dumps(cmps),
               evidence_refs_json=_dumps(refs), rationale=rationale)
    return out


def _dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def user_prompt(ctx: dict, feedback: str = "", hint: str = "") -> str:
    c = compact(ctx)
    seen = set(_numbers(_dumps(c)))
    # D19/D17: the prompt lists only derived values that are not already numbers of the context (all of them stay
    # allowed by the check); this keeps the prompt near the D17 size
    d = [[x["id"], x["name"], x["formula"], x["value"]] for x in derived_values(ctx) if float(x["value"]) not in seen]
    p = (f"Prompt version: {PROMPT_VERSION}\nContext JSON:\n{_dumps(c)}\n"
         f"Derived list [id, name, formula, value]:\n{_dumps(d)}")
    if hint:                         # block 5d-final step 8: a case-specific instruction for a case that failed
        p += f"\nCase note: {hint}"
    if feedback:
        p += f"\nYour previous answer was rejected for these reasons; answer again with every reason fixed:\n{feedback}"
    return p


def context_hash(ctx: dict) -> str:
    return hashlib.sha256(_dumps(ctx).encode("utf-8")).hexdigest()


@dataclass
class PlanResult:
    case_id: str
    row: dict
    status: str                       # "ok" | "fallback" | "call_failed" (3 provider errors) | "stopped" (cap or key)
    attempts: list = field(default_factory=list)   # [{"reasons": [...], "cache_hit": bool, "error": str}]
    live_calls: int = 0


@dataclass
class Planner:
    provider: object
    model: str
    max_tokens: int = MAX_TOKENS
    max_attempts: int = MAX_ATTEMPTS
    sleep: object = None               # callable(seconds); waits before retrying after a provider error

    def plan(self, row: dict, ctx: dict, hint: str = "") -> PlanResult:
        cid = ctx["request"]["case_id"]
        before = getattr(self.provider, "live_calls", 0)
        attempts, feedback = [], ""
        for k in range(self.max_attempts):
            rec = {"reasons": [], "cache_hit": False, "error": "", "finish_reason": "", "input_tokens": 0,
                   "output_tokens": 0, "parsed": False}
            try:
                res = self.provider.complete(SYSTEM, user_prompt(ctx, feedback, hint), model=self.model, temperature=0,
                                             max_tokens=self.max_tokens, stage="planner", case_id=cid,
                                             low_reasoning=True)       # D18: reasoning_effort "low" on GPT-OSS
            except Exception as e:  # noqa: BLE001 - provider errors are already redacted
                rec["error"] = redact_org(f"{type(e).__name__}: {e}")       # D16, again here for non-provider errors
                attempts.append(rec)
                if type(e).__name__ in ("CallCapExceeded", "MissingKeyError", "ModelNotConfiguredError"):
                    return PlanResult(cid, row, "stopped", attempts, getattr(self.provider, "live_calls", 0) - before)
                if self.sleep and k + 1 < self.max_attempts:
                    self.sleep(min(60.0, 10.0 * 2 ** k))
                continue
            rec["cache_hit"] = bool(res.usage.cache_hit)
            rec["finish_reason"] = str(getattr(res, "finish_reason", "") or "")
            rec["input_tokens"] = int(getattr(res.usage, "input_tokens", 0) or 0)
            rec["output_tokens"] = int(getattr(res.usage, "output_tokens", 0) or 0)
            m = re.search(r"\{.*\}", res.text or "", re.S)
            try:
                obj = json.loads(m.group(0)) if m else None
            except json.JSONDecodeError:
                obj = None
            rec["parsed"] = obj is not None
            reasons = check_reply(obj, ctx)
            if rec["finish_reason"] == "length" or (
                    obj is None and int(getattr(res.usage, "output_tokens", 0) or 0) >= self.max_tokens):
                # block 5d-close: a reply cut off at the output limit is a failed attempt, never merged
                obj, reasons = None, [f"reply was cut off at the output limit of {self.max_tokens} tokens (finish "
                                      f"reason length); think briefly and return only the JSON object"]
            if any(r.startswith("rationale is ") for r in reasons):
                reasons = reasons + [f"rewrite the rationale in at most {RATIONALE_MAX} characters"]
            rec["reasons"] = reasons
            if obj is not None:
                known = _ids(ctx)
                rec["dropped_refs"] = [e.get("source_id") for e in obj.get("evidence_refs") or []
                                       if isinstance(e, dict) and e.get("source_id") not in known]
            attempts.append(rec)
            if not reasons:
                return PlanResult(cid, merge(row, obj, ctx), "ok", attempts,
                                  getattr(self.provider, "live_calls", 0) - before)
            # the attempt number keeps a retry's prompt different from the last one, so the cache cannot return
            # the same rejected reply again (block 5d-finish: case_03 attempt 3 was a cache hit of attempt 2)
            feedback = f"(attempt {k + 2} of {self.max_attempts})\n" + "\n".join(f"- {r}" for r in reasons)
        if attempts and all(a["error"] for a in attempts) and len(attempts) == self.max_attempts:
            # stop rule: a live call failed 3 times for the same case; no fallback text is written
            return PlanResult(cid, row, "call_failed", attempts, getattr(self.provider, "live_calls", 0) - before)
        if not attempts:
            last = "no attempt"
        else:
            last = attempts[-1]["error"] or "; ".join(attempts[-1]["reasons"][:2])
        fb = dict(row, rationale=f"{row['rationale']} {FALLBACK_NOTE} Last reason: {last[:160]}.")
        return PlanResult(cid, fb, "fallback", attempts, getattr(self.provider, "live_calls", 0) - before)
