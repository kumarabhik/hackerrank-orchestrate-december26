"""Shared caps stated in a request's question text (E62, DECISIONS_v2 D11).

Every scored request with a shared cap states it in the same two kinds of sentence:
  "The shared cap covers ad_135 and ad_136 together."
  "The shared cap published and effective on 2026-10-05 is $110."   (often after an earlier "... was $133.")
Meaning (block 4d, step 2): the cap covers the named ads together, across every scope of the request (pooled across
scopes). The cap in force is the latest cap sentence with an effective date on or before as_of.
A question that mentions a shared cap without a coverage sentence, or with dated amounts but no ads, raises
AmbiguousCap: the reading is not guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Mapping, Optional

MENTION = re.compile(r"\bshared cap\b", re.I)
COVERS = re.compile(r"\bshared cap covers ((?:ad_\d+(?:,\s*|\s+and\s+))+ad_\d+) together\b", re.I)
DATED = re.compile(r"\bshared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:was|is) \$(\d+(?:\.\d+)?)", re.I)


class AmbiguousCap(ValueError):
    pass


@dataclass(frozen=True)
class SharedCap:
    ads: frozenset
    amount: float
    effective_on: str
    sentence_dates: tuple      # every (date, amount) stated, for the record


def shared_cap(req: Mapping) -> Optional[SharedCap]:
    """The shared cap in force at the request's as_of, or None when the question states no shared cap
    (or every stated cap takes effect after as_of)."""
    q = req.get("question", "") or ""
    if not MENTION.search(q):
        return None
    cov = COVERS.findall(q)
    dated = sorted((d, float(a)) for d, a in DATED.findall(q))
    if len(cov) != 1 or not dated:
        raise AmbiguousCap(f"{req.get('case_id')}: shared cap mentioned but coverage sentences={len(cov)}, "
                           f"dated amounts={len(dated)}; reading not guessed")
    ads = frozenset(re.findall(r"ad_\d+", cov[0]))
    in_force = [x for x in dated if x[0] <= req["as_of"]]
    if not in_force:
        return None
    d, amt = in_force[-1]
    return SharedCap(ads=ads, amount=amt, effective_on=d, sentence_dates=tuple(dated))
