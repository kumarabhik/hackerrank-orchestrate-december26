"""Media pre-pass (S6, D15): caption each unique image once, keyed by its sha256.

- Images: dataset/media/**/*.jpg, de-duplicated by sha256. Videos are handled only after every image is done.
- One call per unique image to GROQ_VISION_MODEL (live-confirmed; vision_confirmed=True), temperature 0.
- The caption asks for what is visible and for any visible text copied exactly in quotes, so the creative gate can
  judge a requirement from a caption only through a verbatim quote (D20).
- Store: code/traces/captions/<sha256>.json (written once; an existing file is a cache hit and is never overwritten).
  The provider's disk cache also holds the raw reply.
- A reply with finish reason "length" or empty text is a failure and is not stored.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[2]
MEDIA = ROOT / "dataset" / "media"
STORE = ROOT / "code" / "traces" / "captions"
PROMPT_VERSION = "caption-v1"
MAX_TOKENS = 700
SYSTEM = ("You describe advertising images for a marketing analyst. Be factual; do not guess brand facts you cannot "
          "see.")
USER = (f"Prompt version: {PROMPT_VERSION}\nDescribe this ad image in at most 120 words: the people, the product and "
        "objects, the setting and background, the layout, and the call to action if visible. Then write 'Text:' and "
        "copy every piece of visible text exactly, each in double quotes. If there is no text, write Text: none.")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def unique_images() -> dict:
    """sha256 -> list of media paths relative to dataset/ (sorted), for .jpg files."""
    out = {}
    for p in sorted(MEDIA.rglob("*.jpg")):
        out.setdefault(sha256(p), []).append(p.relative_to(ROOT / "dataset").as_posix())
    return out


def stored(sha: str) -> Optional[dict]:
    f = STORE / f"{sha}.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def caption(provider, model: str, sha: str, rel_paths: list) -> dict:
    """Caption one image; returns {"status": "stored"|"cache"|"failed", ...}. Writes the store file once."""
    s = stored(sha)
    if s is not None:
        return {"status": "cache", "sha256": sha, "caption": s["caption"]}
    img = ROOT / "dataset" / rel_paths[0]
    r = provider.complete_vision(SYSTEM, USER, [img], model=model, temperature=0, max_tokens=MAX_TOKENS,
                                 stage="media_caption", case_id="")
    text = (r.text or "").strip()
    if r.finish_reason == "length" or not text:
        return {"status": "failed", "sha256": sha, "reason": f"finish reason {r.finish_reason or '-'}; text {len(text)} chars"}
    STORE.mkdir(parents=True, exist_ok=True)
    rec = {"sha256": sha, "media_paths": rel_paths, "model": model, "prompt_version": PROMPT_VERSION,
           "caption": text, "finish_reason": r.finish_reason, "input_tokens": r.usage.input_tokens,
           "output_tokens": r.usage.output_tokens, "provider_cache_hit": bool(r.usage.cache_hit),
           "created": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    f = STORE / f"{sha}.json"
    if f.exists():
        raise FileExistsError(f.name)
    f.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    return {"status": "stored", **rec}


def caption_for_media(media_path: Optional[str]) -> Optional[str]:
    """The stored caption for an ad's media_path (relative to dataset/), or None."""
    if not media_path or not media_path.lower().endswith(".jpg"):
        return None
    p = ROOT / "dataset" / media_path
    if not p.exists():
        return None
    s = stored(sha256(p))
    return s["caption"] if s else None
