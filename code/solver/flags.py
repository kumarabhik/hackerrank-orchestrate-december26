"""Rationale flags for allocations (DECISIONS_v2 D1: NULL scope max_spend = no scope cap, flag only).

FLAG_ABOVE_HISTORY is attached to an allocation that goes into a scope whose max_spend_usd is NULL
when the funded amount exceeds the pooled spend the (ad, scope) pair had on deliveries on or before as_of.
No cap is applied; ad limits and the request budget still bind (see milp.py).
"""
from __future__ import annotations

from typing import Optional

FLAG_ABOVE_HISTORY = "funded above observed historical spend"


def history_ratio(funded_usd: float, historical_spend_usd: Optional[float]) -> Optional[float]:
    """funded / pooled historical spend; None when there is no positive history to compare with."""
    if historical_spend_usd is None or historical_spend_usd <= 0:
        return None
    return funded_usd / historical_spend_usd


def rationale_flags(scope_max_spend, funded_usd: float, historical_spend_usd: Optional[float]) -> list:
    """Flags for one allocation row. Only NULL-cap scopes are checked."""
    if scope_max_spend is not None:
        return []
    ratio = history_ratio(funded_usd, historical_spend_usd)
    return [FLAG_ABOVE_HISTORY] if ratio is not None and ratio > 1.0 else []
