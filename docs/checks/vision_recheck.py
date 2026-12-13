"""Block 4b: re-check the vision model after the first check failed with HTTP 400 "Image must have at least 32 pixels
in each dimension" (groq_live_check_20261213T053027Z.txt). Uses a 32x32 PNG, the API's stated minimum.

- The model id is read through the loader and checked against the most recent saved live list (no list call);
  the id is not printed.
- Exactly one live call is allowed (live_call_cap=1, max_attempts=1).
Run: python -B -I docs/checks/vision_recheck.py
Writes docs/checks/vision_recheck_<stamp>.txt (new file each run).
"""
import json
import struct
import sys
import zlib
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
CHK = ROOT / "docs" / "checks"
sys.path.insert(0, str(ROOT / "code"))
from providers import GroqProvider, ProviderError, default_config  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = CHK / f"vision_recheck_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


def solid_png(size=32, rgb=(220, 30, 30)) -> bytes:
    raw = b"".join(b"\x00" + bytes(rgb) * size for _ in range(size))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
cfg = default_config()
vid = (cfg.groq_model("vision") or "").strip()
lst = sorted(CHK.glob("groq_models_2*.txt"))[-1]
rows = {json.loads(l)["id"]: json.loads(l) for l in lst.read_text(encoding="utf-8").splitlines() if l.startswith("{")}
entry = rows.get(vid)
marked = bool(entry) and "image" in json.dumps(entry.get("input_modalities"))
out(f"saved live list {lst.name}: GROQ_VISION_MODEL: {'match' if entry else 'no match'}; image input marked: {marked}")
result = "not run"
calls = 0
if entry and marked:
    p = GroqProvider(live_call_cap=1, max_attempts=1, env_config=cfg, vision_confirmed=True)
    try:
        v = p.complete_vision("Reply with one word.", "What colour is this square?", [solid_png(32)], model=vid,
                              temperature=0, max_tokens=256, stage="model_check_vision")
        result = "ok" if v.text.strip() else "empty reply"
        out(f"reply: {v.text.strip()[:40]!r}; api model equals the configured id: {v.usage.model == vid}; "
            f"input_tokens={v.usage.input_tokens} output_tokens={v.usage.output_tokens}")
    except ProviderError as e:
        result = "failed"
        out(f"vision call failed: {type(e).__name__}: {e}")
    calls = p.live_calls
out(f"RESULT vision={result}; live calls in this run: {calls}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
