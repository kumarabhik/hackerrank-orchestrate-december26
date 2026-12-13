"""Block 1 check: confirms no Claude API use at runtime. Prints everything; no network, no key needed.

Run:  python -I docs/checks/api_usage_check.py > docs/checks/api_usage_output.txt
"""
import ast
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SELF = Path(__file__).resolve()
SELF_OUT = ROOT / "docs" / "checks" / "api_usage_output.txt"
SKIP_DIRS = {"__pycache__", ".git", "graph", "traces"}
# -I ignores PYTHONIOENCODING, so a redirected stdout would be cp1252 on Windows; force UTF-8 (fix, block 2b part 1)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")


def is_own_output(p: Path) -> bool:
    """Outputs of this check (api_usage_output.txt and api_usage_output_<stamp>.txt) are not scanned for 1.1."""
    return p.parent == ROOT / "docs" / "checks" and re.match(r"api_usage_output(_\d{8}T\d{6}Z)?\.txt$", p.name) is not None


def is_env_file(name: str) -> bool:
    """.env, .env.<x> and <x>.env are never opened by this check (block 2c); .env.example is scanned."""
    n = name.lower()
    return n != ".env.example" and (n == ".env" or n.startswith(".env.") or n.endswith(".env"))


ENV_SKIPPED = []


def files(base, exts=None):
    for p in sorted(base.rglob("*")):
        if not p.is_file() or any(part in SKIP_DIRS for part in p.relative_to(ROOT).parts):
            continue
        if is_env_file(p.name):
            ENV_SKIPPED.append(p.relative_to(ROOT).as_posix())   # name only; the file is not opened
            continue
        if p.resolve() in (SELF, SELF_OUT.resolve()):
            continue
        if exts and p.suffix not in exts:
            continue
        yield p


def rel(p):
    return p.relative_to(ROOT).as_posix()


def lines(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def hdr(t):
    print("\n== " + t)


CODE_EXT = {".py", ".json", ".txt", ".md", ".toml", ".cfg", ".yml", ".yaml"}

# ---------------- 1.1
hdr("1.1 Claude/Anthropic strings in code/ and docs/ (case-insensitive; docs/graph and this script excluded)")
pats = ["anthr" + "opic", "claude" + "-", "api." + "anthr" + "opic.com", "ANTHR" + "OPIC_API_KEY"]
rx = re.compile("|".join(re.escape(p) for p in pats), re.I)
HIST = re.compile(r"claude[- ]code|claude-opus|claude-code|build history|master prompt|tool=|model=|Claude\b", re.I)
n_code = n_docs = 0
for sub in ("code", "docs"):
    for p in files(ROOT / sub, CODE_EXT):
        if is_own_output(p):
            continue
        for i, ln in enumerate(lines(p), 1):
            if rx.search(ln):
                if sub == "code":
                    kind = "CODE MATCH (unexpected)"
                    n_code += 1
                else:
                    kind = ("docs: describes Claude Code / build history" if HIST.search(ln)
                            else "docs: UNCLASSIFIED, needs review")
                    n_docs += 1
                print(f"{rel(p)}:{i}: [{kind}] {ln.strip()[:160]}")
print(f"SUMMARY 1.1 matches in code/: {n_code}; matches in docs/: {n_docs}")

# ---------------- 1.2
hdr("1.2 Imports per .py file under code/")
anth = False
for p in files(ROOT / "code", {".py"}):
    try:
        tree = ast.parse(p.read_text(encoding="utf-8"))
    except SyntaxError as e:
        print(rel(p), "SYNTAX ERROR", e)
        continue
    mods = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods += [(a.name, node.lineno) for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods.append(("." * node.level + (node.module or ""), node.lineno))
    for m, _ in mods:
        if m.split(".")[0] == "anthr" + "opic":
            anth = True
    print(f"{rel(p)}: " + (", ".join(f"{m}@{l}" for m, l in sorted(set(mods), key=lambda x: x[1])) or "(no imports)"))
print("SUMMARY 1.2 any file imports the anthr" + "opic package:", anth)

# ---------------- 1.3
hdr("1.3 Network-related lines in code/ (client libs, URLs, base_url)")
net = re.compile(r"\b(requests|urllib|httpx|aiohttp|socket|openai|groq)\b|https?://|base_url", re.I)
hosts = {}
for p in files(ROOT / "code", {".py", ".json"}):
    for i, ln in enumerate(lines(p), 1):
        if net.search(ln):
            urls = re.findall(r"https?://([A-Za-z0-9.\-]+)", ln)
            for u in urls:
                hosts.setdefault(u, []).append(f"{rel(p)}:{i}")
            print(f"{rel(p)}:{i}: hosts={urls or '-'} | {ln.strip()[:140]}")
print("SUMMARY 1.3 distinct hosts found:", {h: v for h, v in hosts.items()})
outside = [loc for v in hosts.values() for loc in v if not loc.startswith("code/providers/")]
print("SUMMARY 1.3 host strings outside code/providers/:", outside or "none")

# ---------------- 1.4
hdr("1.4 LLM call sites outside code/providers/")
call = re.compile(r"chat\.completions|\.responses\.create|\.complete\(|\.list_models\(|import openai|from openai|import groq|from groq")
bad = []
for p in files(ROOT / "code", {".py"}):
    inprov = rel(p).startswith("code/providers/")
    for i, ln in enumerate(lines(p), 1):
        if call.search(ln):
            tag = "providers" if inprov else "OUTSIDE"
            print(f"{rel(p)}:{i}: [{tag}] {ln.strip()[:140]}")
            if not inprov:
                bad.append(f"{rel(p)}:{i}")
print("SUMMARY 1.4 call sites outside code/providers/:", bad or "none")

# ---------------- 1.5
hdr("1.5 Provider rules: file:line")
base = ROOT / "code" / "providers" / "base.py"
bl = lines(base)


def find(pattern, label, path=base, ls=None):
    ls = ls if ls is not None else bl
    hits = [i for i, l in enumerate(ls, 1) if re.search(pattern, l)]
    print(f"{label}: " + (", ".join(f"{rel(path)}:{i}" for i in hits[:6]) if hits else "missing"))


find(r"cfg\.get_value\(self\.env_var\)", "R-a key read only from the environment, then the repo-root .env (envconfig)")
find(r"is not set; set it in the shell", "R-b error text names the variable only, no key value")
find(r"def cache_key|sha256 over \(provider", "R-c cache key = sha256(provider, model, temperature, max_tokens, prompt, image hashes)")
find(r"\"images\": \[hashlib\.sha256", "R-c image hashes in cache key")
find(r"DEFAULT_USAGE_LOG", "R-d usage log path (code/traces/usage.jsonl)")
find(r"live_call_cap", "R-e live-call cap in provider")
smoke = ROOT / "docs" / "checks" / "provider_smoke.py"
find(r"^CAP = 5", "R-e smoke test cap = 5", smoke, lines(smoke))
find(r"live_call_cap=CAP", "R-e smoke test passes cap to providers", smoke, lines(smoke))
print("-- UsageLog record fields (to confirm no prompt/response text):")
txt = bl
for i, l in enumerate(txt, 1):
    if "class UsageLog" in l:
        for j in range(i, min(i + 40, len(txt)) + 1):
            print(f"   {rel(base)}:{j}: {txt[j-1].rstrip()[:130]}")
        break
print("-- scan for any key echo in error/log text (f-strings mentioning key):")
for i, l in enumerate(bl, 1):
    if re.search(r"\bkey\b", l) and re.search(r"f[\"'].*\{.*key", l):
        print(f"   {rel(base)}:{i}: {l.strip()[:140]}")

# ---------------- 1.6
hdr("1.6 Provider/model requirements in SUBMISSION.md and problem_statement.md")
prx = re.compile(r"\b(provider|model|llm|openai|groq|gpt|gemini|llama|must use|api key|anthr" + r"opic|claude)\b", re.I)
found = 0
for name in ("SUBMISSION.md", "problem_statement.md"):
    for i, ln in enumerate(lines(ROOT / name), 1):
        if prx.search(ln):
            found += 1
            print(f"{name}:{i}: {ln.strip()[:240]}")
print("SUMMARY 1.6 candidate lines printed:", found, "(read each; requirement/forbid judgement is made in the report)")

# ---------------- 1.7
hdr("1.7 Key-pattern grep over docs/, code/, log.txt, AGENTS.md")
krx = re.compile(r"sk-[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|Bearer\s+[A-Za-z0-9._\-]{20,}")
cnt = 0
targets = (list(files(ROOT / "docs")) + list(files(ROOT / "code"))
           + [ROOT / "log.txt", ROOT / "AGENTS.md", ROOT / ".env.example"])
root_env = sorted(p.name for p in ROOT.iterdir() if p.is_file() and is_env_file(p.name))
print("env files not opened (names only):", sorted(set(ENV_SKIPPED)) + root_env or "none")
for p in targets:
    if p.suffix in {".html", ".json"} and "graph" in p.parts:
        continue
    for i, ln in enumerate(lines(p), 1):
        if krx.search(ln):
            cnt += 1
            print(f"MATCH {rel(p)}:{i}")  # location only, never the text
print("SUMMARY 1.7 key-pattern matches:", cnt, f"(files scanned: {len(targets)})")

# ---------------- 1.8
hdr("1.8 Offline provider unit tests")
r = subprocess.run([sys.executable, "-I", "-m", "unittest", "discover", "-s", str(ROOT / "code" / "providers"),
                    "-p", "test_providers.py", "-v"], capture_output=True, text=True, cwd=str(ROOT))
out = (r.stdout + r.stderr)
print(out.rstrip())
m = re.search(r"Ran (\d+) tests?", out)
print("SUMMARY 1.8 exit code:", r.returncode, "| tests run:", m.group(1) if m else "?",
      "| result:", "OK" if r.returncode == 0 else "FAILED")
