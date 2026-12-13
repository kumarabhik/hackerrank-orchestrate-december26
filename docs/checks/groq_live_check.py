"""Block 3 steps 4-6: live Groq model list, text model check, vision model check.

- One provider object with live_call_cap=5 and max_attempts=1 (no retries), so the block can never exceed 5 requests.
- Step 4: one models.list call. Ids, owner and capability/context fields go to docs/checks/groq_models_<stamp>.txt.
  Only the ids are printed to the console.
- Step 5: GROQ_TEXT_MODEL (read through code/providers/envconfig.py) must appear exactly in the live list; then one
  completion with max_tokens 5.
- Step 6: GROQ_VISION_MODEL must appear exactly in the live list AND be marked vision-capable by a field of the list.
  Only then is one call made with a 1x1 PNG and max_tokens 5. Otherwise the step stops with the reason; no guess.
- Model ids are printed (they are configuration the user asked to record). The key is never read out, printed or
  written; no request headers are printed.

Run: python -B -I docs/checks/groq_live_check.py
Writes docs/checks/groq_models_<stamp>.txt and docs/checks/groq_live_check_<stamp>.txt (new files each run).
"""
import difflib
import json
import re
import struct
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers import GroqProvider, ProviderError, default_config  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
MODELS_OUT = ROOT / "docs" / "checks" / f"groq_models_{STAMP}.txt"
OUT = ROOT / "docs" / "checks" / f"groq_live_check_{STAMP}.txt"
for p in (MODELS_OUT, OUT):
    if p.exists():
        sys.exit(f"refusing to overwrite {p.name}")
LINES = []
KEYISH = re.compile(r"gsk_|sk-[A-Za-z0-9]")
CAP_FIELD = re.compile(r"vision|image|modal|input|capabilit|feature", re.I)


def out(s=""):
    if KEYISH.search(str(s)):
        s = "[line withheld: key-shaped text]"
    print(s)
    LINES.append(str(s))


def png_1x1(rgb=(220, 30, 30)) -> bytes:
    raw = b"\x00" + bytes(rgb)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
cfg = default_config()
for n in ("GROQ_API_KEY", "GROQ_TEXT_MODEL", "GROQ_VISION_MODEL"):
    out(f"{n}: {' / '.join(cfg.status(n))}")
text_id = (cfg.groq_model("text") or "").strip()
vision_id = (cfg.groq_model("vision") or "").strip()
if not cfg.is_set("GROQ_API_KEY"):
    out("Blocked: GROQ_API_KEY is not set. No call made.")
    OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    sys.exit(1)

p = GroqProvider(live_call_cap=5, max_attempts=1, env_config=cfg)

# ------------------------------------------------------------------ STEP 4
out("\n== STEP 4. Live Groq model list (one models.list call, no generation)")
try:
    ml = p.list_models()
except ProviderError as e:
    out(f"model list failed: {type(e).__name__}: {e}")
    out(f"live calls: {p.live_calls}")
    OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    sys.exit(1)
ids = ml.names
MODELS_OUT.write_text(
    f"# Groq models list, fetched {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} (block 3 step 4). "
    f"Non-secret fields only.\n" + "\n".join(json.dumps(d, sort_keys=True, ensure_ascii=False) for d in ml.details) + "\n",
    encoding="utf-8", newline="\n")
out(f"models listed: {len(ids)}; saved with fields to {MODELS_OUT.relative_to(ROOT).as_posix()}")
for i in ids:
    out(f"   {i}")
fields = sorted({k for d in ml.details for k in d})
out(f"fields present in the list: {fields}")
cap_fields = [f for f in fields if CAP_FIELD.search(f)]
out(f"fields that could mark a capability (vision/image/modal/input/capability/feature): {cap_fields or 'none'}")
out(f"live calls so far: {p.live_calls}")

# ------------------------------------------------------------------ STEP 5
# Block 4b: no model id from .env is printed; only match / no match. No closest-id suggestions. The check calls use
# max_tokens=256 because both chosen models reason before answering and 5 tokens can leave the reply empty.
CHECK_TOKENS = 256
RESULT = {"text": "not run", "vision": "not run"}
out("\n== STEP 5. Text model")
if not text_id:
    out("GROQ_TEXT_MODEL is not set; step stopped")
elif text_id in ids:
    out("GROQ_TEXT_MODEL: match")
    try:
        r = p.complete("Reply with one word.", "Say OK", model=text_id, temperature=0, max_tokens=CHECK_TOKENS,
                       stage="model_check_text")
        RESULT["text"] = "ok" if r.text.strip() else "empty reply"
        out(f"reply: {r.text.strip()[:40]!r}; api model equals the configured id: {r.usage.model == text_id}; "
            f"input_tokens={r.usage.input_tokens} output_tokens={r.usage.output_tokens}; cache_hit={r.usage.cache_hit}")
    except ProviderError as e:
        RESULT["text"] = "failed"
        out(f"text call failed: {type(e).__name__}: {e}")
else:
    out("GROQ_TEXT_MODEL: no match")
out(f"live calls so far: {p.live_calls}")

# ------------------------------------------------------------------ STEP 6
out("\n== STEP 6. Vision model")
entry = next((d for d in ml.details if d.get("id") == vision_id), None)
if not vision_id:
    out("GROQ_VISION_MODEL is not set; step stopped")
elif entry is None:
    out("GROQ_VISION_MODEL: no match")
    out("step 6 stopped: no correction guessed, no vision call made")
else:
    out("GROQ_VISION_MODEL: match")
    marks = {k: entry[k] for k in cap_fields if k in entry}
    out(f"capability fields on this entry: {marks or 'none'}")
    marked = any(re.search(r"image|vision", json.dumps(v), re.I) or v is True for k, v in marks.items())
    if not marked:
        out("vision-capable: NOT MARKED. The live list has no field that marks this id as vision-capable.")
        out("step 6 stopped: no vision call made (the step requires the list to mark the id; not guessed)")
    else:
        out("vision-capable: marked by the live list")
        pv = GroqProvider(live_call_cap=5 - p.live_calls, max_attempts=1, env_config=cfg, vision_confirmed=True)
        try:
            v = pv.complete_vision("Reply with one word.", "What colour is this pixel?", [png_1x1()], model=vision_id,
                                   temperature=0, max_tokens=CHECK_TOKENS, stage="model_check_vision")
            RESULT["vision"] = "ok" if v.text.strip() else "empty reply"
            out(f"reply: {v.text.strip()[:40]!r}; api model equals the configured id: {v.usage.model == vision_id}; "
                f"input_tokens={v.usage.input_tokens} output_tokens={v.usage.output_tokens}")
        except ProviderError as e:
            RESULT["vision"] = "failed"
            out(f"vision call failed: {type(e).__name__}: {e}")
        p.live_calls += pv.live_calls

out(f"\nRESULT text={RESULT['text']} vision={RESULT['vision']}")

out(f"\nTOTAL live calls in this run: {p.live_calls} (cap 5; models.list counts as a call)")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
