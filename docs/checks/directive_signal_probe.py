"""Block 4: measure candidate directive-signal patterns on the question text of all 537 requests (read-only).

Prints, per pattern, how many scored and sample requests match and three example sentences. No API call.
Run: python -B -I docs/checks/directive_signal_probe.py   (writes docs/checks/directive_signal_probe_<stamp>.txt)
"""
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
from evidence import Dataset  # noqa: E402

STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"directive_signal_probe_{STAMP}.txt"
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


PATTERNS = {
    "per_ad_value ($ ... per ... ad_N)": r"\$\d+(?:\.\d+)?[^.;?]{0,60}\bper\b[^.;?]{0,60}\bad_\d+|\bad_\d+[^.;?]{0,60}\$\d+(?:\.\d+)?[^.;?]{0,30}\bper\b",
    "per_unit_value (per qualifying unit/order)": r"\$\d+(?:\.\d+)?\s+per\s+(?:qualifying\s+)?(?:unit|order|signup|install|lead|booking)",
    "full_budget_alternatives": r"full-budget alternatives",
    "extra_gate (only if / both checks / at least N%)": r"\bonly if\b|\bboth\b[^.?]{0,40}\bcheck|\bat least\s+\d+(?:\.\d+)?\s*%|>=\s*\d+|\bno (?:more|less) than\s+\d+(?:\.\d+)?\s*%",
    "test_price ($ test / per arm / fee)": r"\$\d+(?:\.\d+)?[^.;?]{0,40}\b(?:test|per arm|each arm|fee|setup)\b|\b(?:test|arm|fee)\b[^.;?]{0,40}\$\d+(?:\.\d+)?",
    "ordering (rank / order / prefer / first)": r"\b(?:rank|ordered|in order of|prefer|prioriti[sz]e|before funding|fund first|tie)\b",
    "effective date in text": r"published and effective on \d{4}-\d{2}-\d{2}|effective (?:on|from) \d{4}-\d{2}-\d{2}",
    "named record id (delivery_/report/limit/ab-test)": r"\b(?:delivery|outcome-report|secondary-report|ad-limit|ab-test|video-segment)_\d+\b",
    "any $ amount": r"\$\d",
}
SENT = re.compile(r"[^.?!]+[.?!]?")
ds = Dataset()
scored, sample = ds.requests("marketing_requests.csv"), ds.requests("sample_marketing_requests.csv")
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
for name, pat in PATTERNS.items():
    rx = re.compile(pat, re.I)
    s_hits = [r for r in scored if rx.search(r["question"])]
    m_hits = [r for r in sample if rx.search(r["question"])]
    out(f"\n{name}: scored {len(s_hits)}, sample {len(m_hits)}")
    for r in (m_hits[:2] + s_hits[:2]):
        sent = next((s.strip() for s in SENT.findall(r["question"]) if rx.search(s)), "")
        out(f"   {r['case_id']}: {sent[:200]}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
