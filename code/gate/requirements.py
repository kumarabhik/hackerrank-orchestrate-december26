"""Creative requirements stated in a request's question text (rule-based).

Ported from docs/checks/finalise.py (section 1a) so the run entry point does not depend on docs/checks.
Sentences that end in "?" ask for a requirement and do not state one (E15), so they are skipped.
docs/checks/guard_check.py compares this module's output with finalise.py's 20 requirements.
"""
from __future__ import annotations

import re

REQ_PATTERNS = [
    ("placement-approval requirement", re.compile(r"requires the shipped creative to use ([^.?!]+)", re.I)),
    ("must-show / must-contain",
     re.compile(r"\b(?:must|has to|needs to) (?:show|display|contain|include|feature|keep) ([^.?!]+)", re.I)),
    ("explicit on-screen element", re.compile(r"\b(on-screen (?:price|wording|text|qualifier)[^.?!]*|opening frame[^.?!]*)", re.I)),
]
SENT = re.compile(r"[^.?!]+[.?!]?")


def extract_requirements(question: str) -> list:
    """Return [(category, phrase)] in the order they appear."""
    found = []
    for sent in SENT.findall(question or ""):
        if sent.strip().endswith("?"):
            continue
        for cat, pat in REQ_PATTERNS:
            for m in pat.finditer(sent):
                found.append((cat, m.group(1).strip()))
    return found
