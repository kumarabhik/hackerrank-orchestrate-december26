"""Directive extractor (S4, DESIGN.md section 4.4): typed directives from the question text, by the text model.

Rules (block 4 step 5):
- Runs only when the question fires a directive signal (extract/signals.py); other requests get an empty result
  and no call.
- One call per request to the configured Groq text model (GROQ_TEXT_MODEL) through code/providers/, temperature 0,
  asking for one JSON object with the fixed schema below.
- Value rule (block 5b, E61; replaces the block 4 verbatim-quote rule): every value of an item (ad id, amount,
  date, record id, threshold) must appear in the question as a whole token, and all of an item's values in one
  sentence. The code locates that sentence and stores it as the item's `quote`; the model's quote is kept as
  `model_quote` (evidence, not a gate). An item with no value (ordering, a plain condition) keeps the verbatim
  quote rule, because its quote is its only content. An item that breaks the rule is dropped and counted in
  `rejected`; the case keeps its other items.
- Cache: the provider caches each call on disk by a hash of (provider, model, temperature, max_tokens, prompt) and
  checks the cache before any call, so a re-run costs no calls.
- Retries: a failed call is retried at most 3 times (4 attempts) with backoff; then the case is recorded as
  failed, with the error type, and its directives stay empty. A failed case is never patched by hand or by rules.
  A reply that is not valid JSON fails the case at once (a retry would return the same cached reply).
- The live-call budget is enforced by the provider (live_call_cap); a refused call fails the case with reason "cap".
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from .signals import request_signals, signals

PROMPT_VERSION = "extract-v3"
MAX_RETRIES = 3
SCHEMA_FIELDS = ("per_ad_values", "effective_date", "gates", "test_prices", "ordering", "named_records",
                 "caps", "scenario_spends", "test_deadlines")
VALUE_KEYS = {
    "per_ad_values": ("ad_id", "value_usd"),
    "effective_date": ("date",),
    "gates": ("value",),
    "test_prices": ("amount_usd_per_arm",),
    "ordering": (),
    "named_records": ("record_id",),
    "caps": ("amount_usd", "effective_date"),
    "scenario_spends": ("ad_id", "amount_usd"),
    "test_deadlines": ("date_text",),
}
AD_ID = re.compile(r"^ad_\d+$")

# Block 4c (E56): the v1 schema showed "ad_N" as the ad id, which the model copied, and it did not say where a test
# price goes, so "$25 of media for each arm" was filed under per_ad_values. The v2 prompt has no placeholder ids,
# marks its example as an example with values that cannot be confused with real ones, and gives test prices their
# own field with one amount per arm.
SYSTEM = (
    "You extract directives from a marketing request. Read only the request text. Answer with one JSON object and "
    "nothing else, with exactly these keys:\n"
    "  per_ad_values: list of {ad_id, value_usd, basis, quote}. ONLY a dollar value stated for a named ad, such as a "
    "contribution per qualifying unit. ad_id must be an ad id written in the request text (the form ad_ followed by "
    "digits), copied exactly. Never put a test or experiment price here.\n"
    "  effective_date: {date, quote} or null. A date written in the text from which terms apply, as YYYY-MM-DD.\n"
    "  gates: list of {kind, metric, operator, value, quote}. A condition beyond the request's limit. kind is "
    "min_rate, max_rate, min_outcomes or condition; operator is >=, <=, >, < or null; value is the number as written "
    "or null.\n"
    "  test_prices: list of {amount_usd_per_arm, quote}. A price for a test, an experiment or each of its arms. Give "
    "the amount for ONE arm, written exactly as in the text.\n"
    "  ordering: list of {instruction, quote}. An instruction about order or priority.\n"
    "  named_records: list of {record_id, role, quote}. A record id written in the text and how to use it.\n"
    "  caps: list of {amount_usd, effective_date, quote}. A spending cap stated in the text with the date it takes "
    "effect, one item per sentence (for example a shared cap that was one amount and is now another).\n"
    "  scenario_spends: list of {ad_id, amount_usd, outcomes, quote}. A hypothetical or worked spend stated for a "
    "named ad ('spend $X on ad_ for N orders'). ad_id must be written in the text.\n"
    "  test_deadlines: list of {date_text, quote}. A date by which a test result must be reported, as written.\n"
    "Rules: every quote is copied character for character from the request text and contains the values of its item. "
    "Numbers are written exactly as in the text, without the $ sign. Use [] or null when the text states nothing. Do "
    "not infer values that are not written in the text.\n"
    "EXAMPLE ONLY (made-up text, not the request): for the text 'Each arm of the trial costs $99. Pay $7 per unit "
    "for ad_000 only.' the answer is {\"per_ad_values\": [{\"ad_id\": \"ad_000\", \"value_usd\": \"7\", "
    "\"basis\": \"per unit\", \"quote\": \"Pay $7 per unit for ad_000\"}], \"effective_date\": null, \"gates\": [], "
    "\"test_prices\": [{\"amount_usd_per_arm\": \"99\", \"quote\": \"Each arm of the trial costs $99\"}], "
    "\"ordering\": [], \"named_records\": [], \"caps\": [], \"scenario_spends\": [], \"test_deadlines\": []}"
)


def build_user_prompt(req: dict) -> str:
    return f"Prompt version: {PROMPT_VERSION}\nRequest text:\n{req['question']}"


def empty() -> dict:
    return {"per_ad_values": [], "effective_date": None, "gates": [], "test_prices": [], "ordering": [],
            "named_records": [], "caps": [], "scenario_spends": [], "test_deadlines": []}


def _value_in(value, quote: str) -> bool:
    s = str(value).strip()
    if not s:
        return False
    return s in quote or s.lstrip("$") in quote


SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def sentences(question: str) -> list:
    """The question split into sentences (a '.', '!' or '?' followed by whitespace ends a sentence)."""
    return [s for s in SENTENCE_END.split(question.strip()) if s]


def _value_rx(value) -> Optional[re.Pattern]:
    """A value matches as a whole token: '25' matches '$25.' and '$25 for' but not '250' or '1.25'."""
    s = str(value).strip().lstrip("$")
    if not s:
        return None
    return re.compile(rf"(?<![\w.]){re.escape(s)}(?![\w]|\.\d)")


def _words(s: str) -> set:
    return set(re.findall(r"[a-z0-9_]+", s.lower()))


def locate(values: list, question: str, model_quote: str = "") -> Optional[str]:
    """The sentence of the question that holds every value (E61, block 5b). The code finds it; the model's quote is
    used only to break a tie between several such sentences (most shared words, then the first)."""
    rxs = [_value_rx(v) for v in values]
    if any(r is None for r in rxs):
        return None
    hits = [s for s in sentences(question) if all(r.search(s) for r in rxs)]
    if not hits:
        return None
    mq = _words(model_quote)
    return max(hits, key=lambda s: (len(_words(s) & mq), -hits.index(s)))


def check_item(item: dict, keys: tuple, question: str, field_name: str = "") -> Optional[str]:
    """None when the item passes; else the reason it is rejected (block 5b, E61).

    Items with values: every value (and the ad id, for per-ad items) must appear in the question as a whole token,
    and all of them in one sentence. The code locates that sentence and stores it as `quote`; the model's own quote
    is kept as `model_quote` with `model_quote_verbatim` (evidence, not a gate).
    Items with no value (ordering, a plain condition gate): the quote is the only content, so it must be verbatim."""
    if not isinstance(item, dict):
        return "item is not an object"
    mq = str(item.get("quote") or "")
    values = []
    if field_name in ("per_ad_values", "scenario_spends"):
        ad = str(item.get("ad_id") or "").strip()
        if not AD_ID.match(ad):
            return f"ad_id {ad!r} is not an ad id (placeholder or malformed)"
        if not re.search(rf"\b{re.escape(ad)}\b", question):
            return f"ad_id {ad!r} does not appear in the question text"
        values.append(ad)
    for k in keys:
        v = item.get(k)
        if v is None and k == "value":
            continue            # a gate without a number (a plain condition) has value null
        if v is None or str(v).strip() == "":
            return f"value of {k!r} is missing"
        rx = _value_rx(v)
        if rx is None or not rx.search(question):
            return f"value of {k!r} is not in the question"
        values.append(v)
    if not values:
        if not mq or mq not in question:
            return "quote is not verbatim in the question (item has no value to locate)"
        item["model_quote"], item["model_quote_verbatim"] = mq, True
        return None
    sent = locate(values, question, mq)
    if sent is None:
        return "the item's values are not together in one sentence of the question"
    item["model_quote"], item["model_quote_verbatim"] = mq, bool(mq) and mq in question
    item["quote"] = sent
    return None


def validate(reply_text: str, question: str):
    """Return (directives, rejected[list of (field, reason)], error or None)."""
    m = re.search(r"\{.*\}", reply_text or "", re.S)
    try:
        obj = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        obj = None
    if not isinstance(obj, dict):
        return empty(), [], "reply is not a JSON object"
    out, rejected = empty(), []
    for fld in SCHEMA_FIELDS:
        v = obj.get(fld)
        if fld == "effective_date":
            if v is None:
                continue
            why = check_item(v, VALUE_KEYS[fld], question)
            if why:
                rejected.append((fld, why))
            else:
                out[fld] = v
            continue
        if not isinstance(v, list):
            if v not in (None, []):
                rejected.append((fld, "field is not a list"))
            continue
        for item in v:
            why = check_item(item, VALUE_KEYS[fld], question, fld)
            if why:
                rejected.append((fld, why))
            else:
                out[fld].append(item)
    return out, rejected, None


@dataclass
class CaseResult:
    case_id: str
    signals: list
    directives: dict
    status: str                        # "no_signal" | "ok" | "failed"
    rejected: list = field(default_factory=list)
    error: str = ""
    attempts: int = 0
    live_calls: int = 0
    cache_hit: bool = False


@dataclass
class DirectiveExtractor:
    provider: object
    model: str
    max_tokens: int = 2000
    sleep: Callable[[float], None] = time.sleep
    results: list = field(default_factory=list)

    def extract(self, req: dict) -> CaseResult:
        sig = request_signals(req)
        if not sig:
            r = CaseResult(req["case_id"], [], empty(), "no_signal")
            self.results.append(r)
            return r
        before = getattr(self.provider, "live_calls", 0)
        err, attempts, res = "", 0, None
        for attempt in range(1, MAX_RETRIES + 2):
            attempts = attempt
            try:
                res = self.provider.complete(SYSTEM, build_user_prompt(req), model=self.model, temperature=0,
                                             max_tokens=self.max_tokens, stage="directive_extract",
                                             case_id=req["case_id"])
                err = ""
                break
            except Exception as e:  # noqa: BLE001 - provider errors are already redacted
                err = f"{type(e).__name__}: {e}"
                if type(e).__name__ in ("CallCapExceeded", "MissingKeyError", "ModelNotConfiguredError"):
                    break               # not retryable: the budget, the key or the model name
                if attempt <= MAX_RETRIES:
                    self.sleep(min(30.0, 2 ** (attempt - 1)))
        live = getattr(self.provider, "live_calls", 0) - before
        if res is None:
            r = CaseResult(req["case_id"], sig, empty(), "failed", error=err, attempts=attempts, live_calls=live)
        else:
            d, rej, perr = validate(res.text, req["question"])
            r = CaseResult(req["case_id"], sig, d, "failed" if perr else "ok", rejected=rej, error=perr or "",
                           attempts=attempts, live_calls=live, cache_hit=bool(res.usage.cache_hit))
        self.results.append(r)
        return r

    def summary(self) -> dict:
        rs = self.results
        return {"requests": len(rs), "with_signal": sum(1 for r in rs if r.status != "no_signal"),
                "ok": sum(1 for r in rs if r.status == "ok"), "failed": [r.case_id for r in rs if r.status == "failed"],
                "live_calls": sum(r.live_calls for r in rs), "cache_hits": sum(1 for r in rs if r.cache_hit),
                "rejected_values": sum(len(r.rejected) for r in rs)}
