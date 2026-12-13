"""Finalise D1, D3, D5 (output: docs/checks/finalise_output.txt).

Read-only. Reuses docs/checks/decisions.py (which reuses challenge.py; SQLite opened with mode=ro URIs).
No model API is called. Text-only creative verdicts; anything that needs vision is 'unknown'.
Run from repo root:  py -I docs/checks/finalise.py > docs/checks/finalise_output.txt
"""
import contextlib, importlib.util, io, os, re, sys
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")

STATUS = Counter()
spec = importlib.util.spec_from_file_location("dec", "docs/checks/decisions.py")
dec = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(dec)
ch = dec.ch
import scipy, scipy.optimize
_milp = dec.milp


def milp_tracked(*a, **k):
    r = _milp(*a, **k)
    STATUS[(r.status, r.message.split(".")[0][:60])] += 1
    if r.status != 0:
        raise RuntimeError(f"non-optimal MILP status {r.status}: {r.message}")
    return r


dec.milp = milp_tracked
SCORED, SAMPLE, SOUT, ADS, LIM, SC, SC_BY_CASE, D_BY_SC = dec.SCORED, dec.SAMPLE, dec.SOUT, ch.ADS, ch.LIM, ch.SC, ch.SC_BY_CASE, ch.D_BY_SC
SEG_BY, TCACHE, fundable, greedy, solve_milp, kind, num, show = ch.SEG_BY, dec.TCACHE, dec.fundable, dec.greedy, dec.solve_milp, dec.kind, dec.num, dec.show
ALL = SCORED + SAMPLE
SAMPLE_IDS = {r["case_id"] for r in SAMPLE}


def out(*a):
    print(*a)


def H(t):
    out("\n" + "=" * 78 + "\n" + t + "\n" + "=" * 78)


# ================================================================== TASK 1a
H("1a. Creative requirements in question text (rule-based extractor)")
REQ_PATTERNS = [
    ("placement-approval requirement", re.compile(r"requires the shipped creative to use ([^.?!]+)", re.I)),
    ("must-show / must-contain", re.compile(r"\b(?:must|has to|needs to) (?:show|display|contain|include|feature|keep) ([^.?!]+)", re.I)),
    ("explicit on-screen element", re.compile(r"\b(on-screen (?:price|wording|text|qualifier)[^.?!]*|opening frame[^.?!]*)", re.I)),
]
POINTER = re.compile(r"(what must be displayed[^.?!]*|on-screen wording must be retained|visual cue must survive[^.?!]*|keeps the required screen|"
                     r"inside the clearance|current (?:production|account) clearance|active inventory requirement|approved context|"
                     r"artwork clearance|what exactly should we keep visible)", re.I)
REVIEW_WORDS = re.compile(r"\b(creative|video|image|opening|frame|copy|shows?|on[- ]screen|visual|caption|cut|still|artwork|wording)\b", re.I)

REQS = defaultdict(list)       # case_id -> [(category, phrase)]
POINTERS = defaultdict(list)
SENT = re.compile(r"[^.?!]+[.?!]?")
for r in ALL:
    for sent in SENT.findall(r["question"]):
        if sent.strip().endswith("?"):
            continue          # a question asks for a requirement; it does not state one (pointer handled below)
        for cat, pat in REQ_PATTERNS:
            for m in pat.finditer(sent):
                REQS[r["case_id"]].append((cat, m.group(1).strip()))
    for m in POINTER.finditer(r["question"]):
        POINTERS[r["case_id"]].append(m.group(1).strip())
for cid in sorted(REQS, key=num):
    for cat, ph in REQS[cid]:
        out(f"  {cid:9s} [{cat}] \"{ph}\"{'  (sample)' if cid in SAMPLE_IDS else ''}")
out(f"\nquestion-text pointers to a requirement stated elsewhere (no content in the question): {len(POINTERS)} requests")
for cid in sorted(POINTERS, key=num):
    out(f"  {cid:9s} pointer: {POINTERS[cid]}")
review = [(r["case_id"], sorted({w.lower() for w in REVIEW_WORDS.findall(r["question"])})) for r in ALL
          if r["case_id"] not in REQS and REVIEW_WORDS.search(r["question"])]
out(f"\nmanual-review candidates (no requirement extracted, but creative-type words present): {len(review)}")
for cid, ws in sorted(review, key=lambda x: num(x[0])):
    out(f"  {cid}: {ws}")

# ================================================================== 1b
H("1b. Counts")
out(f"requests with >=1 extracted requirement: {len(REQS)} (scored {len([c for c in REQS if c not in SAMPLE_IDS])}, sample {len([c for c in REQS if c in SAMPLE_IDS])})")
out(f"requirements extracted: {sum(len(v) for v in REQS.values())}; by category: {dict(Counter(c for v in REQS.values() for c, _ in v))}")
AD_RE = re.compile(r"ad_\d+")
n_ad = sum(1 for v in REQS.values() for _, p in v if AD_RE.search(p))
out(f"requirements naming a specific ad_id: {n_ad}")

# ================================================================== verdict machinery (text only)
TEXT_HEADS = {"wording", "copy", "message", "caption", "headline", "line", "sentence", "text", "cta"}
VISUAL_HEADS = {"visual", "image", "close", "video", "footage", "shot", "frame", "scene", "storefront", "creative", "explainer",
                "artwork", "screen", "still", "view", "unboxing"}
STOP = {"the", "a", "an", "and", "or", "of", "to", "with", "use", "its", "for", "in", "on", "that", "up", "focused", "based"}


def stem(w):
    for suf in ("ing", "es", "ed", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def toks(t):
    return {stem(w) for w in re.findall(r"[a-z0-9]+", (t or "").lower())}


def classify(phrase):
    t = toks(phrase)
    has_t = bool({stem(w) for w in TEXT_HEADS} & t)
    has_v = bool({stem(w) for w in VISUAL_HEADS} & t)
    key = t - {stem(w) for w in TEXT_HEADS | VISUAL_HEADS | STOP}
    return ("mixed" if has_t and has_v else "text" if has_t else "visual"), key


def verdict(phrase, ad):
    kind_, key = classify(phrase)
    text = (ad["ad_copy"] or "") + " " + (ad["cta"] or "")
    cov = len(key & toks(text)) / len(key) if key else 0.0
    media = (ad["media_path"] or "").strip()
    if kind_ in ("visual", "mixed") and not media:
        return "fail", f"{ad['ad_id']}.media_path is empty (text-only ad) but the requirement is visual", kind_, cov
    if media:
        for p in media.splitlines():
            if p.strip() and not os.path.exists(os.path.join("dataset", p.strip())):
                return "unknown", f"media file missing: {p.strip()}", kind_, cov
    if kind_ == "text":
        if cov == 1.0:
            return "pass", f"{ad['ad_id']}.ad_copy/cta covers {round(cov,2)} of key terms {sorted(key)}", kind_, cov
        if cov == 0:
            return "fail", f"{ad['ad_id']}.ad_copy/cta contains none of key terms {sorted(key)}", kind_, cov
        return "unknown", f"partial text coverage {round(cov,2)}", kind_, cov
    if kind_ == "mixed":
        if cov == 0:
            return "fail", f"{ad['ad_id']}.ad_copy/cta contains none of the wording terms {sorted(key)}", kind_, cov
        return "unknown", f"wording coverage {round(cov,2)}; visual part needs a vision model", kind_, cov
    return "unknown", "visual-only requirement; no vision model configured", kind_, cov


def case_ads(req):
    """Candidate ads: campaign ads of this campaign with a delivery (<= as_of) in an eligible scope of the case."""
    ads = set()
    for c in TCACHE[req["case_id"]]:
        if c["elig"] == 1 and c["src"] == "campaign" and c["camp"] == req["campaign_id"]:
            ads.add(c["ad"])
    return sorted(ads, key=num)


# ================================================================== 1c
H("1c. The 9 requests where the ad_id tie rule funded an ad the gate rules out (from decisions_output.txt)")
nine = re.findall(r"^  (case_\d+): gate '", open("docs/checks/decisions_output.txt", encoding="utf-8").read(), re.M)
out(f"parsed from decisions_output.txt: {len(nine)} {nine}")
REQ_BY = {r["case_id"]: r for r in ALL}
for cid in nine:
    req = REQ_BY[cid]
    out(f"\n{cid} requirement(s): {REQS.get(cid)}")
    for ad_id in case_ads(req):
        a = ADS[ad_id]
        segs = []
        for s in SC_BY_CASE[cid]:
            for d in D_BY_SC[s["scope_id"]]:
                if d["ad_id"] == ad_id and d["delivery_date"] <= req["as_of"]:
                    segs += [f"{x['segment_report_id']}:{x['segment_start_ms']}-{x['segment_end_ms']}ms" for x in SEG_BY[d["delivery_id"]] if x["reported_on"] <= req["as_of"]]
        out(f"   {ad_id}: copy=\"{a['ad_copy']}\" | cta={a['cta']} | media={a['media_path'] or '-'} | segments={segs or 'none'}")

# ================================================================== 1d
H("1d. Creative verdict table (question-text requirements; text fields only)")
VERD = {}   # (case_id, ad_id) -> verdict
vc = Counter()
for cid in sorted(REQS, key=num):
    req = REQ_BY[cid]
    for ad_id in case_ads(req):
        vs = [verdict(ph, ADS[ad_id]) for _, ph in REQS[cid]]
        v = "fail" if any(x[0] == "fail" for x in vs) else "unknown" if any(x[0] == "unknown" for x in vs) else "pass"
        VERD[(cid, ad_id)] = v
        vc[v] += 1
        out(f"  {cid:9s} {ad_id:7s} {v:7s} [{vs[0][2]}] {vs[0][1]}")
out(f"verdict counts (request, ad) pairs: {dict(vc)}; pairs: {sum(vc.values())}")
out(f"requirement types: {dict(Counter(classify(p)[0] for v in REQS.values() for _, p in v))}")

H("1d-b. Supplementary: creative conditions in the date-selected ad_limits.reason (not question text)")
COND = re.compile(r"(only if [^.]+|requires? (?:a |the )?(?:visible|side-on|original)[^.]+|must be visible[^.]*|must see [^.]+|"
                  r"must fit the slot[^.]*|needs the [^.]+footage[^.]*|with the [^.]+ proposition visible|legible on screen)", re.I)
INDIV = re.compile(r"indivisible booking|no partial placement", re.I)
lim_cond_pairs, lim_cases, indiv_pairs = Counter(), set(), []
for r in ALL:
    for c in TCACHE[r["case_id"]]:
        if c["elig"] != 1 or c["src"] != "campaign":
            continue
        l = ch.eff_limit(c["scope"], c["ad"], r, "cutoff")
        if not l:
            continue
        if INDIV.search(l["reason"]):
            indiv_pairs.append((r["case_id"], c["ad"], c["scope"], l["limit_id"], l["max_spend_usd"]))
        m = COND.search(l["reason"])
        if m:
            lim_cases.add(r["case_id"])
            v = "fail" if not (ADS[c["ad"]]["media_path"] or "").strip() else "unknown"
            lim_cond_pairs[v] += 1
out(f"(request, ad, scope) rows whose selected limit reason states a creative condition: {sum(lim_cond_pairs.values())} in {len(lim_cases)} requests "
    f"(scored {len([c for c in lim_cases if c not in SAMPLE_IDS])}, sample {len([c for c in lim_cases if c in SAMPLE_IDS])}); text-only verdicts: {dict(lim_cond_pairs)}")
out(f"(info) rows whose selected limit reason says 'indivisible booking / no partial placement': {len(indiv_pairs)} in {len({x[0] for x in indiv_pairs})} requests")
cond_keys = set()
for r in ALL:
    for c in TCACHE[r["case_id"]]:
        l = ch.eff_limit(c["scope"], c["ad"], r, "cutoff") if c["elig"] == 1 else None
        if l and COND.search(l["reason"]): cond_keys.add((r["case_id"], c["ad"], c["scope"]))
out("   overlap between creative-condition rows and indivisible rows:", len(cond_keys & {(a, b, c) for a, b, c, _, _ in indiv_pairs}))
for x in sorted(cond_keys, key=lambda k: num(k[0]))[:4]:
    l = ch.eff_limit(x[2], x[1], REQ_BY[x[0]], "cutoff")
    out(f"   e.g. {x}: {l['limit_id']}: {l['reason'][:200]}")

# ================================================================== 1f gated solve
def gated_rows(req, rows, use_limit_conditions=False):
    keep, dropped = [], []
    for x in rows:
        v = VERD.get((req["case_id"], x["ad"]))
        if use_limit_conditions:
            l = ch.eff_limit(x["scope"], x["ad"], req, "cutoff")
            if l and COND.search(l["reason"]):
                v = "fail" if not (ADS[x["ad"]]["media_path"] or "").strip() else ("unknown" if v != "fail" else v)
        if v in ("fail", "unknown"):
            dropped.append((x["ad"], x["scope"], v))
        else:
            keep.append(x)
    return keep, dropped


def plan(req, null_cap="inf", gate=True, use_limit_conditions=False, solver="milp"):
    T = TCACHE[req["case_id"]]
    if kind(req) == "alternatives":
        return dec.solve_alternatives(req, dec.alt_options(req, T))
    rows = fundable(req, T, null_cap)
    if gate:
        rows, _ = gated_rows(req, rows, use_limit_conditions)
    return solve_milp(req, rows) if solver == "milp" else greedy(req, rows)


H("1f. Gated exact solver")
UNG = {r["case_id"]: plan(r, gate=False) for r in ALL}
GAT = {r["case_id"]: plan(r) for r in ALL}
def sample_ok(r, p):
    return p[0] == dec.norm(SOUT[r["case_id"]]["allocations_json"]) and abs(p[1] - float(SOUT[r["case_id"]]["unallocated_budget_usd"])) < 0.01
sm = [r["case_id"] for r in SAMPLE if sample_ok(r, GAT[r["case_id"]])]
out(f"samples matching sample_output.csv with gate: {len(sm)}/37; non-matching: {sorted(set(SAMPLE_IDS) - set(sm), key=num)}")
chg = [r["case_id"] for r in SCORED if GAT[r["case_id"]] != UNG[r["case_id"]]]
out(f"scored plans changed by the gate vs ungated: {len(chg)} {show(chg, 30)}")
nofund_gate = [r["case_id"] for r in SCORED if r["case_id"] in REQS and not GAT[r["case_id"]][0]]
out(f"scored requests where the gate leaves no fundable candidate (no allocation): {len(nofund_gate)} {show(nofund_gate, 30)}")
for cid in nine:
    out(f"   {cid}: ungated {UNG[cid][0]} -> gated {GAT[cid][0]}; verdicts {[(a, VERD.get((cid, a))) for a in case_ads(REQ_BY[cid])]}")
GAT_L = {r["case_id"]: plan(r, use_limit_conditions=True) for r in ALL}
sm_l = [r["case_id"] for r in SAMPLE if sample_ok(r, GAT_L[r["case_id"]])]
out(f"(supplementary) gate incl. limit-reason conditions: samples matching {len(sm_l)}/37; scored plans changed vs ungated: "
    f"{sum(1 for r in SCORED if GAT_L[r['case_id']] != UNG[r['case_id']])}; scored plans with no allocation: {sum(1 for r in SCORED if not GAT_L[r['case_id']][0])}")

# ================================================================== TASK 2
H("1g. Indivisible bookings ('No partial placement') in the gated exact plans")
viol = []
for cid, ad, sc, lid, price in indiv_pairs:
    if cid in SAMPLE_IDS: continue
    amt = sum(a[2] for a in GAT[cid][0] if a[0] == ad and a[1] == sc)
    if amt not in (0, price): viol.append((cid, ad, sc, lid, price, amt))
out(f"indivisible (request, ad, scope) rows in scored requests: {sum(1 for x in indiv_pairs if x[0] not in SAMPLE_IDS)}; "
    f"plans that book a partial amount: {len(viol)} {viol[:10]}")
out(f"requests with indivisible rows: {sorted({x[0] for x in indiv_pairs}, key=num)}")

H("2a. Solver library")
out("scipy version:", scipy.__version__)
out("scipy.optimize.milp module:", scipy.optimize.milp.__module__, "| file:", os.path.relpath(sys.modules[scipy.optimize.milp.__module__].__file__, os.path.dirname(scipy.__file__)))
H("2c. Determinism: run the gated exact pipeline twice on all 500")
run2 = {r["case_id"]: plan(r) for r in SCORED}
out("requests differing between run 1 and run 2:", sum(1 for r in SCORED if run2[r["case_id"]] != GAT[r["case_id"]]))
out("MILP result statuses observed (status, message):", dict(STATUS))
H("2d. Exact vs greedy after the gate")
agree, dis = 0, []
for r in SCORED:
    g = ([], round(float(r["budget_usd"]), 2)) if kind(r) == "alternatives" else plan(r, solver="greedy")
    if g == GAT[r["case_id"]]:
        agree += 1
    else:
        dis.append(r["case_id"])
out(f"agree: {agree}; disagree: {len(dis)} {dis}")
out(f"disagreements that are full-budget-alternative requests: {sum(1 for c in dis if kind(REQ_BY[c]) == 'alternatives')}")

# ================================================================== TASK 3
H("3a. Brief sentences about spend/budget limits")
CAPW = re.compile(r"\b(cap|caps|capped|limit|limits|maximum|per market|per region|per placement|per audience|per scope|no more than|at most|up to)\b", re.I)
SCOPEW = re.compile(r"\b(region|market|placement|scope|audience|city|state|area|each)\b", re.I)
SPENDW = re.compile(r"\b(spend|budget|usd|\$|allocation|media)\b", re.I)
briefs = {}
hits = []
for fn in sorted(os.listdir("dataset/campaign_briefs")):
    t = open(os.path.join("dataset/campaign_briefs", fn), encoding="utf-8").read()
    cid = re.search(r"campaign_\d+", t).group(0)
    briefs[cid] = (fn, t)
    for s in re.split(r"(?<=[.!?])\s+|\n", t):
        if CAPW.search(s):
            per_scope = bool(SCOPEW.search(s)) and bool(SPENDW.search(s))
            hits.append((fn, s.strip(), per_scope))
            out(f"  {fn:22s} per-scope-spend-wording={per_scope} | {s.strip()}")
out(f"matching sentences: {len(hits)}; of which mention both a scope word and a spend word: {sum(1 for h in hits if h[2])}")
H("3b. Brief total budget vs sum of request budgets")
for cid in sorted(briefs):
    fn, t = briefs[cid]
    m = re.search(r"\*\*Total budget\*\*\s*USD\s*([\d,\.]+)", t)
    tot = float(m.group(1).replace(",", "")) if m else None
    rs = [r for r in ALL if r["campaign_id"] == cid]
    s = sum(float(r["budget_usd"]) for r in rs)
    out(f"  {cid} {fn:22s} brief_total={tot} requests={len(rs)} sum_request_budgets={round(s,2)} max_request={max(float(r['budget_usd']) for r in rs)} ratio_sum_to_total={round(s/tot,2) if tot else None}")
H("3c. NULL-cap eligible scopes per campaign")
nullc = Counter()
for s in SC.values():
    if s["case_id"] and s["eligible"] == 1 and s["max_spend_usd"] is None:
        nullc[REQ_BY[s["case_id"]]["campaign_id"]] += 1
for cid in sorted(briefs):
    out(f"  {cid} {briefs[cid][0]:22s} null_cap_eligible_scopes={nullc.get(cid, 0)}")
out(f"total: {sum(nullc.values())} in {len(nullc)} campaigns")
H("3d/3e. D1 final numbers (gated exact pipeline)")
big, big_cases = 0, set()
for r in SCORED:
    if kind(r) == "alternatives":
        continue
    rows, _ = gated_rows(r, fundable(r, TCACHE[r["case_id"]]))
    tr = []
    greedy(r, rows, trace=tr)
    for row, amt, left in tr:
        if SC[row["scope"]]["max_spend_usd"] is None and amt >= 0.5 * left:
            big += 1; big_cases.add(r["case_id"])
out(f"NULL-cap allocations taking >=50% of the remaining budget: {big} in {len(big_cases)} requests")
out("   case_ids:", sorted(big_cases, key=num))
zero = {r["case_id"]: plan(r, null_cap="zero") for r in SCORED}
d1 = [r["case_id"] for r in SCORED if zero[r["case_id"]] != GAT[r["case_id"]]]
out(f"D1 plan changes, NULL=$0 vs NULL=no stated cap (gated pipeline): {len(d1)}; examples {show(d1)}")
out("\nDone.")
