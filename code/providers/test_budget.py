"""Daily-cap counting and pacing (block 5d).

    python -B -I -m unittest discover -s code/providers -p "test_budget.py" -v      (from the repo root)
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers.budget import Pacer, live_calls_on  # noqa: E402


class Budget(unittest.TestCase):
    def test_counts_today_live_calls_and_skips_cache_hits(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "usage.jsonl"
            lines = [{"timestamp": "2026-12-13T01:00:00+00:00", "status": "ok", "cache_hit": False},
                     {"timestamp": "2026-12-13T02:00:00+00:00", "status": "failed", "cache_hit": False},
                     {"timestamp": "2026-12-13T03:00:00+00:00", "status": "cache_hit", "cache_hit": True},
                     {"timestamp": "2026-12-12T23:59:00+00:00", "cache_hit": False}]
            p.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
            self.assertEqual(live_calls_on(p, "2026-12-13"), 2)
            self.assertEqual(live_calls_on(p, "2026-12-12"), 1)

    def test_pacer_waits_the_remaining_interval(self):
        t = [100.0]
        waits = []
        pc = Pacer(30, sleep=lambda s: (waits.append(round(s, 2)), t.__setitem__(0, t[0] + s)), clock=lambda: t[0])
        pc.wait()
        t[0] += 0.5
        pc.wait()
        self.assertEqual(waits, [1.5])


if __name__ == "__main__":
    unittest.main()
