"""Print which configuration variables are present, by name only: name, set/not set, source (env, .env, none).

Run: python -B -I docs/checks/env_presence.py
Writes docs/checks/env_presence_<UTC stamp>.txt (new file each run). No value is printed, compared or written.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers.envconfig import DEFAULT_DOTENV, KNOWN_VARS, EnvConfig  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"env_presence_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
cfg = EnvConfig()
lines = [f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}",
         f".env at the repository root present: {DEFAULT_DOTENV.exists()}; lines that are not KEY=VALUE: {cfg.bad_lines}",
         f"{'variable':26s} {'state':8s} source"]
for name, state, source in cfg.report(KNOWN_VARS):
    lines.append(f"{name:26s} {state:8s} {source}")
text = "\n".join(lines)
print(text)
OUT.write_text(text + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
