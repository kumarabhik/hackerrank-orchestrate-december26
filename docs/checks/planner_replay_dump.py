"""Block 5d-final: print the cached raw planner replies for named cases of a trace folder, rebuilding each prompt that
was sent (planner-v3 prompt plus the feedback from the stored reasons). Provider live_call_cap 0: no live call;
a prompt not in the cache is reported as a miss. Prints only sentences that contain the numbers asked for.
Run: python -B -I docs/checks/planner_replay_dump.py code/traces/runs/<stamp> case_07:143 case_20:87
"""
import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from planner.replay import cached_attempts  # noqa: E402

folder = ROOT / sys.argv[1]
for arg in sys.argv[2:]:
    cid, _, nums = arg.partition(":")
    trace = json.loads((folder / f"{cid}.json").read_text(encoding="utf-8"))
    for k, (text, hit) in enumerate(cached_attempts(trace)):
        print(f"{cid} attempt {k + 1}: cache hit {hit}")
        if text is None:
            continue
        for n in nums.split(","):
            for sent in re.split(r"(?<=[.;])\s+|\\n|\",\"", text):
                if re.search(rf"(?<![\w.]){re.escape(n)}(?![\d])", sent):
                    print(f"   [{n}] {sent.strip()[:300]}")
