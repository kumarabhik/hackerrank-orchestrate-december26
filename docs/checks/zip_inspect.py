"""Inspect a submission zip: member listing (all members, or a folder summary with --summary), env-file names, and a
scan of every member's content for key patterns and organisation ids (counts and member names only; no match is
printed). Nested zips are opened and scanned too. Exit 1 on any finding.
Run: python -B -I docs/checks/zip_inspect.py code.zip [--summary]
"""
import io
import re
import sys
import zipfile
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from providers.base import _ORG_SHAPES  # noqa: E402

KEY_RX = re.compile(r"sk-[A-Za-z0-9_\-]{20,}|gsk_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def is_env(name):
    n = name.rsplit("/", 1)[-1].lower()
    return n != ".env.example" and (n == ".env" or n.startswith(".env.") or n.endswith(".env"))


def scan(z, prefix=""):
    findings, names = [], []
    for info in z.infolist():
        name = prefix + info.filename
        names.append(name)
        if is_env(info.filename):
            findings.append(f"env file name: {name}")
        data = z.read(info)
        if info.filename.lower().endswith(".zip"):
            f2, n2 = scan(zipfile.ZipFile(io.BytesIO(data)), prefix=name + "!/")
            findings += f2
            names += n2
            continue
        txt = data.decode("utf-16", "ignore") if data[:2] in (b"\xff\xfe", b"\xfe\xff") else data.decode("utf-8", "ignore")
        k, o = len(KEY_RX.findall(txt)), len(_ORG_SHAPES.findall(txt))
        if k:
            findings.append(f"key pattern x{k}: {name}")
        if o:
            findings.append(f"organisation id x{o}: {name}")
    return findings, names


p = ROOT / sys.argv[1]
z = zipfile.ZipFile(p)
bad = z.testzip()
findings, names = scan(z)
print(f"{p.name}: {len(names)} members; integrity test {'OK' if bad is None else 'BAD ' + bad}")
if "--summary" in sys.argv:
    top = Counter(n.split("/", 1)[0] if "/" in n else "(root)" for n in names)
    print("by top-level entry:", dict(sorted(top.items())))
    for n in names:
        if not n.startswith("traces/runs/") and not n.startswith("traces/captions/"):
            print("  ", n)
    print(f"   ... plus {sum(1 for n in names if n.startswith('traces/runs/'))} files under traces/runs/ and "
          f"{sum(1 for n in names if n.startswith('traces/captions/'))} under traces/captions/")
else:
    for n in names:
        print("  ", n)
print(f"findings: {len(findings)}")
for f in findings:
    print("  ", f)
sys.exit(1 if findings or bad else 0)
