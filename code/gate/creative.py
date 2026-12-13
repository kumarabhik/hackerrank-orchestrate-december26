"""Creative gate v2 (DECISIONS_v2 D3, Fix 2): text judgments by an LLM, not keyword matching.

Rules
- visual-only requirement -> "unknown"; never sent to a model.
- text requirement -> the configured Groq text model returns pass | fail | unknown plus a verbatim quote
  from ad_copy or cta. Temperature 0.
- mixed requirement -> the text part may give fail or unknown, never pass (the visual part is unverified).
- A pass/fail whose quote is not a verbatim substring of ad_copy or cta is rejected and becomes "unknown".
- Keyword coverage is returned for ordering / pre-filtering only. It never produces a verdict.
- Gate: fail -> excluded; unknown -> excluded and listed for review; pass -> eligible.
- At most `max_calls` live calls (default 40) per gate object; the provider caches on disk by prompt hash.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Optional

VERDICTS = ("pass", "fail", "unknown")
PROMPT_VERSION = "gate-v2.1"
SKIP_NO_KEY = "gate skipped: no GROQ_API_KEY"
MAX_LIVE_CALLS = 40

TEXT_HEADS = {"wording", "copy", "message", "caption", "headline", "line", "sentence", "text", "cta"}
VISUAL_HEADS = {"visual", "image", "close", "video", "footage", "shot", "frame", "scene", "storefront", "creative",
                "explainer", "artwork", "screen", "still", "view", "unboxing"}
STOP = {"the", "a", "an", "and", "or", "of", "to", "with", "use", "its", "for", "in", "on", "that", "up", "focused",
        "based"}

SYSTEM = (
    "You check whether an ad's TEXT satisfies a creative requirement. You see only the ad copy and the call to "
    "action; you cannot see images or video. Answer with one JSON object and nothing else: "
    '{"verdict": "pass" | "fail" | "unknown", "quote": "<exact words copied from the ad copy or CTA>"}. '
    "pass = the text clearly satisfies the requirement. fail = the text clearly contradicts it or is about something "
    "else. unknown = the text alone cannot decide. For pass or fail the quote must be copied character for character "
    "from the ad copy or CTA. For unknown the quote may be empty."
)


def _stem(w: str) -> str:
    for suf in ("ing", "es", "ed", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def _toks(t: Optional[str]) -> set:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", (t or "").lower())}


def classify_requirement(phrase: str):
    """Return ("text" | "visual" | "mixed", key terms). Lexical heads decide the type only."""
    t = _toks(phrase)
    has_t = bool({_stem(w) for w in TEXT_HEADS} & t)
    has_v = bool({_stem(w) for w in VISUAL_HEADS} & t)
    key = t - {_stem(w) for w in TEXT_HEADS | VISUAL_HEADS | STOP}
    return ("mixed" if has_t and has_v else "text" if has_t else "visual"), key


def keyword_coverage(phrase: str, ad_copy: Optional[str], cta: Optional[str]) -> float:
    """Share of key terms present in copy+cta. ORDERING / PRE-FILTER ONLY; never a verdict."""
    _, key = classify_requirement(phrase)
    if not key:
        return 0.0
    return len(key & _toks((ad_copy or "") + " " + (cta or ""))) / len(key)


def build_user_prompt(requirement: str, req_type: str, ad_copy: Optional[str], cta: Optional[str]) -> str:
    part = ("the WORDING part of this requirement (ignore any visual part)" if req_type == "mixed"
            else "this requirement")
    return (f"Prompt version: {PROMPT_VERSION}\nJudge {part}.\nRequirement: {requirement}\n"
            f"Ad copy: {ad_copy or ''}\nCTA: {cta or ''}")


@dataclass
class Judgment:
    verdict: str
    quote: str = ""
    raw_verdict: Optional[str] = None
    rejected: bool = False          # model verdict discarded (bad JSON or quote not verbatim)
    capped: bool = False            # mixed requirement: a model "pass" capped to unknown
    reason: str = ""
    live_call: bool = False
    cache_hit: bool = False


def validate(raw_text: str, req_type: str, ad_copy: Optional[str], cta: Optional[str]) -> Judgment:
    """Parse the model reply and apply the quote and mixed-requirement rules."""
    m = re.search(r"\{.*\}", raw_text or "", re.S)
    try:
        obj = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        obj = None
    if not isinstance(obj, dict) or str(obj.get("verdict", "")).strip().lower() not in VERDICTS:
        return Judgment("unknown", rejected=True, reason="reply is not a JSON object with a valid verdict")
    v = str(obj["verdict"]).strip().lower()
    quote = str(obj.get("quote") or "").strip()
    if v in ("pass", "fail"):
        if not quote or not (quote in (ad_copy or "") or quote in (cta or "")):
            return Judgment("unknown", quote=quote, raw_verdict=v, rejected=True,
                            reason="quote is not a verbatim substring of ad_copy or cta")
    if req_type == "mixed" and v == "pass":
        return Judgment("unknown", quote=quote, raw_verdict=v, capped=True,
                        reason="mixed requirement: wording supported, visual part unverified")
    return Judgment(v, quote=quote, raw_verdict=v, reason="model verdict with verified quote" if quote else "model verdict")


@dataclass
class CreativeGate:
    provider: object = None            # a providers.Provider, or None when no key / no model
    model: Optional[str] = None
    max_calls: int = MAX_LIVE_CALLS
    max_tokens: int = 1000             # block 5c: the text model reasons before answering (D9: checks needed 256), so 120 risks a cut-off reply
    skip_reason: str = ""
    calls: int = 0                     # live calls made through this gate (cache hits are not live calls)
    rejections: int = 0                # all model replies discarded (bad JSON or non-verbatim quote)
    quote_rejections: int = 0          # replies discarded because the quote is not verbatim in ad_copy or cta
    cache_hits: int = 0
    cap_refusals: int = 0
    log: list = field(default_factory=list)

    @classmethod
    def from_environment(cls, models_path=None, max_calls: int = MAX_LIVE_CALLS, env_config=None, **provider_kw):
        """Build a Groq-backed gate, or a gate that judges nothing and says why. No call is made here.
        The key is looked up in the process environment, then in the repo-root .env (providers.envconfig)."""
        from providers import GroqProvider, default_config  # code/ must be on sys.path; Groq only (D6)
        cfg_env = env_config if env_config is not None else default_config()
        if not cfg_env.is_set("GROQ_API_KEY"):
            return cls(skip_reason=SKIP_NO_KEY, max_calls=max_calls)
        kw = {"models_path": models_path} if models_path else {}
        prov = GroqProvider(live_call_cap=max_calls, env_config=cfg_env, **kw, **provider_kw)
        model = prov.model_for("text")      # GROQ_TEXT_MODEL from env/.env, else a non-placeholder models.json entry
        if not model:
            return cls(skip_reason="gate skipped: no Groq text model (set GROQ_TEXT_MODEL)", max_calls=max_calls)
        return cls(provider=prov, model=model, max_calls=max_calls)

    @property
    def skipped(self) -> bool:
        return self.provider is None

    def judge(self, requirement: str, ad: dict, *, case_id: str = "") -> Judgment:
        req_type, _ = classify_requirement(requirement)
        if req_type == "visual":
            return Judgment("unknown", reason="visual-only requirement; not judged (no vision model)")
        if self.provider is None:
            return Judgment("unknown", reason=self.skip_reason or SKIP_NO_KEY)
        # The provider serves cache hits before it checks its live-call cap, so cached answers stay available after
        # the cap is reached. When the provider has no cap of its own (an injected test provider), the gate enforces it.
        provider_cap = getattr(self.provider, "live_call_cap", None)
        if provider_cap is None and self.calls >= self.max_calls:
            self.cap_refusals += 1
            return Judgment("unknown", reason=f"gate call cap {self.max_calls} reached")
        before = getattr(self.provider, "live_calls", 0)
        try:
            res = self.provider.complete(SYSTEM, build_user_prompt(requirement, req_type, ad.get("ad_copy"), ad.get("cta")),
                                         model=self.model, temperature=0, max_tokens=self.max_tokens,
                                         stage="creative_gate", case_id=case_id)
        except Exception as e:  # noqa: BLE001 - provider errors are already redacted
            self.calls += getattr(self.provider, "live_calls", 0) - before
            if type(e).__name__ == "CallCapExceeded":
                self.cap_refusals += 1
                return Judgment("unknown", reason=f"gate call cap {self.max_calls} reached")
            return Judgment("unknown", reason=f"provider error: {type(e).__name__}: {e}")
        live = getattr(self.provider, "live_calls", 0) - before
        self.calls += live
        j = validate(res.text, req_type, ad.get("ad_copy"), ad.get("cta"))
        j.live_call, j.cache_hit = live > 0, bool(res.usage.cache_hit)
        self.cache_hits += j.cache_hit
        if j.rejected:
            self.rejections += 1
            if j.reason.startswith("quote is not a verbatim"):
                self.quote_rejections += 1
        return j

    def summary(self) -> dict:
        return {"status": self.skip_reason if self.skipped else "gate ran", "model": self.model,
                "live_calls": self.calls, "cap": self.max_calls, "cache_hits": self.cache_hits,
                "rejections": self.rejections, "quote_rejections": self.quote_rejections,
                "cap_refusals": self.cap_refusals}


def gate_decision(verdict: str) -> str:
    """fail -> excluded; unknown -> excluded_for_review; pass -> eligible."""
    return {"pass": "eligible", "fail": "excluded", "unknown": "excluded_for_review"}[verdict]
