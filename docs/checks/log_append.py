"""Append a log entry file to log.txt (UTF-8, no BOM, LF only), stamping the clock time into the heading.
The entry file's first line must be '## [STAMP] <title>'. Prints the byte sizes and checks the protected prefix.
Run: python -B -I docs/checks/log_append.py <entry.txt>
"""
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "log.txt"
PREFIX = "e4f34d27975217f00c1e042441875f675c9acbad025ca660cc0ecf3eef702886"
entry = Path(sys.argv[1]).read_text(encoding="utf-8").replace("\r\n", "\n")
stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
if not entry.startswith("## [STAMP]"):
    sys.exit("entry must start with '## [STAMP]'")
entry = entry.replace("## [STAMP]", f"## [{stamp}]", 1)
before = LOG.read_bytes()
with open(LOG, "ab") as f:
    f.write(("\n" if not before.endswith(b"\n\n") else "") .encode() + entry.encode("utf-8"))
after = LOG.read_bytes()
crlf = after.count(bytes([13, 10]))
print(f"log.txt {len(before)} -> {len(after)} bytes; stamp {stamp}; earlier bytes unchanged "
      f"{after[:len(before)] == before}; prefix ok {hashlib.sha256(after[:20736]).hexdigest() == PREFIX}; "
      f"CRLF {crlf}")
