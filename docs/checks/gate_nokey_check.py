"""Block 2b part 1, step 6: run the solver with the creative gate in its current state (no key) and compare with the
gate-free plans. Read-only on dataset/. Makes no API call when GROQ_API_KEY is unset (the gate refuses to build a provider).

Run: python -B -I docs/checks/gate_nokey_check.py
Writes docs/checks/gate_nokey_check_<UTC stamp>.txt (new file each run) and prints the same text.
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = Path.cwd()
STAMP = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
OUT = ROOT / "docs" / "checks" / f"gate_nokey_check_{STAMP}.txt"
if OUT.exists():
    sys.exit(f"refusing to overwrite {OUT.name}")
LINES = []


def out(*a):
    s = " ".join(str(x) for x in a)
    print(s)
    LINES.append(s)


sys.path.insert(0, str(ROOT / "code"))
spec = importlib.util.spec_from_file_location("fin", "docs/checks/finalise.py")
fin = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(fin)
dec, ch = fin.dec, fin.ch
from gate import SKIP_NO_KEY, CreativeGate, classify_requirement, gate_decision, keyword_coverage  # noqa: E402
from solver import solve_rows  # noqa: E402

SCORED, SAMPLE, SOUT, ADS, TCACHE = dec.SCORED, dec.SAMPLE, dec.SOUT, ch.ADS, dec.TCACHE
SAMPLE_IDS = {r["case_id"] for r in SAMPLE}
num, kind = dec.num, dec.kind
PHRASE = re.compile(r"no partial placement|indivisible", re.I)

out(f"clock (UTC): {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}")
out(f"GROQ_API_KEY set: {bool(os.environ.get('GROQ_API_KEY', '').strip())} (value never read or printed here)")

IROWS = {}
for r in SCORED + SAMPLE:
    for c in TCACHE[r["case_id"]]:
        if c["elig"] != 1 or c["src"] != "campaign" or c["camp"] != r["campaign_id"]:
            continue
        l = ch.eff_limit(c["scope"], c["ad"], r, "cutoff")
        if l and PHRASE.search(l["reason"]):
            IROWS[(r["case_id"], c["ad"], c["scope"])] = l["max_spend_usd"]


def plan(req, verdicts=None):
    if kind(req) == "alternatives":
        return dec.solve_alternatives(req, dec.alt_options(req, TCACHE[req["case_id"]]))
    rows = []
    for r in dec.fundable(req, TCACHE[req["case_id"]], "inf"):
        if verdicts is not None and verdicts.get((req["case_id"], r["ad"]), "pass") != "pass":
            continue
        rows.append(dict(r, indiv=IROWS.get((req["case_id"], r["ad"], r["scope"]))))
    return solve_rows(rows, dec.fnum(req["budget_usd"]), label=req["case_id"])


# ------------------------------------------------------------------ gate in its current state
gate = CreativeGate.from_environment()
out(f"gate status: {gate.summary()['status']}")
if gate.skipped:
    out(SKIP_NO_KEY)
PAIRS = []
for cid in sorted(fin.REQS, key=num):
    req = fin.REQ_BY[cid]
    phrases = [p for _, p in fin.REQS[cid]]
    ads = sorted(fin.case_ads(req), key=lambda a: (-max(keyword_coverage(p, ADS[a]["ad_copy"], ADS[a]["cta"])
                                                        for p in phrases), num(a)))   # ordering only
    for ad_id in ads:
        js = [(p, classify_requirement(p)[0], gate.judge(p, ADS[ad_id], case_id=cid)) for p in phrases]
        v = "fail" if any(j.verdict == "fail" for *_, j in js) else \
            "unknown" if any(j.verdict == "unknown" for *_, j in js) else "pass"
        PAIRS.append((cid, ad_id, v, js))
VER = {(c, a): v for c, a, v, _ in PAIRS}
types = Counter(classify_requirement(p)[0] for v in fin.REQS.values() for _, p in v)
req_scored = [c for c in fin.REQS if c not in SAMPLE_IDS]
req_sample = [c for c in fin.REQS if c in SAMPLE_IDS]
tm_pairs = [(c, a) for c, a, _, js in PAIRS if any(t in ("text", "mixed") for _, t, _ in js)]
out(f"requests with a creative requirement: {len(fin.REQS)} (scored {len(req_scored)}, sample {len(req_sample)})")
out(f"requirements: {sum(len(v) for v in fin.REQS.values())}; by type: {dict(types)}")
out(f"(request, ad) pairs: {len(PAIRS)}; pairs with a text or mixed requirement: {len(tm_pairs)}")
out(f"verdicts: {dict(Counter(v for _, _, v, _ in PAIRS))}; gate decisions: "
    f"{dict(Counter(gate_decision(v) for _, _, v, _ in PAIRS))}")
out(f"live calls: {gate.calls}; cache hits: {gate.cache_hits}; quote rejections: {gate.quote_rejections}")

# ------------------------------------------------------------------ plans
FREE = {r["case_id"]: plan(r) for r in SCORED + SAMPLE}
GATED = {r["case_id"]: plan(r, VER) for r in SCORED + SAMPLE}
saved_after = {x["case_id"]: x for x in json.loads((ROOT / "docs/checks/plans_after_fixA.json").read_text(encoding="utf-8"))}
same_as_saved = all(
    [(a["ad_id"], a["scope_id"], a["allocation_usd"]) for a in saved_after[c]["allocations"]] == [list(x) for x in FREE[c][0]]
    or [(a["ad_id"], a["scope_id"], a["allocation_usd"]) for a in saved_after[c]["allocations"]] == FREE[c][0]
    for c in saved_after)
out(f"gate-free plans equal docs/checks/plans_after_fixA.json for all 500 scored requests: {same_as_saved}")
chg = sorted([r["case_id"] for r in SCORED if GATED[r["case_id"]] != FREE[r["case_id"]]], key=num)
out(f"scored plans that change vs the gate-free plans: {len(chg)} {chg}")
for c in chg:
    out(f"   {c}: gate-free {FREE[c][0]} -> gated {GATED[c][0]} unallocated {GATED[c][1]}")
nof = sorted([r["case_id"] for r in SCORED if not GATED[r["case_id"]][0]], key=num)
nof_free = sorted([r["case_id"] for r in SCORED if not FREE[r["case_id"]][0]], key=num)
out(f"scored requests left with no allocation (gated): {len(nof)} {nof}")
out(f"   of which already empty without the gate: {len(nof_free)} {nof_free}")
sm = [r["case_id"] for r in SAMPLE if GATED[r["case_id"]][0] == dec.norm(SOUT[r["case_id"]]["allocations_json"])
      and abs(GATED[r["case_id"]][1] - float(SOUT[r["case_id"]]["unallocated_budget_usd"])) < 0.01]
out(f"sample matches (gated): {len(sm)} of {len(SAMPLE)}")
if len(sm) < len(SAMPLE):
    out("sample failures:", [r["case_id"] for r in SAMPLE if r["case_id"] not in sm])
out("")
out("WARNING: the final 500-row run must not happen in this state. With no GROQ_API_KEY every text and mixed")
out("requirement is unknown, so the gate excludes those ads from funding by rule, not by judgement. The run entry")
out("point (code/main.py) refuses to run in this state.")
OUT.write_text("\n".join(LINES) + "\n", encoding="utf-8", newline="\n")
print(f"\nwritten: {OUT.relative_to(ROOT).as_posix()}")
