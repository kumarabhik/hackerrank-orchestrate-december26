"""Run guard for the final run (Fix C): refuse to run while the creative gate cannot judge text.

If GROQ_API_KEY is not set and any request states a text or mixed creative requirement, the gate would mark every
such (request, ad) pair unknown and exclude it by rule. The guard stops the run before any output is written.
The check is per requirement: a text or mixed requirement in a request with at least one candidate ad is a
text or mixed pair, so the guard is the same as, or stricter than, a per-pair check.
"""
from __future__ import annotations

from collections import Counter
from typing import Iterable, Mapping, Optional

from .creative import classify_requirement
from .requirements import extract_requirements

EXIT_GATE_NOT_READY = 2


class GateNotReady(RuntimeError):
    pass


def text_or_mixed_requirements(requests: Iterable[Mapping]) -> list:
    """[(case_id, type, phrase)] for every text or mixed requirement in the requests' question text."""
    out = []
    for r in requests:
        for _, phrase in extract_requirements(r.get("question", "")):
            t, _ = classify_requirement(phrase)
            if t in ("text", "mixed"):
                out.append((r["case_id"], t, phrase))
    return out


def check_gate_ready(requests: Iterable[Mapping], env: Optional[Mapping] = None, dotenv_path=None,
                     saved_verdicts: Optional[Mapping] = None) -> dict:
    """Return a summary when the run may go ahead; raise GateNotReady otherwise. The key value is never read out.
    With env=None the key is looked up in the process environment, then in the .env file (dotenv_path, default
    the repo-root .env). With an explicit env mapping (tests) only that mapping is used.
    saved_verdicts ({(case_id, ad_id): verdict} from a live gate run, D3): when they cover every request with a
    text or mixed requirement, the run needs no key, because the gate's judgements already exist."""
    if env is None:
        from providers import EnvConfig, default_config
        cfg = default_config() if dotenv_path is None else EnvConfig(dotenv_path=dotenv_path)
        has_key = cfg.is_set("GROQ_API_KEY")
    else:
        has_key = bool(str(env.get("GROQ_API_KEY", "")).strip())
    tm = text_or_mixed_requirements(requests)
    covered = {c for c, _ in (saved_verdicts or {})}
    saved_ok = bool(saved_verdicts) and all(c in covered for c, _, _ in tm)
    summary = {"groq_key_set": has_key, "text_or_mixed_requirements": len(tm),
               "requests_affected": len({c for c, _, _ in tm}), "by_type": dict(Counter(t for _, t, _ in tm)),
               "saved_verdicts_cover_all": saved_ok}
    if tm and not has_key and not saved_ok:
        raise GateNotReady(
            f"STOPPED: GROQ_API_KEY is not set, and {summary['requests_affected']} requests have "
            f"{summary['text_or_mixed_requirements']} text or mixed creative requirements "
            f"({summary['by_type']}). Without the key the creative gate marks those ads unknown and excludes them by "
            f"rule, so the plans would be wrong. No output was written. Set GROQ_API_KEY in the environment or in .env "
            f"at the repository root and run again.")
    return summary
