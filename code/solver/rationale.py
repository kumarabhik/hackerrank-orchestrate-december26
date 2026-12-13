"""Rationale text for one allocation row (Fix B, DECISIONS_v2 D1).

The flag text comes from flags.FLAG_ABOVE_HISTORY and is appended only when flags.rationale_flags says so.
This module is not yet called by a pipeline that writes output.csv (none exists in this repository).
"""
from __future__ import annotations

from typing import Optional

from .flags import rationale_flags


def build_rationale(ad_id: str, scope_id: str, funded_usd: float, *, efficiency: Optional[float] = None,
                    scope_max_spend=None, historical_spend_usd: Optional[float] = None) -> str:
    """One-sentence rationale for a funded (ad, scope) row, with review flags appended after a semicolon."""
    text = f"Funded ${funded_usd:.0f} to {ad_id} in {scope_id}"
    if efficiency is not None:
        text += f" at {efficiency:.4f} per dollar"
    for flag in rationale_flags(scope_max_spend, funded_usd, historical_spend_usd):
        text += f"; {flag}"
    return text + "."
