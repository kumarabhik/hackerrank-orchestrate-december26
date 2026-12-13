"""Block 4f step 8: which unfinished stage each PENDING verdict on the 500-row draft waits on.

Stage rules (stated, from code, no guess):
- planner text (S5): the evaluator's PENDING trigger (question asks for a test or creative change; creative
  recommendations and comparisons are empty) - every PENDING case has it by construction;
- creative gate (S2a): the question states any creative requirement (gate/requirements.py); text and mixed pairs need
  the model, visual-only pairs are unknown by rule and excluded from funding; the drafts are gate-free, so these
  allocations are not yet gated (first run of this script counted only text/mixed, 11; corrected to all, block 4f);
- directive extraction (S4): the question fires a directive signal (extract/signals.request_signals);
- media (S6): the question states a visual or mixed creative requirement, or names a visual element
  (video, image, opening, frame, scene, visual, footage, still, close-up).
The same stage tests are applied to PASS cases, because a PASS can still depend on an unfinished stage.
Also confirms that the evaluator's shared-cap check (E8) ran on every shared-cap request.
Run: python -B -I docs/checks/pending_breakdown.py <draft.csv>   Writes docs/checks/pending_breakdown_<stamp>.txt.
"""
import csv
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "code"))
sys.path.insert(0, str(ROOT / "code" / "evaluation"))
from evaluator import evaluate  # noqa: E402
from evidence import Dataset  # noqa: E402
from extract.signals import request_signals  # noqa: E402
from gate import classify_requirement  # noqa: E402
from gate.requirements import extract_requirements  # noqa: E402

csv.field_size_limit(10 ** 9)
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"pending_breakdown_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(s=""):
    print(s)
    LINES.append(str(s))


MEDIA_WORDS = re.compile(r"\b(?:video|image|opening|frame|scene|visual|footage|still|close-up)\b", re.I)


def stages(req):
    kinds = [classify_requirement(p)[0] for _, p in extract_requirements(req["question"])]
    s = []
    if kinds:
        s.append("creative gate (S2a)")      # text/mixed pairs need the model; visual-only pairs are unknown by rule
    if request_signals(req):
        s.append("directive extraction (S4)")
    if any(k in ("visual", "mixed") for k in kinds) or MEDIA_WORDS.search(req["question"]):
        s.append("media (S6)")
    return s


draft = Path(sys.argv[1])
with open(draft, encoding="utf-8", newline="") as f:
    rows = list(csv.DictReader(f))
ds = Dataset()
reqs = {r["case_id"]: r for r in ds.requests("marketing_requests.csv")}
verdicts = {r["case_id"]: evaluate(ds, reqs[r["case_id"]], r) for r in rows}
out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}; draft: {draft.name}")
tot = Counter(v.verdict for v in verdicts.values())
out(f"verdicts: PASS {tot['PASS']}, PENDING {tot['PENDING']}, WARN {tot['WARN']}, FAIL {tot['FAIL']}")
for label in ("PENDING", "PASS"):
    cases = [c for c, v in verdicts.items() if v.verdict == label]
    cnt = Counter()
    only = Counter()
    for c in cases:
        s = (["planner text (S5)"] if label == "PENDING" else []) + stages(reqs[c])
        cnt.update(s)
        only[" + ".join(s) if s else "none"] += 1
    out(f"\n{label} cases: {len(cases)}; count per pending stage (a case can wait on several):")
    for k in ("planner text (S5)", "creative gate (S2a)", "directive extraction (S4)", "media (S6)"):
        out(f"   {k:28s} {cnt[k]}")
    out(f"   combinations: {dict(sorted(only.items(), key=lambda kv: -kv[1]))}")
e8 = [(c, next((s for s in v.steps if s.startswith("E8")), None)) for c, v in verdicts.items()]
e8_ran = [(c, s) for c, s in e8 if s]
out(f"\nE8 shared-cap check ran on {len(e8_ran)} requests; over the cap: {sum(1 for _, s in e8_ran if s.endswith('OVER'))}")
for c, s in e8_ran[:3]:
    out(f"   {c}: {s}")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
