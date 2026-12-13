"""Fix D wrapper around the protected docs/checks/provider_smoke.py (which is not edited).

- Imports provider_smoke.py as a module, so its own write of provider_smoke_output.txt (in its __main__ block) never runs.
- Runs the Groq part only (Block 2b: no OpenAI call). The live-call cap of 5 stays in the protected file (CAP = 5).
- With GROQ_API_KEY unset it prints "smoke test skipped: no GROQ_API_KEY" and makes no call.
- Counts every attempt to build an API client, so "no call made" is printed from a counter, not assumed.
- Writes docs/checks/provider_smoke_output_<UTC stamp>.txt (new file each run). Never prints a key.

Run: python -B -I docs/checks/provider_smoke_v2.py
"""
import importlib.util
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"provider_smoke_output_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    LINES.append(s)


out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")

# ---- static checks of the protected script
src_path = ROOT / "docs" / "checks" / "provider_smoke.py"
src = src_path.read_text(encoding="utf-8").splitlines()
out("-- static checks of docs/checks/provider_smoke.py (protected, read only)")
for i, l in enumerate(src, 1):
    if re.search(r"^CAP = |live_call_cap=CAP|os\.environ\.get\(", l):
        out(f"   provider_smoke.py:{i}: {l.strip()}")
cap_line = [l for l in src if re.match(r"^CAP = 5\s*$", l)]
out(f"live-call cap is 5: {bool(cap_line)}")
env_reads = [l for l in src if "os.environ" in l]
out(f"key read only through os.environ.get(...).strip() for presence: "
    f"{all('.get(' in l and '.strip()' in l for l in env_reads)} ({len(env_reads)} lines)")
leaks = [(i, l.strip()) for i, l in enumerate(src, 1)
         if re.search(r"out\(|print\(", l) and re.search(r"environ|_API_KEY\"\]|api_key|\bkey\b\s*[,)]", l)]
out(f"output lines that could print an environment value or key: {len(leaks)} {leaks}")
prov_src = (ROOT / "code" / "providers" / "base.py").read_text(encoding="utf-8")
out(f"the provider reads the key from the environment, then the repo-root .env (envconfig), never from code: "
    f"{'cfg.get_value(self.env_var)' in prov_src}")

# ---- dynamic run, Groq only
sys.path.insert(0, str(ROOT / "code"))
import providers.base as pbase  # noqa: E402

CLIENT_BUILDS = []
_orig = pbase.OpenAICompatibleProvider._default_client


def _counting_client(api_key, base_url):
    CLIENT_BUILDS.append(base_url)      # the key itself is not stored or printed
    return _orig(api_key, base_url)


pbase.OpenAICompatibleProvider._default_client = staticmethod(_counting_client)
spec = importlib.util.spec_from_file_location("provider_smoke", src_path)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)          # module import: the __main__ block (and its file write) does not run
smoke.out = out                         # route its printed lines into this file

out("-- run (Groq only; OpenAI is not called in Block 2b)")
if not os.environ.get("GROQ_API_KEY", "").strip():
    out("smoke test skipped: no GROQ_API_KEY")
    g = None
else:
    g = smoke.run_groq()
live = g.live_calls if g else 0
out(f"API clients built: {len(CLIENT_BUILDS)}; live calls: groq={live} (cap {smoke.CAP})")
out(f"no call made: {len(CLIENT_BUILDS) == 0 and live == 0}")
out(f"provider_smoke_output.txt written by this run: {(ROOT / 'docs' / 'checks' / 'provider_smoke_output.txt').exists()}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
