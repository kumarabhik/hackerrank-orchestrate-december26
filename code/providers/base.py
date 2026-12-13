"""Provider interface shared by every LLM adapter.

Keys come only from the process environment, or from the .env file at the repository root when the variable is
not set in the environment (code/providers/envconfig.py). A key is never stored, logged, cached or included in an
exception message raised by this package.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import re
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Sequence, Union

from .envconfig import EnvConfig, default_config

PKG_DIR = Path(__file__).resolve().parent
CODE_DIR = PKG_DIR.parent
DEFAULT_MODELS_JSON = PKG_DIR / "models.json"
DEFAULT_CACHE_DIR = CODE_DIR / "cache" / "llm"
DEFAULT_USAGE_LOG = CODE_DIR / "traces" / "usage.jsonl"

MAX_ATTEMPTS = 4
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}
NO_RETRY_STATUS = {400, 401, 403, 404, 413, 422}
RETRY_CLASS_NAMES = {"APIConnectionError", "APITimeoutError", "RateLimitError", "InternalServerError"}

ImageInput = Union[bytes, str, Path]


# --------------------------------------------------------------------------- errors
class ProviderError(RuntimeError):
    """Base error. Messages never contain a key."""


class MissingKeyError(ProviderError):
    def __init__(self, env_var: str):
        super().__init__(f"{env_var} is not set in the process environment or in the .env file at the repository "
                         f"root; set it in one of them and run again (no value is ever shown)")
        self.env_var = env_var


class ModelNotConfiguredError(ProviderError):
    pass


class VisionNotSupportedError(ProviderError):
    pass


class CallCapExceeded(ProviderError):
    pass


class ProviderCallError(ProviderError):
    def __init__(self, message: str, status_code: Optional[int] = None, attempts: int = 1):
        super().__init__(message)
        self.status_code = status_code
        self.attempts = attempts


# --------------------------------------------------------------------------- results
@dataclass
class Usage:
    input_tokens: int
    output_tokens: int
    latency_s: float
    model: str          # the model name the API reported
    cache_hit: bool = False


@dataclass
class CompletionResult:
    text: str
    usage: Usage
    finish_reason: str = ""          # as reported by the API ("stop", "length", ...); "" when unknown (old cache entry)


@dataclass
class ModelListResult:
    names: list
    usage: Usage
    details: list = field(default_factory=list)   # non-secret fields per model (id, owned_by, context_window, ...)


# --------------------------------------------------------------------------- helpers
_KEY_SHAPES = re.compile(r"\b(?:gsk_|sk-)[A-Za-z0-9_\-]{8,}")
# D16 (block 5d-finish): organisation ids in provider error text are replaced before they are logged, stored or printed
_ORG_SHAPES = re.compile(r"\borg[_-](?=[A-Za-z0-9]*\d)[A-Za-z0-9]{10,}")
ORG_REDACTED = "<redacted-org>"


def redact_org(text: str) -> str:
    return _ORG_SHAPES.sub(ORG_REDACTED, str(text))


MAX_RATE_LIMIT_WAITS = 20
MAX_RATE_LIMIT_WAIT_S = 120        # a longer requested wait means a daily limit: give up instead of hanging
_RETRY_IN = re.compile(r"try again in\s+(?:(\d+)h)?\s*(?:(\d+)m)?\s*(?:([\d.]+)s)?", re.I)


def retry_after_s(exc: BaseException, default: float = 60.0) -> float:
    """Seconds the server asks the client to wait after a 429: the retry-after header, else the 'try again in'
    phrase of the message, else `default`."""
    resp = getattr(exc, "response", None)
    headers = getattr(resp, "headers", None) or getattr(exc, "headers", None)
    if headers:
        try:
            v = headers.get("retry-after")
            if v is not None:
                return max(0.0, float(v))
        except (TypeError, ValueError, AttributeError):
            pass
    m = _RETRY_IN.search(str(exc))
    if m and any(m.groups()):
        h, mi, s = (float(x) if x else 0.0 for x in m.groups())
        return h * 3600 + mi * 60 + s
    return default


def estimate_tokens(text: str) -> int:
    """Token estimate shared by the token pacer and the planner's size check: ceil(utf-8 bytes / 3). Calibrated in
    docs/checks/token_calibration_20261213T071423Z.txt: Groq reported 2840 input tokens for 11080 bytes (3.9 bytes
    per token), so this over-estimates by about 30%."""
    return -(-len(str(text).encode("utf-8")) // 3)


class TokenPacer:
    """Rolling one-minute token window. wait(n) blocks until the tokens recorded in the last 60 s plus n fit in
    `tpm` (a request larger than `tpm` alone waits for an empty window). record(n) adds a sent request."""

    def __init__(self, tpm: int, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self.tpm, self.sleep, self.clock, self.window, self.waited = tpm, sleep, clock, [], []

    def _used(self, now):
        self.window = [(t, n) for t, n in self.window if now - t < 60.0]
        return sum(n for _, n in self.window)

    def wait(self, n: int):
        while True:
            now = self.clock()
            used = self._used(now)
            if not self.window or used + n <= self.tpm:
                return
            w = 60.0 - (now - self.window[0][0]) + 0.01
            self.waited.append(round(w, 2))
            self.sleep(w)

    def record(self, n: int):
        self.window.append((self.clock(), n))


def redact(text: str, *secrets: Optional[str]) -> str:
    """Remove any secret value, anything shaped like a Groq/OpenAI key, and organisation ids (D16)."""
    out = str(text)
    for s in secrets:
        if s:
            out = out.replace(s, "[REDACTED]")
    return redact_org(_KEY_SHAPES.sub("[REDACTED]", out))


# D18 (block 5d-close): reasoning_effort is documented by Groq only for GPT-OSS 20B and 120B
GPT_OSS_MODELS = frozenset({"openai/gpt-oss-120b", "openai/gpt-oss-20b"})
REASONING_EFFORT = "low"


def request_extras(model: str, *, low_reasoning: bool, images: bool) -> dict:
    """Extra request parameters. reasoning_effort "low" only for a GPT-OSS text call that asks for it; never for a
    vision call or any other model. The value is a constant, not caller input."""
    if low_reasoning and not images and model in GPT_OSS_MODELS:
        return {"reasoning_effort": REASONING_EFFORT}
    return {}


def _image_bytes(img: ImageInput) -> bytes:
    if isinstance(img, (bytes, bytearray)):
        return bytes(img)
    return Path(img).read_bytes()


def image_mime(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise ProviderError("unsupported image format (expected PNG, JPEG, GIF or WEBP)")


def to_data_url(data: bytes) -> str:
    return f"data:{image_mime(data)};base64,{base64.b64encode(data).decode('ascii')}"


def cache_key(provider: str, model: str, temperature: float, max_tokens: int,
              system: str, user: str, images: Sequence[bytes] = (), extras: Optional[dict] = None) -> str:
    """sha256 over (provider, model, temperature, max_tokens, system, user, image sha256s), plus any extra request
    parameters (D18 reasoning_effort) when there are some; without extras the key is unchanged."""
    payload = {
        "provider": provider,
        "model": model,
        "temperature": float(temperature),
        "max_tokens": int(max_tokens),
        "system": system,
        "user": user,
        "images": [hashlib.sha256(b).hexdigest() for b in images],
    }
    if extras:
        payload["extras"] = dict(sorted(extras.items()))
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def load_models(path: Union[str, Path] = DEFAULT_MODELS_JSON) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


_SECRETISH_FIELD = re.compile(r"key|token|secret|auth|password", re.I)


def _model_fields(m: Any) -> dict:
    """Plain, non-secret fields of one model-list entry (scalars and lists of scalars only)."""
    if hasattr(m, "model_dump"):
        raw = m.model_dump()
    elif isinstance(m, dict):
        raw = dict(m)
    else:
        raw = {k: v for k, v in vars(m).items() if not k.startswith("_")}
    out = {}
    for k, v in raw.items():
        if _SECRETISH_FIELD.search(str(k)) and k not in ("max_completion_tokens", "max_tokens", "max_output_tokens"):
            continue
        if isinstance(v, (str, int, float, bool)) or v is None:
            out[k] = v
        elif isinstance(v, (list, tuple)) and all(isinstance(x, (str, int, float, bool)) for x in v):
            out[k] = list(v)
        elif isinstance(v, dict):
            out[k] = {a: b for a, b in v.items() if isinstance(b, (str, int, float, bool)) or b is None}
    return out


# --------------------------------------------------------------------------- cache and usage log
class DiskCache:
    """One JSON file per key. Stores response text and the usage reported on the original call."""

    def __init__(self, directory: Union[str, Path] = DEFAULT_CACHE_DIR):
        self.dir = Path(directory)

    def _path(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def get(self, key: str) -> Optional[dict]:
        p = self._path(key)
        if not p.exists():
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def put(self, key: str, record: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self._path(key).with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(record, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self._path(key))


class UsageLog:
    """Appends one JSON line per call. Never receives prompt or response text.
    status: "ok" (live call answered), "failed" (live call sent, no usable response; error_code holds the HTTP
    status or the exception class), "cache_hit" (answered from the disk cache; not a live call)."""

    FIELDS = ("timestamp", "provider", "model", "stage", "case_id", "input_tokens",
              "output_tokens", "latency_s", "cache_hit", "prompt_hash", "status", "error_code", "finish_reason")

    def __init__(self, path: Union[str, Path] = DEFAULT_USAGE_LOG):
        self.path = Path(path)

    def write(self, **fields: Any) -> dict:
        rec = {k: fields.get(k) for k in self.FIELDS}
        rec["timestamp"] = rec["timestamp"] or datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec


# --------------------------------------------------------------------------- retry policy
def _status_of(exc: BaseException) -> Optional[int]:
    for attr in ("status_code", "status", "http_status"):
        v = getattr(exc, attr, None)
        if isinstance(v, int):
            return v
    resp = getattr(exc, "response", None)
    v = getattr(resp, "status_code", None)
    return v if isinstance(v, int) else None


def is_retryable(exc: BaseException) -> bool:
    status = _status_of(exc)
    if status in NO_RETRY_STATUS:
        return False
    if status in RETRY_STATUS or (status is not None and 500 <= status < 600):
        return True
    return type(exc).__name__ in RETRY_CLASS_NAMES


# --------------------------------------------------------------------------- interface
class Provider(ABC):
    """complete / complete_vision / list_models. Each returns text (or names) plus usage."""

    name: str

    @abstractmethod
    def complete(self, system: str, user: str, *, model: str, temperature: float = 0,
                 max_tokens: int, stage: str = "", case_id: str = "", low_reasoning: bool = False) -> CompletionResult: ...

    @abstractmethod
    def complete_vision(self, system: str, user: str, images: Sequence[ImageInput], *, model: str,
                        temperature: float = 0, max_tokens: int, stage: str = "",
                        case_id: str = "") -> CompletionResult: ...

    @abstractmethod
    def list_models(self) -> ModelListResult: ...


class OpenAICompatibleProvider(Provider):
    """Shared logic for any provider that speaks the OpenAI chat-completions API."""

    name = "abstract"
    env_var = ""
    base_url: Optional[str] = None
    model_env: dict = {}            # role -> variable that names the model, e.g. {"text": "GROQ_TEXT_MODEL"}

    def __init__(self, *, models_path: Union[str, Path] = DEFAULT_MODELS_JSON,
                 cache: Optional[DiskCache] = None, usage_log: Optional[UsageLog] = None,
                 client_factory: Optional[Callable[[str, Optional[str]], Any]] = None,
                 live_call_cap: Optional[int] = None, sleep: Callable[[float], None] = time.sleep,
                 max_attempts: int = MAX_ATTEMPTS, env_config: Optional[EnvConfig] = None,
                 vision_confirmed: bool = False):
        self.models_cfg = load_models(models_path).get(self.name, {}).get("models", [])
        self.env_config = env_config
        self._apply_env_models(vision_confirmed)
        self.cache = cache if cache is not None else DiskCache()
        self.usage_log = usage_log if usage_log is not None else UsageLog()
        self._client_factory = client_factory or self._default_client
        self._client = None
        self.live_call_cap = live_call_cap
        self.live_calls = 0
        self.token_pacer = None            # block 5d-finish: a TokenPacer shared by the run, or None
        self.rate_limit_waits = []         # seconds waited after each 429 (the server's requested time)
        self._sleep = sleep
        self.max_attempts = max_attempts

    # ---- config
    def _apply_env_models(self, vision_confirmed: bool) -> None:
        """Model ids named in the environment or .env (GROQ_TEXT_MODEL, GROQ_VISION_MODEL) replace the placeholder
        entries of models.json for their role. The vision entry is vision-capable only when the caller says the id
        was confirmed against the live model list (vision_confirmed=True); otherwise vision calls are refused."""
        if not self.model_env:
            return
        cfg = self.env_config if self.env_config is not None else default_config()
        for role, var in self.model_env.items():
            name = cfg.get_value(var)
            if not name:
                continue
            name = name.strip()
            if _KEY_SHAPES.search(name):
                raise ProviderError(f"{var} looks like an API key, not a model id; fix it in .env (value not shown)")
            self.models_cfg = [m for m in self.models_cfg if not (m.get("placeholder") and role in m.get("roles", []))]
            entry = next((m for m in self.models_cfg if m.get("name") == name), None)
            if entry is None:
                entry = {"name": name, "roles": [], "vision": False, "placeholder": False, "source": var}
                self.models_cfg.append(entry)
            if role not in entry["roles"]:
                entry["roles"] = list(entry.get("roles", [])) + [role]
            if role == "vision":
                entry["vision"] = bool(vision_confirmed)

    def configured_models(self) -> list:
        return list(self.models_cfg)

    def model_for(self, role: str) -> Optional[str]:
        """First non-placeholder model id with this role, or None."""
        for m in self.models_cfg:
            if role in m.get("roles", []) and not m.get("placeholder"):
                return m["name"]
        return None

    def model_entry(self, model: str) -> dict:
        for m in self.models_cfg:
            if m.get("name") == model:
                if m.get("placeholder"):
                    raise ModelNotConfiguredError(
                        f"{self.name}: model '{model}' is a placeholder in models.json; replace it with a real model name")
                return m
        raise ModelNotConfiguredError(f"{self.name}: model '{model}' is not listed in models.json")

    # ---- key and client
    def _key(self) -> str:
        cfg = self.env_config if self.env_config is not None else default_config()
        key = cfg.get_value(self.env_var)
        if not key:
            raise MissingKeyError(self.env_var)
        return key

    @staticmethod
    def _default_client(api_key: str, base_url: Optional[str]):
        try:
            from openai import OpenAI  # imported lazily so tests and offline checks need no package
        except ImportError as e:
            raise ProviderError("the 'openai' Python package is not installed (pip install openai)") from e
        kwargs = {"api_key": api_key, "max_retries": 0}   # retries are handled here, not by the SDK
        if base_url:
            kwargs["base_url"] = base_url
        return OpenAI(**kwargs)

    def _get_client(self):
        key = self._key()
        if self._client is None:
            self._client = self._client_factory(key, self.base_url)
        return self._client, key

    # ---- live call with cap and retries
    def _live(self, fn: Callable[[], Any], key: str, meta: Optional[dict] = None):
        """Run one request with retries. Every attempt that reaches the network is a live call; an attempt that
        fails writes its own usage line (status "failed", error code only: no key, no response body).
        Block 5d-finish: a 429 is a pacing signal. The provider waits the time the server asks for (retry-after
        header, else "try again in ..." in the message, else 60 s) and sends again; a 429 does not use up an attempt.
        At most MAX_RATE_LIMIT_WAITS waits per request. Before each send, the token pacer (if set) waits until the
        rolling one-minute token total allows the request's estimate (meta["est_tokens"])."""
        last: Optional[BaseException] = None
        attempt, waits = 0, 0
        est = int((meta or {}).get("est_tokens") or 0)
        while True:
            if self.live_call_cap is not None and self.live_calls >= self.live_call_cap:
                raise CallCapExceeded(f"{self.name}: live call cap of {self.live_call_cap} reached; call refused")
            if self.token_pacer is not None and est:
                self.token_pacer.wait(est)
            self.live_calls += 1
            t0 = time.perf_counter()
            try:
                res = fn()
                if self.token_pacer is not None and est:
                    self.token_pacer.record(est)
                return res
            except Exception as exc:  # noqa: BLE001 - re-raised below with a redacted message
                last = exc
                code = _status_of(exc)
                m = meta or {}
                self.usage_log.write(provider=self.name, model=m.get("model", ""), stage=m.get("stage", ""),
                                     case_id=m.get("case_id", ""), input_tokens=0, output_tokens=0,
                                     latency_s=round(time.perf_counter() - t0, 3), cache_hit=False,
                                     prompt_hash=m.get("prompt_hash", ""), status="failed",
                                     error_code=code if code is not None else type(exc).__name__)
                if code == 429:
                    w = retry_after_s(exc)
                    if w > MAX_RATE_LIMIT_WAIT_S:
                        raise ProviderCallError(f"{self.name}: rate limited; the server asks for {w:.0f} s, more than "
                                                f"{MAX_RATE_LIMIT_WAIT_S} s (likely a daily limit): "
                                                f"{redact(exc, key)}", status_code=code, attempts=attempt) from None
                    if waits >= MAX_RATE_LIMIT_WAITS:
                        raise ProviderCallError(f"{self.name}: rate limited {waits + 1} times in a row; stopped "
                                                f"waiting: {redact(exc, key)}", status_code=code,
                                                attempts=attempt) from None
                    waits += 1
                    self.rate_limit_waits.append(round(w, 2))
                    self._sleep(w + 0.5)
                    continue
                attempt += 1
                if not is_retryable(exc) or attempt >= self.max_attempts:
                    raise ProviderCallError(
                        f"{self.name}: {type(exc).__name__} after {attempt} attempt(s): {redact(exc, key)}",
                        status_code=code, attempts=attempt) from None
                self._sleep(min(30.0, (2 ** (attempt - 1))) + random.uniform(0, 0.25))
        raise ProviderCallError(f"{self.name}: failed: {redact(last, key)}")  # pragma: no cover

    # ---- public API
    def list_models(self) -> ModelListResult:
        client, key = self._get_client()
        t0 = time.perf_counter()
        resp = self._live(lambda: client.models.list(), key, meta={"stage": "list_models"})
        latency = time.perf_counter() - t0
        data = getattr(resp, "data", resp)
        names = sorted(getattr(m, "id", None) or m["id"] for m in data)
        details = sorted((_model_fields(m) for m in data), key=lambda d: str(d.get("id")))
        usage = Usage(0, 0, round(latency, 3), "", False)
        self.usage_log.write(provider=self.name, model="", stage="list_models", case_id="",
                             input_tokens=0, output_tokens=0, latency_s=usage.latency_s,
                             cache_hit=False, prompt_hash="", status="ok")
        return ModelListResult(names, usage, details)

    def complete(self, system, user, *, model, temperature=0, max_tokens, stage="", case_id="", low_reasoning=False):
        """low_reasoning (D18): when True and the model is a GPT-OSS model, the request carries reasoning_effort
        "low". The value is fixed here; a caller can only switch it on, never choose another value."""
        self.model_entry(model)
        return self._chat(system, user, [], model=model, temperature=temperature,
                          max_tokens=max_tokens, stage=stage, case_id=case_id,
                          extras=request_extras(model, low_reasoning=low_reasoning, images=False))

    def complete_vision(self, system, user, images, *, model, temperature=0, max_tokens, stage="", case_id=""):
        entry = self.model_entry(model)
        if entry.get("vision") is not True:
            raise VisionNotSupportedError(
                f"{self.name}: model '{model}' is not marked vision-capable in models.json; no call made")
        if not images:
            raise ProviderError("complete_vision needs at least one image")
        return self._chat(system, user, [_image_bytes(i) for i in images], model=model,
                          temperature=temperature, max_tokens=max_tokens, stage=stage, case_id=case_id, extras={})

    def _chat(self, system, user, images, *, model, temperature, max_tokens, stage, case_id, extras=None):
        extras = dict(extras or {})
        key_hash = cache_key(self.name, model, temperature, max_tokens, system, user, images, extras=extras)
        hit = self.cache.get(key_hash)
        if hit is not None:
            u = hit["usage"]
            usage = Usage(u["input_tokens"], u["output_tokens"], 0.0, u["model"], True)
            self.usage_log.write(provider=self.name, model=model, stage=stage, case_id=case_id,
                                 input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                                 latency_s=0.0, cache_hit=True, prompt_hash=key_hash, status="cache_hit",
                                 finish_reason=hit.get("finish_reason"))
            return CompletionResult(hit["text"], usage, hit.get("finish_reason") or "")

        client, key = self._get_client()
        if images:
            content = [{"type": "text", "text": user}] + [
                {"type": "image_url", "image_url": {"url": to_data_url(b)}} for b in images]
        else:
            content = user
        messages = [{"role": "system", "content": system}, {"role": "user", "content": content}]
        t0 = time.perf_counter()
        resp = self._live(lambda: client.chat.completions.create(
            model=model, messages=messages, temperature=temperature, max_tokens=max_tokens, **extras), key,
            meta={"model": model, "stage": stage, "case_id": case_id, "prompt_hash": key_hash,
                  "est_tokens": estimate_tokens(system + user) + int(max_tokens or 0)})
        latency = round(time.perf_counter() - t0, 3)
        text = resp.choices[0].message.content or ""
        finish = str(getattr(resp.choices[0], "finish_reason", "") or "")
        u = getattr(resp, "usage", None)
        usage = Usage(int(getattr(u, "prompt_tokens", 0) or 0), int(getattr(u, "completion_tokens", 0) or 0),
                      latency, getattr(resp, "model", "") or "", False)
        self.cache.put(key_hash, {"provider": self.name, "requested_model": model, "text": text, "finish_reason": finish,
                                  "usage": {k: v for k, v in asdict(usage).items() if k != "cache_hit"}})
        self.usage_log.write(provider=self.name, model=model, stage=stage, case_id=case_id,
                             input_tokens=usage.input_tokens, output_tokens=usage.output_tokens,
                             latency_s=latency, cache_hit=False, prompt_hash=key_hash, status="ok",
                             finish_reason=finish)
        return CompletionResult(text, usage, finish)


def names_missing(configured: Iterable[dict], available: Iterable[str]) -> list:
    avail = set(available)
    return [m["name"] for m in configured if m.get("name") not in avail]
