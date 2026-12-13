"""Daily cap and pacing for live calls (block 5d).

- Live calls today = lines of the usage log whose timestamp falls on the current UTC date and that are not cache
  hits (status "cache_hit" or cache_hit true). Failed attempts count: they were sent.
- Daily cap: LLM_DAILY_REQUEST_CAP when set to a whole number, else 200 (the value is never printed by this module).
- Pacing: LLM_REQUESTS_PER_MINUTE when set to a positive number, else 30, so live calls are at least 60/rpm seconds
  apart.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

DEFAULT_DAILY_CAP = 200
DEFAULT_RPM = 30


def live_calls_on(usage_path, day: Optional[str] = None) -> int:
    day = day or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    p = Path(usage_path)
    if not p.exists():
        return 0
    n = 0
    for ln in p.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        r = json.loads(ln)
        if not str(r.get("timestamp", "")).startswith(day):
            continue
        if r.get("status") == "cache_hit" or r.get("cache_hit") is True:
            continue
        n += 1
    return n


def _int(cfg, name: str, default: int) -> tuple:
    if cfg is None or not cfg.is_set(name):
        return default, "default"
    try:
        v = int(float(cfg.get_value(name)))
        return (v, "set") if v > 0 else (default, "set but not positive; default")
    except ValueError:
        return default, "set but not a number; default"


def daily_cap(cfg) -> tuple:
    return _int(cfg, "LLM_DAILY_REQUEST_CAP", DEFAULT_DAILY_CAP)


def requests_per_minute(cfg) -> tuple:
    return _int(cfg, "LLM_REQUESTS_PER_MINUTE", DEFAULT_RPM)


DEFAULT_TPM = 8000


def tokens_per_minute(cfg) -> tuple:
    """GROQ_TPM through the loader (process environment, then .env); default 8000 (.env.example)."""
    return _int(cfg, "GROQ_TPM", DEFAULT_TPM)


class Pacer:
    """Waits so that consecutive live calls are at least `interval` seconds apart."""

    def __init__(self, rpm: int, sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic):
        self.interval, self.sleep, self.clock, self.last = 60.0 / rpm, sleep, clock, None

    def wait(self):
        now = self.clock()
        if self.last is not None and now - self.last < self.interval:
            self.sleep(self.interval - (now - self.last))
        self.last = self.clock()
