"""Planner (S5): context built by code, explanation text by one model call per case, checked before use."""
from .context import brief_for, build_context, comparisons_for, feasibility, segments_for
from .planner import FALLBACK_NOTE, MAX_ATTEMPTS, PROMPT_VERSION, Planner, PlanResult, check_reply, merge

__all__ = ["brief_for", "build_context", "comparisons_for", "feasibility", "segments_for", "FALLBACK_NOTE",
           "MAX_ATTEMPTS", "PROMPT_VERSION", "Planner", "PlanResult", "check_reply", "merge"]
