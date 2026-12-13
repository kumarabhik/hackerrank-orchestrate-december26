"""Replay of cached planner replies (block 5d-final, D19): rebuild every prompt a traced run sent and read the raw
reply from the disk cache, with no live call (provider live_call_cap 0). Used to apply a new rule to all completed
cases without new calls.

The traced run used prompt planner-v3 (frozen here as SYSTEM_V3 and user_prompt_v3) and max_tokens 1500 with D18
reasoning_effort "low". Attempt k's prompt = the v3 prompt plus the feedback built from attempt k-1's stored reasons.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from evidence import Dataset, candidates
from solver.allocate import plan_request

from .context import build_context, compact

ROOT = Path(__file__).resolve().parents[2]
PROMPT_VERSION_V3 = "planner-v3"
MAX_TOKENS_V3 = 1500

SYSTEM_V3 = (
    "Write the explanation parts of a campaign budget plan. fixed_plan is final: never change amounts. Use only "
    "the context JSON. Reply with one JSON object only:\n"
    '{"creative_recommendations":[{"ad_variant_id","element","proposed_change","reference","reason","source_id"}],'
    '"comparisons":[...],"evidence_refs":[{"source_id","detail"}],"rationale":"..."}\n'
    "creative_recommendations: only if the question asks for a creative edit, new creative or creative test; "
    "ad_variant_id from the context or null for a new creative; reference = a start\u2013end window from "
    "video_segments, an exact copy line or an image detail; source_id = its segment or ad id.\n"
    "comparisons: completed test {status:'analyzed',comparison_id,varied,held_fixed,finding}, where comparison_id is "
    "an id listed in completed_tests (no completed_tests: no analyzed entry); the finding gives both arms' primary "
    "and secondary results, which meet the limit, what is pending, whether the plan changes; credit one element only "
    "if isolated. Future test, only if asked or needed: {status:'proposed',comparison_id:null,arms,varied,held_fixed,"
    "decision_rule}. No comparison needed: []. Lists hold short strings. Language: check copy and audience language. "
    "Peers: ideas only.\n"
    "rationale: at most 300 characters: fit to goal, budget and secondary limit; what would change the plan.\n"
    "Every number you write must be in the context or question. Never invent ids, dates, prices or results, or "
    "write test costs."
)


def _dumps(x) -> str:
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def user_prompt_v3(ctx: dict, feedback: str = "") -> str:
    p = f"Prompt version: {PROMPT_VERSION_V3}\nContext JSON:\n{_dumps(compact(ctx))}"
    if feedback:
        p += f"\nYour previous answer was rejected for these reasons; answer again with every reason fixed:\n{feedback}"
    return p


def feedback_for(k: int, reasons: list, max_attempts: int = 3) -> str:
    return f"(attempt {k + 2} of {max_attempts})\n" + "\n".join(f"- {r}" for r in reasons)


_DS: Optional[Dataset] = None


def case_context(cid: str, directives=None):
    """(req, candidates, plan, ctx) for a sample case, built as the traced run built it (no gate verdicts)."""
    global _DS
    _DS = _DS or Dataset()
    req = next(r for r in _DS.requests("sample_marketing_requests.csv") if r["case_id"] == cid)
    t = candidates(_DS, req)
    plan = plan_request(req, t, verdicts={})
    return req, t, plan, build_context(_DS, req, t, plan, directives=directives, verdicts={})


def s4_directives(req, provider, model):
    from extract import DirectiveExtractor
    d = DirectiveExtractor(provider=provider, model=model, sleep=lambda s: None).extract(req)
    return d.directives if d.status == "ok" else None


def cached_attempts(trace: dict, provider=None, model: Optional[str] = None, *, system: Optional[str] = None,
                    prompt_fn=None, max_tokens: Optional[int] = None):
    """[(raw reply text or None on a cache miss, cache_hit)] for each attempt stored in the trace. Defaults rebuild
    the planner-v3 prompts; pass system, prompt_fn and max_tokens to replay a run made with another version."""
    from providers import GroqProvider, default_config
    cfg = default_config()
    model = model or (cfg.groq_model("text") or "").strip()
    provider = provider or GroqProvider(live_call_cap=0, max_attempts=1, env_config=cfg)
    system, prompt_fn = system or SYSTEM_V3, prompt_fn or user_prompt_v3
    max_tokens = max_tokens or MAX_TOKENS_V3
    req, t, plan, _ = case_context(trace["case_id"])
    ctx = case_context(trace["case_id"], s4_directives(req, provider, model))[3]
    out, feedback = [], ""
    for k, a in enumerate(trace["attempts"]):
        try:
            r = provider.complete(system, prompt_fn(ctx, feedback), model=model, temperature=0,
                                  max_tokens=max_tokens, stage="planner_replay", case_id=trace["case_id"],
                                  low_reasoning=True)
            out.append((r.text, bool(r.usage.cache_hit)))
        except Exception:  # noqa: BLE001 - a cache miss with cap 0 raises CallCapExceeded; nothing is sent
            out.append((None, False))
        if not a.get("error"):                 # the real loop leaves the feedback unchanged after a provider error
            feedback = feedback_for(k, a.get("reasons") or [])
    return out
