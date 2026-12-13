"""Stage agent-trace/ (agent_trace_instructions.md) and build agent-trace.zip.

Sources (identified by checkout path and dates, block 6): the Claude Code project folder for this checkout and the
Kiro session folder that mentions the checkout. Files are copied with their folder structure. Every staged copy is
scanned for key patterns and organisation ids; matches are replaced in the staged copy only ("[REDACTED]",
"<redacted-org>"). Settings, auth and credential files are skipped by name. Nothing is printed from file contents.
Refuses to overwrite an existing agent-trace/ or agent-trace.zip.
Run: python -B -I docs/checks/stage_agent_trace.py
"""
import re
import shutil
import sys
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers.base import _ORG_SHAPES, ORG_REDACTED  # noqa: E402

HOME = Path.home()
SOURCES = [("claude-code", HOME / ".claude" / "projects" / "c--Users-kumar-Downloads-XOXO-hackerrank-2-"),
           ("kiro", HOME / ".kiro" / "sessions" / "5f5516b9ca5a2b48")]
KEY_RX = re.compile(r"sk-[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----")
SKIP = re.compile(r"(auth|credential|secret|token|settings|config\.toml|\.env$|\.env\.)", re.I)
STAGE, ZIP = ROOT / "agent-trace", ROOT / "agent-trace.zip"
if STAGE.exists() or ZIP.exists():
    sys.exit("refusing: agent-trace/ or agent-trace.zip exists")
tot = {"files": 0, "skipped": 0, "key": 0, "org": 0, "redacted_files": 0}
for tool, src in SOURCES:
    if not src.exists():
        print(f"missing source for {tool}: {src.name}")
        continue
    for p in sorted(src.rglob("*")):
        if not p.is_file():
            continue
        rel = Path(tool) / src.name / p.relative_to(src)
        if SKIP.search(p.name):
            tot["skipped"] += 1
            print(f"   skipped by name: {rel.as_posix()}")
            continue
        dst = STAGE / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        b = p.read_bytes()
        try:
            txt = b.decode("utf-8")
        except UnicodeDecodeError:
            shutil.copyfile(p, dst)                  # binary: scanned as latin-1 below for key shapes
            txt = None
        tot["files"] += 1
        if txt is not None:
            k, o = len(KEY_RX.findall(txt)), len(_ORG_SHAPES.findall(txt))
            if k or o:
                txt = _ORG_SHAPES.sub(ORG_REDACTED, KEY_RX.sub("[REDACTED]", txt))
                tot["key"] += k
                tot["org"] += o
                tot["redacted_files"] += 1
            dst.write_text(txt, encoding="utf-8", newline="")
        else:
            lat = b.decode("latin-1")
            if KEY_RX.search(lat) or _ORG_SHAPES.search(lat):
                dst.unlink()
                tot["skipped"] += 1
                print(f"   binary file with a key or id shape removed from the stage: {rel.as_posix()}")
left_k = left_o = 0
for p in STAGE.rglob("*"):
    if p.is_file():
        t = p.read_bytes().decode("utf-8", "ignore")
        left_k += len(KEY_RX.findall(t))
        left_o += len(_ORG_SHAPES.findall(t))
print(f"staged files {tot['files']}; skipped {tot['skipped']}; key patterns redacted {tot['key']}; organisation ids "
      f"redacted {tot['org']} (in {tot['redacted_files']} files); left after redaction: keys {left_k}, ids {left_o}")
with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(STAGE.rglob("*")):
        if p.is_file():
            z.write(p, p.relative_to(ROOT).as_posix())
print(f"wrote {ZIP.name}: {len(zipfile.ZipFile(ZIP).namelist())} members; integrity {zipfile.ZipFile(ZIP).testzip() or 'OK'}")
sys.exit(0 if left_k == left_o == 0 else 1)
