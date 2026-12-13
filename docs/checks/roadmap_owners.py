"""Block 5a (D14): set every roadmap item's owner to kiro. Prints owner counts before and after.
Run: python -B -I docs/checks/roadmap_owners.py [--write]
"""
import re
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
RM = Path(__file__).resolve().parents[2] / "docs" / "roadmap.md"
OWNER = re.compile(r"Owner: ([^.]+)\.")
txt = RM.read_text(encoding="utf-8")
items = [ln for ln in txt.splitlines() if ln.startswith("- [")]
print("items:", len(items))
print("owners before:", dict(Counter(OWNER.findall(txt))))
print("items with no 'Owner:' field:", sum(1 for ln in items if "Owner:" not in ln))
new = OWNER.sub("Owner: kiro.", txt)
new = new.replace("Owners: `claude-code` or `kiro`; `user` marks a decision or setup only the user can do.",
                  "All items are owned by kiro (D14, block 5a). Item text records who did earlier work.")
print("owners after:", dict(Counter(OWNER.findall(new))))
if "--write" in sys.argv:
    RM.write_text(new, encoding="utf-8", newline="\n")
    print("written:", RM.name)
