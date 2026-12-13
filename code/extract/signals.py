"""Directive signals in a request's question text (S4 pre-filter). The extractor runs only where a signal fires.

Signal kinds (block 4 step 5; DESIGN.md section 4.4 "request interpretation"):
- per_ad_value: a dollar value per unit tied to a named ad ("$22 per qualifying unit for ad_09 and $25 for ad_11")
- extra_gate: a condition beyond the request's secondary limit ("only if ...", "at least 94%", ">= 94",
  "Require at least 9 confirmed outcomes before funding ...")
- test_price: a price for a test or its arms ("$25 of media for each arm", "$24 of media per arm")
- ordering: an instruction on order or preference ("rank", "in order of", "prefer", "prioritise", "fund first")
- named_record: a record named for use ("Use delivery_1963 as the reference extract")
- text_cap, scenario_spend, test_design, other_price: added in block 4c after the detector check found requests
  that state a dated shared cap, a what-if spend, a test, or a price that is not the budget
Patterns were measured on all 537 questions first (docs/checks/directive_signal_probe_<stamp>.txt).
"full-budget alternatives" is not a signal here: its prices live in ad_limits.reason, not in the question text, and
the D2 rules already handle it.
"""
from __future__ import annotations

import re

SIGNALS = {
    "per_ad_value": re.compile(r"\$\d+(?:\.\d+)?[^.;?]{0,60}\bper\b[^.;?]{0,60}\bad_\d+"
                               r"|\bad_\d+[^.;?]{0,60}\$\d+(?:\.\d+)?[^.;?]{0,30}\bper\b", re.I),
    "extra_gate": re.compile(r"\bonly if\b|\bboth\b[^.?]{0,40}\bcheck|\bat least\s+\d+(?:\.\d+)?\s*%|>=\s*\d+"
                             r"|\bno (?:more|less) than\s+\d+(?:\.\d+)?\s*%|\brequire at least\s+\d+\s+confirmed", re.I),
    "test_price": re.compile(r"\$\d+(?:\.\d+)?[^.;?]{0,40}\b(?:test|per arm|each arm|fee|setup)\b"
                             r"|\b(?:test|arm|fee)\b[^.;?]{0,40}\$\d+(?:\.\d+)?", re.I),
    "ordering": re.compile(r"\b(?:rank|ranked|in order of|prefer|prioriti[sz]e|fund first|tie-?break)\b", re.I),
    "named_record": re.compile(r"\b(?:delivery|outcome-report|secondary-report|ad-limit|ab-test|video-segment)_\d+\b", re.I),
    # block 4c (detector check, docs/checks/detector_check_<stamp>.txt): kinds the first detector missed
    "text_cap": re.compile(r"\bcap\b[^.?!]{0,80}\$\d", re.I),
    "scenario_spend": re.compile(r"\bspend\s+\$\d+(?:\.\d+)?\s+on\s+ad_\d+", re.I),
    "test_design": re.compile(r"\b(?:test|tests|testing|experiment|A/B|trial|comparison)\b", re.I),
}
MONEY = re.compile(r"\$\s?(\d+(?:\.\d+)?)")


def signals(question: str, budget=None) -> list:
    """Names of the signal kinds that fire on this question, in a fixed order. With the request's budget given,
    "other_price" fires on any $ amount in the question that is not the budget."""
    q = question or ""
    out = [k for k, rx in SIGNALS.items() if rx.search(q)]
    if budget is not None:
        try:
            b = float(budget)
        except (TypeError, ValueError):
            b = None
        if b is not None and any(abs(float(m) - b) > 1e-9 for m in MONEY.findall(q)):
            out.append("other_price")
    return out


def request_signals(req) -> list:
    return signals(req.get("question", ""), req.get("budget_usd"))
