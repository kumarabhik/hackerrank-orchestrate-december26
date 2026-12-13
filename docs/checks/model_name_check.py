"""Block 4b step 1: are GROQ_TEXT_MODEL and GROQ_VISION_MODEL (read through the loader) in the saved live list?

Prints set/not set and "matches live list: yes/no" per name. Never prints a value. No API call.
Also prints the modification time of .env (file metadata only; the file is not opened by this script, only the loader
reads it).
Run: python -B -I docs/checks/model_name_check.py [docs/checks/groq_models_<stamp>.txt]
Writes docs/checks/model_name_check_<stamp>.txt (new file each run). Exit 0 only if both names match.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers import default_config  # noqa: E402
from providers.envconfig import DEFAULT_DOTENV  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"model_name_check_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


lst = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "checks" / "groq_models_20261213T051804Z.txt"
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
if DEFAULT_DOTENV.exists():
    mt = datetime.fromtimestamp(DEFAULT_DOTENV.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out(f".env modification time (UTC): {mt}")
else:
    out(".env: not present")
if not lst.exists():
    out(f"saved live list missing: {lst.name}; call the model list once (groq_live_check.py)")
    OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
    sys.exit(3)
rows = [json.loads(l) for l in lst.read_text(encoding="utf-8").splitlines() if l.startswith("{")]
ids = {r["id"] for r in rows}
img = {r["id"] for r in rows if "image" in json.dumps(r.get("input_modalities"))}
out(f"saved live list: {lst.relative_to(ROOT).as_posix()} ({len(ids)} ids)")
cfg = default_config()
ok = True
for name, role in (("GROQ_TEXT_MODEL", "text"), ("GROQ_VISION_MODEL", "vision")):
    state, source = cfg.status(name)
    v = (cfg.groq_model(role) or "").strip()
    match = v in ids
    extra = ""
    if role == "vision" and match:
        extra = f"; image in input_modalities: {'yes' if v in img else 'no'}"
        match = match and v in img
    ok &= match
    out(f"{name}: {state} (source {source}); matches live list: {'yes' if match else 'no'}{extra}")
if not ok:
    out("Please update .env: the two model names do not match the live list.")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
sys.exit(0 if ok else 1)
