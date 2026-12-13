"""Environment loader: the process environment first, then the .env file at the repository root.

- `status(name)` returns (state, source): state is "set" or "not set"; source is "env", ".env" or "none".
- `get_value(name)` returns the value for the provider that needs it; nothing else in this package prints it.
- A variable that is set but blank counts as not set, so it falls through to .env.
- No message, exception or log line produced here contains a value. Parse problems report line numbers only.
- No third-party package is used (python-dotenv is not installed). The parser reads KEY=VALUE lines,
  ignores blank lines and # comments, accepts an optional "export " prefix, strips one pair of matching quotes,
  and drops an inline " #" comment from unquoted values.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping, Optional, Tuple, Union

CODE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DOTENV = CODE_DIR.parent / ".env"          # repository root, next to .env.example
KNOWN_VARS = ("GROQ_API_KEY", "OPENAI_API_KEY", "GROQ_TEXT_MODEL", "GROQ_VISION_MODEL", "OPENAI_MODEL",
              "LLM_REQUESTS_PER_MINUTE", "LLM_DAILY_REQUEST_CAP", "GROQ_TPM")
MODEL_VARS = {"text": "GROQ_TEXT_MODEL", "vision": "GROQ_VISION_MODEL"}


class EnvFileError(ValueError):
    """Raised for an unreadable .env file. The message names the file and line numbers, never a value."""


def parse_dotenv(path: Union[str, Path]) -> Tuple[dict, list]:
    """Return ({name: value}, [line numbers that are not KEY=VALUE]). A missing file gives ({}, [])."""
    p = Path(path)
    if not p.exists():
        return {}, []
    try:
        text = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise EnvFileError(f"cannot read {p.name}: {type(e).__name__}") from None
    values, bad = {}, []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        name, sep, val = line.partition("=")
        name = name.strip()
        if not sep or not name or not name.replace("_", "").isalnum():
            bad.append(n)
            continue
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        elif " #" in val:
            val = val.split(" #", 1)[0].rstrip()
        values[name] = val
    return values, bad


class EnvConfig:
    """Lookup with a fixed order: process environment, then .env. Pass `environ` and `dotenv_path` to test it."""

    def __init__(self, environ: Optional[Mapping] = None, dotenv_path: Optional[Union[str, Path]] = DEFAULT_DOTENV):
        self._environ = os.environ if environ is None else environ
        self.dotenv_path = Path(dotenv_path) if dotenv_path is not None else None
        self._file, self.bad_lines = (parse_dotenv(self.dotenv_path) if self.dotenv_path else ({}, []))

    def _lookup(self, name: str) -> Tuple[Optional[str], str]:
        v = self._environ.get(name)
        if v is not None and str(v).strip():
            return str(v), "env"
        v = self._file.get(name)
        if v is not None and v.strip():
            return v, ".env"
        return None, "none"

    def status(self, name: str) -> Tuple[str, str]:
        _, source = self._lookup(name)
        return ("set" if source != "none" else "not set"), source

    def is_set(self, name: str) -> bool:
        return self._lookup(name)[1] != "none"

    def get_value(self, name: str) -> Optional[str]:
        """The value, for the code that must pass it to an API client. Never print or log the result."""
        return self._lookup(name)[0]

    def report(self, names=KNOWN_VARS) -> list:
        """[(name, state, source)] for display. Contains no values."""
        return [(n, *self.status(n)) for n in names]

    def groq_model(self, role: str) -> Optional[str]:
        """The configured Groq model id for role "text" or "vision" (GROQ_TEXT_MODEL / GROQ_VISION_MODEL), or None
        when the name is not set or empty. Model ids are configuration, not secrets, but callers still avoid
        printing them in shared logs."""
        return self.get_value(MODEL_VARS[role])


def default_config() -> EnvConfig:
    """Fresh lookup each call, so a key exported or added to .env after start-up is seen on the next run step."""
    return EnvConfig()
