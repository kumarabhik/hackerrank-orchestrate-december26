"""Provider smoke test (S1-S6). Run from the repo root:

    python -I docs/checks/provider_smoke.py

Writes docs/checks/provider_smoke_output.txt. At most 5 live calls per provider; the cap is
enforced by the provider object (live_call_cap), which refuses the 6th call.
Keys are read from the environment only and are never printed.
"""
import os
import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))

from providers import (CallCapExceeded, GroqProvider, MissingKeyError, OpenAIProvider,  # noqa: E402
                       ProviderError, names_missing)

CAP = 5
OUT = ROOT / "docs" / "checks" / "provider_smoke_output.txt"
lines = []


def out(*a):
    s = " ".join(str(x) for x in a)
    lines.append(s)
    print(s)


def solid_png(size=16, rgb=(220, 30, 30)) -> bytes:
    raw = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def usable(models, role):
    return [m for m in models if role in m.get("roles", []) and not m.get("placeholder")]


def run_groq():
    out("=" * 70, "\nGROQ\n" + "=" * 70)
    if not os.environ.get("GROQ_API_KEY", "").strip():
        out("groq: skipped, GROQ_API_KEY not set")
        return None
    p = GroqProvider(live_call_cap=CAP)
    cfg = p.configured_models()
    try:
        # S1
        ml = p.list_models()
        out(f"S1 list_models: {len(ml.names)} models reported by the API")
        for n in ml.names:
            out("   ", n)
        missing = names_missing(cfg, ml.names)
        out("S1 configured names not in the API list:", missing if missing else "none")

        # S2
        text_models = usable(cfg, "text")
        if not text_models:
            out("S2 text: skipped, no non-placeholder text model in models.json")
            return p
        model = text_models[0]["name"]
        args = dict(system="Reply with one word.", user="Say OK", model=model, temperature=0,
                    max_tokens=5, stage="smoke_text")
        r = p.complete(**args)
        out(f"S2 text: reply={r.text!r} api_model={r.usage.model!r} input_tokens={r.usage.input_tokens} "
            f"output_tokens={r.usage.output_tokens} latency_s={r.usage.latency_s} cache_hit={r.usage.cache_hit}")

        # S3
        vision = [m for m in cfg if m.get("vision") is True and not m.get("placeholder")]
        if not vision:
            out("vision: skipped, no vision model configured")
        else:
            v = p.complete_vision("Reply with one word.", "What colour is this square?", [solid_png()],
                                  model=vision[0]["name"], temperature=0, max_tokens=5, stage="smoke_vision")
            out(f"S3 vision: model={vision[0]['name']} reply={v.text!r} api_model={v.usage.model!r} "
                f"input_tokens={v.usage.input_tokens} output_tokens={v.usage.output_tokens}")

        # S4
        before = p.live_calls
        r2 = p.complete(**args)
        out(f"S4 cache: reply={r2.text!r} cache_hit={r2.usage.cache_hit} "
            f"live calls before={before} after={p.live_calls} (new live calls: {p.live_calls - before})")
    except CallCapExceeded as e:
        out("call cap:", e)
    except ProviderError as e:
        out("groq error:", type(e).__name__, e)
    return p


def run_openai():
    out("=" * 70, "\nOPENAI\n" + "=" * 70)
    if not os.environ.get("OPENAI_API_KEY", "").strip():
        out("openai: skipped, key not set")
        return None
    p = OpenAIProvider(live_call_cap=CAP)
    text_models = usable(p.configured_models(), "text")
    if not text_models:
        out("openai: skipped, no non-placeholder text model in models.json")
        return p
    try:
        r = p.complete("Reply with one word.", "Say OK", model=text_models[0]["name"], temperature=0,
                       max_tokens=5, stage="smoke_text")
        out(f"S5 text: reply={r.text!r} api_model={r.usage.model!r} input_tokens={r.usage.input_tokens} "
            f"output_tokens={r.usage.output_tokens}")
    except (MissingKeyError, ProviderError) as e:
        out("openai error:", type(e).__name__, e)
    return p


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    g = run_groq()
    o = run_openai()
    out("=" * 70)
    out(f"S6 live calls: groq={g.live_calls if g else 0} openai={o.live_calls if o else 0} (cap {CAP} each)")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
