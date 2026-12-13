"""Block 5d step 1: columns and one example row of the tables the planner reads; brief file mapping; sample signals.
Read-only. Run: python -B -I docs/checks/planner_inputs_probe.py
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset  # noqa: E402
from extract.signals import request_signals  # noqa: E402

ds = Dataset()
for name, rows in (("ads", list(ds.ads.values())), ("ab_tests", ds.ab_rows), ("video_segment_metrics", list(ds.segments.values())),
                   ("deliveries", list(ds.deliveries.values())), ("case_scopes", list(ds.scopes.values()))):
    print(f"{name}: {len(rows)} rows; columns {list(rows[0].keys())}")
    print(f"   example: {json.dumps(rows[0], ensure_ascii=False, default=str)[:600]}")
print("ds.comparisons keys sample:", list(ds.comparisons.items())[:1])
briefs = sorted(p.stem for p in (ROOT / "dataset" / "campaign_briefs").glob("*.md"))
camps = Counter(r["campaign_id"] for r in ds.requests("marketing_requests.csv") + ds.requests("sample_marketing_requests.csv"))
print("campaign ids:", sorted(camps)[:40])
print("brief files:", briefs)
b = (ROOT / "dataset" / "campaign_briefs" / f"{briefs[0]}.md").read_text(encoding="utf-8")
print(f"brief {briefs[0]} ({len(b)} chars):\n{b[:1500]}")
smp = ds.requests("sample_marketing_requests.csv")
print("sample signals:", {r["case_id"]: request_signals(r) for r in smp if request_signals(r)})
print("ad_source values:", Counter(a.get("ad_source") for a in ds.ads.values()))
print("languages in scopes:", Counter(s.get("language") for s in ds.scopes.values()).most_common(8))
