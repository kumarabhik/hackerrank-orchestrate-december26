"""Dataset verification for the design phase (docs/VERIFICATION.md).

Read-only. Derives everything from dataset/ files; contains no case answers.
Run from repo root:  py -I docs/checks/verify_dataset.py > docs/checks/verify_output.txt
"""
import csv, glob, hashlib, json, os, re, sqlite3, subprocess, sys
from collections import Counter, defaultdict

csv.field_size_limit(10**9)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DS = os.path.join(ROOT, "dataset")


def out(*a):
    print(*a)


def H(title):
    out("\n" + "=" * 78 + "\n" + title + "\n" + "=" * 78)


def db(name):
    return sqlite3.connect(os.path.join(DS, name + ".sqlite"))


def rows(name, sql="", *args):
    c = db(name)
    cur = c.execute(sql or f"select * from {name}", args)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur]


def read_csv(fn):
    with open(os.path.join(DS, fn), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def fnum(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- load
SCOPES = {r["scope_id"]: r for r in rows("case_scopes")}
ADS = {r["ad_id"]: r for r in rows("ads")}
DELIV = {r["delivery_id"]: r for r in rows("delivery_report")}
OUTC = rows("outcome_reports")
SEC = rows("secondary_reports")
LIMITS = rows("ad_limits")
ABT = rows("ab_tests")
SEG = rows("video_segment_metrics")
SCORED = read_csv("marketing_requests.csv")
SAMPLE = read_csv("sample_marketing_requests.csv")
SAMPLE_OUT = {r["case_id"]: r for r in read_csv("sample_output.csv")}

OUT_BY_DEL = defaultdict(list)
for r in OUTC:
    OUT_BY_DEL[r["delivery_id"]].append(r)
SEC_BY_DEL = defaultdict(list)
for r in SEC:
    SEC_BY_DEL[r["delivery_id"]].append(r)
DEL_BY_SCOPE = defaultdict(list)
for d in DELIV.values():
    DEL_BY_SCOPE[d["scope_id"]].append(d)
SCOPES_BY_CASE = defaultdict(list)
for s in SCOPES.values():
    if s["case_id"]:
        SCOPES_BY_CASE[s["case_id"]].append(s)
LIM_BY_KEY = defaultdict(list)
for l in LIMITS:
    LIM_BY_KEY[(l["scope_id"], l["ad_id"])].append(l)

# ================================================================ A
H("A1. dataset/ files: size and sha256 (identical hashes grouped)")
by_hash = defaultdict(list)
all_files = []
for p in sorted(glob.glob(os.path.join(DS, "**", "*"), recursive=True)):
    if os.path.isfile(p):
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()
        rel = os.path.relpath(p, DS).replace("\\", "/")
        all_files.append((rel, os.path.getsize(p), h))
        by_hash[h].append(rel)
for rel, size, h in all_files:
    if not rel.startswith("media/"):
        out(f"{rel:45s} {size:>9d}  {h}")
media_files = [f for f in all_files if f[0].startswith("media/")]
out(f"media/: {len(media_files)} files, {sum(f[1] for f in media_files)} bytes (hashes in duplicate check below)")
dups = {h: v for h, v in by_hash.items() if len(v) > 1}
out(f"Duplicate-hash groups: {len(dups)}")
for h, v in dups.items():
    out(f"  {h[:16]}…  {v}")

H("A2. SQLite schemas, row counts, constraints")
sqlite_files = sorted(glob.glob(os.path.join(DS, "*.sqlite")))
out(f"SQLite files found: {len(sqlite_files)}")
for p in sqlite_files:
    c = sqlite3.connect(p)
    for name, sql in c.execute("select name, sql from sqlite_master where type in ('table','index') and sql is not null"):
        n = c.execute(f'select count(*) from "{name}"').fetchone()[0] if sql.upper().startswith("CREATE TABLE") else "-"
        out(f"\n--- {os.path.basename(p)} :: {name}  rows={n}")
        out(re.sub(r"\s+", " ", sql))
        out("  CHECK constraints:", len(re.findall(r"CHECK\s*\(", sql, re.I)),
            "| UNIQUE:", re.findall(r"UNIQUE\s*\([^)]*\)", sql, re.I),
            "| PK:", re.findall(r"PRIMARY KEY\s*\([^)]*\)", sql, re.I) or ("inline" if "PRIMARY KEY" in sql else "none"))
named = ["ab_tests", "ad_limits", "ads", "case_scopes", "delivery_report", "outcome_reports",
         "secondary_reports", "video_segment_metrics"]
present = [os.path.basename(p)[:-7] for p in sqlite_files]
out("\nSQLite files named in problem_statement 'Files Provided':", len(named), named)
out("Missing vs named:", sorted(set(named) - set(present)), "| extra:", sorted(set(present) - set(named)))

H("A3. Campaign briefs")
briefs = {}
for p in sorted(glob.glob(os.path.join(DS, "campaign_briefs", "*.md"))):
    t = open(p, encoding="utf-8").read()
    m = re.search(r"campaign_\d+", t)
    briefs[m.group(0) if m else None] = (os.path.basename(p), t)
out(f"brief files: {len(briefs)}; unique campaign_ids: {len([k for k in briefs if k])}")
req_camps = {r["campaign_id"] for r in SCORED + SAMPLE}
out("campaign_ids in requests:", len(req_camps), "| without brief:", sorted(req_camps - set(briefs)),
    "| briefs unused:", sorted(set(briefs) - req_camps))

H("A4. Media paths")
media_set = {f[0][len("media/"):] for f in media_files}
missing, referenced, multi_path_ads = [], set(), []
for a in ADS.values():
    paths = [p.strip().replace("\\", "/") for p in (a["media_path"] or "").splitlines() if p.strip()]
    if len(paths) > 1:
        multi_path_ads.append((a["ad_id"], len(paths)))
    for mp in paths:
        mp = mp[len("media/"):] if mp.startswith("media/") else mp
        if mp in media_set:
            referenced.add(mp)
        else:
            missing.append((a["ad_id"], mp))
out(f"ads with media_path: {sum(1 for a in ADS.values() if a['media_path'])} / {len(ADS)}; empty media_path: "
    f"{[a['ad_id'] for a in ADS.values() if not a['media_path']]}")
out(f"missing files: {len(missing)} {missing[:10]}")
orph = sorted(media_set - referenced)
out(f"orphan media files (not referenced by any ad): {len(orph)} {orph[:10]}")
ext = Counter(os.path.splitext(m)[1].lower() for m in media_set)
out("media by extension:", dict(ext))
out("ads whose media_path is a newline-separated list (carousel/multi-image):", multi_path_ads)
ad_media_kind = Counter()
for a in ADS.values():
    p = (a["media_path"] or "").lower()
    ad_media_kind[(a["ad_source"], "video" if ".mp4" in p else "image" if ".jpg" in p else "none")] += 1
out("ads by (source, media kind):", dict(ad_media_kind))
share = Counter()
for a in ADS.values():
    for p in (a["media_path"] or "").splitlines():
        if p.strip():
            share[p.strip()] += 1
out("media files referenced by >1 ad:", [(k, v) for k, v in share.items() if v > 1][:12])

H("A5. Referential integrity (orphan counts)")
out("delivery.scope_id not in case_scopes:", sum(d["scope_id"] not in SCOPES for d in DELIV.values()))
out("delivery.ad_id not in ads:", sum(d["ad_id"] not in ADS for d in DELIV.values()))
for nm, tbl in [("outcome_reports", OUTC), ("secondary_reports", SEC), ("video_segment_metrics", SEG), ("ab_tests", ABT)]:
    out(f"{nm}.delivery_id not in delivery_report:", sum(r["delivery_id"] not in DELIV for r in tbl))
out("ad_limits.scope_id not in case_scopes:", sum(l["scope_id"] not in SCOPES for l in LIMITS))
out("ad_limits.ad_id not in ads:", sum(l["ad_id"] not in ADS for l in LIMITS))
nodel = sum(1 for l in LIMITS if not any(d["ad_id"] == l["ad_id"] for d in DEL_BY_SCOPE[l["scope_id"]]))
out("ad_limits (scope, ad) pairs with no delivery of that ad in that scope:", nodel)
cross = sum(1 for d in DELIV.values() if SCOPES[d["scope_id"]]["case_id"] is None and ADS[d["ad_id"]]["ad_source"] == "campaign")
out("campaign-ad deliveries in peer scopes:", cross,
    "| peer-ad deliveries in client scopes:",
    sum(1 for d in DELIV.values() if SCOPES[d["scope_id"]]["case_id"] and ADS[d["ad_id"]]["ad_source"] == "peer"))

H("A6. Request coverage")
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    ids = [r["case_id"] for r in R]
    out(f"{nm}: rows={len(R)} unique case_ids={len(set(ids))} "
        f"without any case_scopes row={[c for c in ids if c not in SCOPES_BY_CASE]}")
    out(f"   without an eligible scope={len([c for c in ids if not any(s['eligible'] for s in SCOPES_BY_CASE[c])])}")
sid, cid = {r["case_id"] for r in SAMPLE}, {r["case_id"] for r in SCORED}
nums = sorted(int(c.split("_")[1]) for c in cid)
out("sample∩scored case_ids:", sorted(sid & cid), "| scored id range:", nums[0], "-", nums[-1],
    "| sample ids outside 01-35:", sorted(c for c in sid if int(c.split('_')[1]) > 35))
out("sample case_ids present in sample_output:", len(sid & set(SAMPLE_OUT)), "/", len(sid))
case_ids_in_scopes = set(SCOPES_BY_CASE)
out("case_ids in case_scopes not in either request file:", len(case_ids_in_scopes - sid - cid))

H("A7. Vocabulary")
events = {r["event"] for r in OUTC}
metrics = {r["metric"] for r in SEC}
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    out(f"{nm}: success_event not in outcome_reports.event:", sorted({r['success_event'] for r in R} - events))
    out(f"{nm}: secondary_metric not in secondary_reports.metric:", sorted({r['secondary_metric'] for r in R} - metrics))
    out(f"{nm}: objectives:", dict(Counter(r["objective"] for r in R)),
        "| operators:", dict(Counter(r["secondary_operator"] for r in R)))
# per-request: is the success_event actually reported in the case's scopes?
def case_events(case_id):
    ev, mt = set(), set()
    for s in SCOPES_BY_CASE[case_id]:
        for d in DEL_BY_SCOPE[s["scope_id"]]:
            ev |= {o["event"] for o in OUT_BY_DEL[d["delivery_id"]]}
            mt |= {o["metric"] for o in SEC_BY_DEL[d["delivery_id"]]}
    return ev, mt
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    ne = [r["case_id"] for r in R if r["success_event"] not in case_events(r["case_id"])[0]]
    nm2 = [r["case_id"] for r in R if r["secondary_metric"] not in case_events(r["case_id"])[1]]
    out(f"{nm}: requests whose success_event never appears in their own scopes: {len(ne)} {ne[:12]}")
    out(f"{nm}: requests whose secondary_metric never appears in their own scopes: {len(nm2)} {nm2[:12]}")
md = Counter(r["measurement_definition"] is not None for r in OUTC)
out("outcome_reports with measurement_definition set:", md[True], "of", len(OUTC))
md_peer = sum(1 for r in OUTC if r["measurement_definition"] and SCOPES[DELIV[r["delivery_id"]]["scope_id"]]["case_id"] is None)
out("   of which on peer-scope deliveries:", md_peer)

# ================================================================ B
H("B1/B2. outcome_reports snapshots and pending")
grp = defaultdict(list)
for r in OUTC:
    grp[(r["delivery_id"], r["event"])].append(r)
multi = {k: v for k, v in grp.items() if len(v) > 1}
out("(delivery, event) pairs:", len(grp), "| with >1 snapshot:", len(multi))
pending = [r for r in OUTC if r["count"] is None]
out("rows with count NULL:", len(pending), "| of which settles_on set:", sum(1 for r in pending if r["settles_on"]))
out("rows with settles_on set and non-null count (should be 0):", sum(1 for r in OUTC if r["settles_on"] and r["count"] is not None))
# per request: latest<=as_of vs earliest
def snapshot_stats(R, table_groups, valkey):
    differ, total, null_after_settle = 0, 0, 0
    for req in R:
        a = req["as_of"]
        for s in SCOPES_BY_CASE[req["case_id"]]:
            for d in DEL_BY_SCOPE[s["scope_id"]]:
                for k, v in table_groups.get(d["delivery_id"], {}).items():
                    vis = sorted([x for x in v if x["reported_on"] <= a], key=lambda x: x["reported_on"])
                    if len(v) > 1 and vis:
                        total += 1
                        if vis[-1][valkey] != sorted(v, key=lambda x: x["reported_on"])[0][valkey]:
                            differ += 1
                    if vis and vis[-1][valkey] is None and vis[-1]["settles_on"] and vis[-1]["settles_on"] <= a:
                        null_after_settle += 1
    return total, differ, null_after_settle
og = defaultdict(lambda: defaultdict(list))
for r in OUTC:
    og[r["delivery_id"]][r["event"]].append(r)
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    t, dif, nas = snapshot_stats(R, og, "count")
    out(f"{nm}: request-visible multi-snapshot series={t}; latest<=as_of differs from earliest={dif}; "
        f"latest visible is NULL although settles_on<=as_of={nas}")
out("all multi-snapshot outcome series, earliest vs latest count differ:",
    sum(1 for v in multi.values() if sorted(v, key=lambda x: x['reported_on'])[0]['count'] != sorted(v, key=lambda x: x['reported_on'])[-1]['count']))

H("B3. secondary_reports snapshots")
sg = defaultdict(lambda: defaultdict(list))
for r in SEC:
    sg[r["delivery_id"]][r["metric"]].append(r)
sgrp = [v for d in sg.values() for v in d.values()]
out("(delivery, metric) pairs:", len(sgrp), "| with >1 snapshot:", sum(1 for v in sgrp if len(v) > 1))
out("rows numerator NULL:", sum(r["numerator"] is None for r in SEC), "| NULL with settles_on:",
    sum(1 for r in SEC if r["numerator"] is None and r["settles_on"]),
    "| NULL numerator AND NULL settles_on:", sum(1 for r in SEC if r["numerator"] is None and not r["settles_on"]))
out("rows denominator NULL:", sum(r["denominator"] is None for r in SEC), "| denominator 0:", sum(r["denominator"] == 0 for r in SEC))
out("window_days:", dict(sorted(Counter(r["window_days"] for r in SEC).items())))
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    t, dif, nas = snapshot_stats(R, sg, "numerator")
    out(f"{nm}: request-visible multi-snapshot series={t}; latest<=as_of differs from earliest={dif}; stale-null={nas}")

H("B4. ad_limits")
out("rows:", len(LIMITS), "| effective_on > reported_on:", sum(l["effective_on"] > l["reported_on"] for l in LIMITS),
    "| effective_on < reported_on:", sum(l["effective_on"] < l["reported_on"] for l in LIMITS))
out("max_spend only:", sum(l["max_spend_usd"] is not None and l["remaining_capacity"] is None for l in LIMITS),
    "| capacity only:", sum(l["max_spend_usd"] is None and l["remaining_capacity"] is not None for l in LIMITS),
    "| both:", sum(l["max_spend_usd"] is not None and l["remaining_capacity"] is not None for l in LIMITS),
    "| max_spend = 0:", sum(l["max_spend_usd"] == 0 for l in LIMITS))
out("(scope, ad) keys:", len(LIM_BY_KEY), "| keys with >1 limit row:", sum(1 for v in LIM_BY_KEY.values() if len(v) > 1))
cap_reasons = Counter(l["reason"][:110] for l in LIMITS if l["remaining_capacity"] is not None)
out("reason text on rows with remaining_capacity (top 8):")
for k, v in cap_reasons.most_common(8):
    out(f"   {v:3d}  {k}")
unit_words = Counter()
for l in LIMITS:
    if l["remaining_capacity"] is not None:
        t = l["reason"].lower()
        for w in ["unit", "kit", "order", "slot", "seat", "stock", "capacity", "$", "usd", "dollar", "spend", "guide", "demo", "appointment"]:
            if w in t:
                unit_words[w] += 1
out("capacity-row reason keyword counts:", dict(unit_words))
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    eff_after = rep_after = vis = 0
    for req in R:
        sids = {s["scope_id"] for s in SCOPES_BY_CASE[req["case_id"]]}
        for l in LIMITS:
            if l["scope_id"] in sids:
                vis += 1
                eff_after += l["effective_on"] > req["as_of"]
                rep_after += l["reported_on"] > req["as_of"]
    out(f"{nm}: limits on the request's scopes={vis}; effective_on > as_of={eff_after}; reported_on > as_of={rep_after}")

H("B5. case_scopes")
out("total:", len(SCOPES), "| eligible=0:", sum(s["eligible"] == 0 for s in SCOPES.values()),
    "| eligible=1:", sum(s["eligible"] == 1 for s in SCOPES.values()),
    "| peer (case_id NULL):", sum(s["case_id"] is None for s in SCOPES.values()))
out("max_spend_usd = 0:", sum(s["max_spend_usd"] == 0 for s in SCOPES.values()),
    "| eligible with NULL max_spend:", sum(1 for s in SCOPES.values() if s["eligible"] == 1 and s["max_spend_usd"] is None),
    "| ineligible with non-NULL max_spend:", sum(1 for s in SCOPES.values() if s["eligible"] == 0 and s["max_spend_usd"] is not None))
out("scope_id is PRIMARY KEY -> one case_id per scope_id by construction. Duplicate attribute-tuples across cases:")
sig = Counter((s["country"], s["region"], s["audience"], s["platform"], s["channel"], s["os"], s["language"], s["age_band"])
              for s in SCOPES.values() if s["case_id"])
out("   attribute tuples reused by >1 client scope:", sum(1 for v in sig.values() if v > 1))
# same case, same visible attributes, different eligibility  (the "city name alone" trap)
trap = 0
for c, ss in SCOPES_BY_CASE.items():
    g = defaultdict(set)
    for s in ss:
        g[(s["region"], s["os"], s["platform"])].add(s["eligible"])
    trap += sum(1 for v in g.values() if len(v) > 1)
out("   within-case (region, os, platform) groups mixing eligible and ineligible scopes:", trap)

# ================================================================ C
def latest(snaps, as_of):
    vis = [x for x in snaps if x["reported_on"] <= as_of]
    return max(vis, key=lambda x: (x["reported_on"], x.get("report_id", ""))) if vis else None


def effective_limit(scope_id, ad_id, as_of):
    vis = [l for l in LIM_BY_KEY.get((scope_id, ad_id), []) if l["reported_on"] <= as_of and l["effective_on"] <= as_of]
    return max(vis, key=lambda l: (l["effective_on"], l["reported_on"])) if vis else None


def candidates(req):
    """(ad, scope) table built only from the request row and the databases."""
    a, case = req["as_of"], req["case_id"]
    ov, ic = fnum(req["outcome_value_usd"]), fnum(req["incentive_cost_usd"]) or 0.0
    lim, op = fnum(req["secondary_limit_pct"]), req["secondary_operator"]
    table = []
    for s in SCOPES_BY_CASE[case]:
        by_ad = defaultdict(list)
        for d in DEL_BY_SCOPE[s["scope_id"]]:
            if d["delivery_date"] <= a:
                by_ad[d["ad_id"]].append(d)
        for ad_id, ds in by_ad.items():
            ad = ADS[ad_id]
            spend = sum(d["spend_usd"] for d in ds)
            outs, prim_status, oref = 0, "confirmed", []
            num = den = 0
            sec_status, sref = "confirmed", []
            for d in ds:
                o = latest([x for x in OUT_BY_DEL[d["delivery_id"]] if x["event"] == req["success_event"]], a)
                if o is None:
                    prim_status = "unavailable"
                elif o["count"] is None:
                    prim_status = "pending" if prim_status == "confirmed" else prim_status
                else:
                    outs += o["count"]; oref.append(o["report_id"])
                r2 = latest([x for x in SEC_BY_DEL[d["delivery_id"]] if x["metric"] == req["secondary_metric"]], a)
                if r2 is None:
                    sec_status = "unavailable"
                elif r2["numerator"] is None:
                    sec_status = "pending" if sec_status == "confirmed" else sec_status
                elif not r2["denominator"]:
                    sec_status = "unavailable"
                else:
                    num += r2["numerator"]; den += r2["denominator"]; sref.append(r2["report_id"])
            cpo = round(spend / outs, 2) if outs and prim_status == "confirmed" else None
            net = round(outs * ov - spend - ic, 2) if ov is not None and prim_status == "confirmed" else None
            rate = round(num / den * 100, 2) if den and sec_status == "confirmed" else None
            meets = None
            if rate is not None:
                meets = rate <= lim if op == "<=" else rate >= lim
            L = effective_limit(s["scope_id"], ad_id, a)
            caps = [c for c in [s["max_spend_usd"], L["max_spend_usd"] if L else None] if c is not None]
            table.append(dict(ad=ad_id, scope=s["scope_id"], eligible=s["eligible"], source=ad["ad_source"],
                              ad_campaign=ad["campaign_id"], spend=spend, outcomes=outs, prim_status=prim_status,
                              cpo=cpo, net=net, rate=rate, sec_status=sec_status, meets=meets,
                              scope_cap=s["max_spend_usd"], ad_cap=L["max_spend_usd"] if L else None,
                              ad_capacity=L["remaining_capacity"] if L else None, limit_id=L["limit_id"] if L else None,
                              cap=min(caps) if caps else None, n_deliv=len(ds)))
    return table


def efficiency(c, objective):
    if c["spend"] <= 0:
        return None
    if objective == "net_value":
        return None if c["net"] is None else c["net"] / c["spend"]
    return c["outcomes"] / c["spend"] if c["prim_status"] == "confirmed" and c["outcomes"] else None


def baseline_plan(req):
    """Rule baseline: fundable = eligible client scope, campaign ad of this campaign, primary confirmed,
    secondary confirmed and meets the limit. Best ad per scope; scopes greedily by efficiency; cap=min(scope, ad)."""
    budget = fnum(req["budget_usd"])
    table = candidates(req)
    ok = [c for c in table if c["eligible"] == 1 and c["source"] == "campaign" and c["ad_campaign"] == req["campaign_id"]
          and c["meets"] is True and efficiency(c, req["objective"]) is not None and (c["cap"] is None or c["cap"] > 0)]  # ASSUMPTION: NULL cap = no scope cap
    best = {}
    for c in ok:
        if c["scope"] not in best or efficiency(c, req["objective"]) > efficiency(best[c["scope"]], req["objective"]):
            best[c["scope"]] = c
    left, alloc = budget, []
    if SHARED_SCOPE_CAP:
        # v2: scope cap is a shared pool; an ad limit is a sub-cap inside it. Greedy over (ad, scope) pairs.
        room = {}
        for c in sorted(ok, key=lambda c: -efficiency(c, req["objective"])):
            room.setdefault(c["scope"], c["scope_cap"] if c["scope_cap"] is not None else float("inf"))
            amt = min(c["ad_cap"] if c["ad_cap"] is not None else float("inf"), room[c["scope"]], left)
            if amt > 0 and amt != float("inf"):
                alloc.append((c["ad"], c["scope"], round(amt, 2)))
                left -= amt
                room[c["scope"]] -= amt
        return alloc, round(left, 2), table
    for c in sorted(best.values(), key=lambda c: -efficiency(c, req["objective"])):
        amt = min(c["cap"], left)
        if amt > 0:
            alloc.append((c["ad"], c["scope"], round(amt, 2)))
            left -= amt
    return alloc, round(left, 2), table


SHARED_SCOPE_CAP = True


def norm_alloc(js):
    return sorted((x["ad_variant_id"], x["scope"]["scope_id"], round(float(x["allocation_usd"]), 2)) for x in json.loads(js))


H("C1a. Baseline v1 (one best ad per scope, cap=min(scope, ad)) vs v2 (shared scope cap, ad sub-caps)")
for variant in (False, True):
    SHARED_SCOPE_CAP = variant
    hits = [r["case_id"] for r in SAMPLE
            if sorted(baseline_plan(r)[0]) == norm_alloc(SAMPLE_OUT[r["case_id"]]["allocations_json"])
            and abs(baseline_plan(r)[1] - float(SAMPLE_OUT[r["case_id"]]["unallocated_budget_usd"])) < 0.01]
    out(f"{'v2' if variant else 'v1'}: {len(hits)}/37 exact allocation+unallocated; misses: "
        f"{sorted(set(r['case_id'] for r in SAMPLE) - set(hits))}")
SHARED_SCOPE_CAP = True

H("C1. Reproduce worked answers with the rule baseline v2 (37 samples)")
field_match = Counter()
mism = []
for req in SAMPLE:
    exp = SAMPLE_OUT[req["case_id"]]
    alloc, un, table = baseline_plan(req)
    ea, eu = norm_alloc(exp["allocations_json"]), round(float(exp["unallocated_budget_usd"]), 2)
    a_ok, u_ok = sorted(alloc) == ea, abs(un - eu) < 0.01
    # decision metrics: compare primary + secondary value where the sample reports them
    dm_tot = dm_ok = 0
    tix = {(c["ad"], c["scope"]): c for c in table}
    for m in json.loads(exp["decision_metrics_json"]):
        key = (m.get("ad_variant_id"), (m.get("scope") or {}).get("scope_id"))
        c = tix.get(key)
        p, s2 = m.get("primary") or {}, m.get("secondary") or {}
        mine_p = None
        if c:
            mine_p = {"cost_per_outcome": c["cpo"], "net_value": c["net"]}.get(p.get("name"), c["outcomes"])
        dm_tot += 1
        good = c is not None and (p.get("value") is None or (mine_p is not None and abs(float(p["value"]) - mine_p) < 0.011)) \
            and (s2.get("value") is None and (c and c["rate"] is None) or (s2.get("value") is not None and c and c["rate"] is not None and abs(float(s2["value"]) - c["rate"]) < 0.011))
        dm_ok += bool(good)
    field_match["allocations"] += a_ok
    field_match["unallocated"] += u_ok
    field_match["dm_rows_ok"] += dm_ok
    field_match["dm_rows"] += dm_tot
    tag = "MATCH" if a_ok and u_ok else "MISMATCH"
    out(f"{req['case_id']:9s} {req['objective']:22s} {tag:8s} alloc={'ok' if a_ok else 'X'} unalloc={'ok' if u_ok else 'X'} "
        f"dm={dm_ok}/{dm_tot}")
    if not (a_ok and u_ok):
        mism.append(req["case_id"])
        out(f"           expected {ea} unalloc={eu}")
        out(f"           baseline {sorted(alloc)} unalloc={un}")
out(f"\nSUMMARY allocations match {field_match['allocations']}/37, unallocated match {field_match['unallocated']}/37, "
    f"decision-metric rows recomputed {field_match['dm_rows_ok']}/{field_match['dm_rows']}")
out("mismatched cases:", mism)

H("C1b. Hand-checked targets from the design brief (derived, not asserted)")
for cid in ["case_01", "case_02", "case_03", "case_12"]:
    req = next(r for r in SAMPLE if r["case_id"] == cid)
    alloc, un, table = baseline_plan(req)
    out(f"{cid}: budget={req['budget_usd']} baseline={sorted(alloc)} unalloc={un}")
    for c in sorted(table, key=lambda c: (c["scope"], c["ad"])):
        if c["source"] == "campaign":
            out(f"   {c['ad']:7s} {c['scope']:10s} elig={c['eligible']} spend={c['spend']:<6} out={c['outcomes']:<3} "
                f"{c['prim_status'][:4]} cpo={c['cpo']} net={c['net']} rate={c['rate']} {c['sec_status'][:4]} "
                f"meets={c['meets']} scope_cap={c['scope_cap']} ad_cap={c['ad_cap']}({c['limit_id']})")

H("C2. Rule checks against sample decision_metrics_json")
viol = defaultdict(list)
checked = Counter()
for req in SAMPLE:
    exp = SAMPLE_OUT[req["case_id"]]
    tix = {(c["ad"], c["scope"]): c for c in candidates(req)}
    for m in json.loads(exp["decision_metrics_json"]):
        c = tix.get((m.get("ad_variant_id"), (m.get("scope") or {}).get("scope_id")))
        p, s2 = m.get("primary") or {}, m.get("secondary") or {}
        if c is None:
            viol["metric row for (ad,scope) with no delivery in a case scope"].append((req["case_id"], m.get("ad_variant_id"), (m.get("scope") or {}).get("scope_id")))
            continue
        if p.get("name") == "cost_per_outcome" and p.get("value") is not None:
            checked["R1 cpo"] += 1
            if c["cpo"] is None or abs(c["cpo"] - float(p["value"])) > 0.011:
                viol["R1 cpo=spend/outcomes"].append((req["case_id"], c["ad"], c["scope"], p["value"], c["spend"], c["outcomes"], c["cpo"]))
        if p.get("name") == "net_value" and p.get("value") is not None:
            checked["R2 net"] += 1
            if c["net"] is None or abs(c["net"] - float(p["value"])) > 0.011:
                viol["R2 net=out*value-spend-incentive"].append((req["case_id"], c["ad"], c["scope"], p["value"], c["net"]))
        if s2.get("value") is not None:
            checked["R3 rate"] += 1
            if c["rate"] is None or abs(c["rate"] - float(s2["value"])) > 0.011:
                viol["R3 rate=num/den*100"].append((req["case_id"], c["ad"], c["scope"], s2["value"], c["rate"]))
            v, L, op = float(s2["value"]), float(s2.get("limit", req["secondary_limit_pct"])), s2.get("operator", req["secondary_operator"])
            if v == L:
                checked["R4 equality"] += 1
                if s2.get("meets_limit") is not True:
                    viol["R4 equality passes"].append((req["case_id"], c["ad"], v, op, L, s2.get("meets_limit")))
        if s2.get("status") and s2.get("status") != c["sec_status"]:
            viol["status mismatch (sample vs derived)"].append((req["case_id"], c["ad"], c["scope"], s2.get("status"), c["sec_status"]))
        if p.get("name") and p["name"] not in ("cost_per_outcome", "net_value"):
            checked[f"other primary name: {p['name']}"] += 1
    # R5: funded ads have confirmed secondary meeting limit (derived)
    for ad, sc, amt in norm_alloc(exp["allocations_json"]):
        c = tix.get((ad, sc))
        checked["R5 funded"] += 1
        if c is None or c["meets"] is not True:
            viol["R5 funded => confirmed & meets"].append((req["case_id"], ad, sc, amt, c and c["sec_status"], c and c["rate"], c and c["meets"]))
out("checked:", dict(checked))
for k, v in viol.items():
    out(f"\n{k}: {len(v)} counterexample(s)")
    for x in v[:15]:
        out("   ", x)

H("C3. Structural claims on sample_output.csv")
sv = defaultdict(list)
for req in SAMPLE:
    exp = SAMPLE_OUT[req["case_id"]]
    al = norm_alloc(exp["allocations_json"])
    b = float(req["budget_usd"]); u = float(exp["unallocated_budget_usd"])
    if abs(sum(x[2] for x in al) + u - b) > 0.01:
        sv["alloc+unalloc != budget"].append((req["case_id"], sum(x[2] for x in al), u, b))
    sc = Counter(x[1] for x in al)
    if any(v > 1 for v in sc.values()):
        sv[">1 ad per scope"].append((req["case_id"], al))
    for ad, s, amt in al:
        S = SCOPES.get(s)
        if not S or S["case_id"] != req["case_id"] or S["eligible"] != 1:
            sv["funded scope not eligible for this case"].append((req["case_id"], ad, s, S and S["case_id"], S and S["eligible"]))
        if ADS.get(ad, {}).get("ad_source") != "campaign":
            sv["peer ad funded"].append((req["case_id"], ad))
        L = effective_limit(s, ad, req["as_of"])
        caps = [c for c in [S and S["max_spend_usd"], L and L["max_spend_usd"]] if c is not None]
        if caps and amt > min(caps) + 0.01:
            sv["allocation > min(scope cap, ad cap)"].append((req["case_id"], ad, s, amt, S and S["max_spend_usd"], L and L["limit_id"], L and L["max_spend_usd"]))
        if amt != int(amt):
            sv["non-integer allocation"].append((req["case_id"], ad, s, amt))
    for k in ["allocations_json", "decision_metrics_json", "creative_recommendations_json", "comparisons_json", "evidence_refs_json"]:
        v = json.loads(exp[k])
        if not isinstance(v, list) or any(not isinstance(x, dict) for x in v):
            sv[f"{k} not array of objects"].append(req["case_id"])
    if not al:
        sv["(info) empty allocation"].append(req["case_id"])
for k in ["alloc+unalloc != budget", ">1 ad per scope", "funded scope not eligible for this case", "peer ad funded",
          "allocation > min(scope cap, ad cap)", "non-integer allocation"]:
    out(f"{k}: {len(sv[k])}", sv[k][:10])
for k, v in sv.items():
    if k.startswith("(info)") or k.endswith("objects"):
        out(f"{k}: {len(v)} {v}")
keys = Counter()
for r in SAMPLE_OUT.values():
    for k in ["comparisons_json", "creative_recommendations_json", "decision_metrics_json", "evidence_refs_json"]:
        for x in json.loads(r[k]):
            keys[(k, tuple(sorted(x.keys())))] += 1
out("\nObserved key-sets per JSON column in sample_output (count):")
for (k, ks), n in sorted(keys.items(), key=lambda x: (x[0][0], -x[1])):
    out(f"   {n:3d} {k}: {list(ks)}")
st = Counter()
for r in SAMPLE_OUT.values():
    for m in json.loads(r["decision_metrics_json"]):
        st[("primary", (m.get("primary") or {}).get("status"))] += 1
        st[("secondary", (m.get("secondary") or {}).get("status"))] += 1
    for c in json.loads(r["comparisons_json"]):
        st[("comparison", c.get("status"))] += 1
out("status values used in samples:", dict(st))
src_prefix = Counter()
for r in SAMPLE_OUT.values():
    for e in json.loads(r["evidence_refs_json"]):
        src_prefix[re.sub(r"_\d+.*$", "", str(e.get("source_id")))] += 1
out("evidence source_id prefixes in samples:", dict(src_prefix))

H("C5. Rule checks on the 500 scored requests (no answers available)")
no_cand, no_fund, stats = [], [], Counter()
for req in SCORED:
    alloc, un, table = baseline_plan(req)
    elig = [c for c in table if c["eligible"] == 1 and c["source"] == "campaign"]
    stats["candidates"] += len(table)
    stats["eligible_candidates"] += len(elig)
    stats["pending_secondary"] += sum(c["sec_status"] == "pending" for c in elig)
    stats["unavailable_secondary"] += sum(c["sec_status"] == "unavailable" for c in elig)
    stats["pending_primary"] += sum(c["prim_status"] == "pending" for c in elig)
    stats["unavailable_primary"] += sum(c["prim_status"] == "unavailable" for c in elig)
    stats["has_capacity_limit"] += sum(c["ad_capacity"] is not None for c in elig)
    if not elig:
        no_cand.append(req["case_id"])
    if not alloc:
        no_fund.append(req["case_id"])
    if req["objective"] == "net_value" and not req["outcome_value_usd"]:
        stats["net_value_without_outcome_value_usd"] += 1
out(dict(stats))
out(f"requests with no eligible campaign candidate (delivery in an eligible scope): {len(no_cand)} {no_cand[:15]}")
out(f"requests where the rule baseline funds nothing: {len(no_fund)} {no_fund[:15]}")
for o in ["cost_per_outcome", "net_value", "max_confirmed_outcomes"]:
    out(f"   objective {o}: baseline funds nothing in {sum(1 for r in SCORED if r['objective']==o and r['case_id'] in no_fund)}"
        f" / {sum(1 for r in SCORED if r['objective']==o)}")

H("Known-conflict probes")
for cid in ["case_636", "case_637"]:
    req = next(r for r in SAMPLE if r["case_id"] == cid)
    out(cid, "as_of", req["as_of"], "scopes:", [(s["scope_id"], s["region"], s["eligible"], s["max_spend_usd"]) for s in SCOPES_BY_CASE[cid]])
    for s in SCOPES_BY_CASE[cid]:
        for l in LIMITS:
            if l["scope_id"] == s["scope_id"]:
                out("    ", l["limit_id"], l["scope_id"], l["ad_id"], l["max_spend_usd"], l["effective_on"], l["reported_on"], l["reason"][:70])
    out("    sample allocations:", SAMPLE_OUT[cid]["allocations_json"], "unalloc", SAMPLE_OUT[cid]["unallocated_budget_usd"])
out("Scopes 'Chicago' for case_02:", [(s["scope_id"], s["eligible"], s["max_spend_usd"]) for s in SCOPES_BY_CASE["case_02"] if s["region"] == "Chicago"])
for s in SCOPES_BY_CASE["case_02"]:
    for d in DEL_BY_SCOPE[s["scope_id"]]:
        for o in OUT_BY_DEL[d["delivery_id"]]:
            if o["count"] == 30 and o["event"] == "confirmed_eligible_kit_request":
                out(f"   30 requests: {o['report_id']} delivery={d['delivery_id']} ad={d['ad_id']} scope={s['scope_id']} region={s['region']} eligible={s['eligible']}")

# ================================================================ D
H("D1. Video segment ranges vs media length (ffprobe)")
def ffprobe(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=30)
        return float(r.stdout.strip())
    except Exception:
        return None
dur_cache, bad, checked_del, no_media = {}, [], set(), []
for s in SEG:
    d = DELIV[s["delivery_id"]]
    mp = ADS[d["ad_id"]]["media_path"]
    if not mp or not mp.lower().endswith((".mp4", ".mov", ".webm")):
        no_media.append((s["segment_report_id"], d["ad_id"], mp))
        continue
    full = os.path.join(DS, mp)
    if mp not in dur_cache:
        dur_cache[mp] = ffprobe(full) if os.path.exists(full) else None
    du = dur_cache[mp]
    checked_del.add(s["delivery_id"])
    if du is None or s["segment_end_ms"] > du * 1000 + 250:
        bad.append((s["segment_report_id"], s["delivery_id"], d["ad_id"], s["segment_start_ms"], s["segment_end_ms"], du))
out(f"segment rows={len(SEG)} deliveries={len({s['delivery_id'] for s in SEG})} videos probed={len(dur_cache)}")
out("video durations (s):", {os.path.basename(k): (round(v, 2) if v else v) for k, v in dur_cache.items()})
out(f"segment rows whose ad has no video media: {len(no_media)} {no_media[:8]}")
out(f"segment rows ending after video length (+250ms tolerance): {len(bad)}")
for b in bad[:20]:
    out("   ", b)
segs_by_del = defaultdict(list)
for s in SEG:
    segs_by_del[s["delivery_id"]].append(s)
gaps = 0
for v in segs_by_del.values():
    v = sorted(v, key=lambda x: x["segment_start_ms"])
    gaps += sum(1 for a, b in zip(v, v[1:]) if b["segment_start_ms"] != a["segment_end_ms"])
out("segment series with gaps/overlaps between consecutive windows:", gaps)
out("segment reports per delivery with >1 reported_on:", sum(1 for v in segs_by_del.values() if len({x['reported_on'] for x in v}) > 1))

H("D2. Briefs (one line each) and agreement with request CSVs")
def grab(t, label):
    m = re.search(r"\*\*" + label + r"\*\*\s*(.+)", t)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else "[not stated]"
reqs_by_camp = defaultdict(list)
for r in SCORED + SAMPLE:
    reqs_by_camp[r["campaign_id"]].append(r)
for cid in sorted(k for k in briefs if k):
    fn, t = briefs[cid]
    goal = re.search(r"## What the campaign is about\s*\n\s*(.+)", t)
    rs = reqs_by_camp[cid]
    bud = re.search(r"USD\s*([\d,\.]+)", grab(t, "Total budget"))
    bud = float(bud.group(1).replace(",", "")) if bud else None
    over = [r["case_id"] for r in rs if bud and float(r["budget_usd"]) > bud]
    sec = sorted({r["secondary_metric"] + r["secondary_operator"] + str(fnum(r["secondary_limit_pct"])) for r in rs})
    out(f"{cid} | {fn} | goal: {goal.group(1)[:90] if goal else '?'}")
    out(f"    primary: {grab(t, 'Primary metric')[:110]}")
    out(f"    budget: {grab(t, 'Total budget')} | test allowance: {grab(t, 'Testing allowance')} | deadline: {grab(t, 'Decision deadline')[:80]}")
    out(f"    request secondary rules: {sec} | request success_events: {sorted({r['success_event'] for r in rs})}")
    out(f"    requests: {len(rs)}; request budget > brief total: {over}; brief mentions secondary limit %: {'%' in t}")
out("\nDone.")

H("C5b. Why the rule baseline funds nothing (scored)")
why = Counter()
for req in SCORED:
    alloc, un, table = baseline_plan(req)
    if alloc:
        continue
    el = [c for c in table if c["eligible"] == 1 and c["source"] == "campaign"]
    reasons = []
    if req["objective"] == "net_value" and not req["outcome_value_usd"]:
        reasons.append("net_value but outcome_value_usd blank (value only in question text)")
    if all((c["cap"] or 0) == 0 for c in el):
        reasons.append("every eligible candidate has cap 0")
    if el and all(c["meets"] is not True for c in el):
        reasons.append("no eligible candidate has a confirmed secondary meeting the limit")
    if el and all(c["prim_status"] != "confirmed" for c in el):
        reasons.append("no eligible candidate has a confirmed primary")
    key = "; ".join(reasons) or "other"
    why[key] += 1
    if why[key] <= 2:
        out(f"  e.g. {req['case_id']} [{key}] Q: {req['question'][:230]}")
for k, v in why.most_common():
    out(f"{v:3d}  {k}")

H("C5c. NULL scope cap usage")
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    n = sum(1 for r in R if any(s["eligible"] == 1 and s["max_spend_usd"] is None for s in SCOPES_BY_CASE[r["case_id"]]))
    funded_null = 0
    for r in R:
        for ad, sc, amt in baseline_plan(r)[0]:
            if SCOPES[sc]["max_spend_usd"] is None:
                funded_null += 1
    out(f"{nm}: requests with an eligible NULL-cap scope={n}; baseline allocations into NULL-cap scopes={funded_null}")

H("D3. A/B tests and test-pricing language")
comp = defaultdict(lambda: defaultdict(set))
comp_rep = {}
for r in ABT:
    comp[r["comparison_id"]][r["arm_id"]].add(r["delivery_id"])
    comp_rep[r["comparison_id"]] = max(comp_rep.get(r["comparison_id"], ""), r["reported_on"])
out("comparisons:", len(comp), "| arms per comparison:", dict(Counter(len(v) for v in comp.values())),
    "| arms with >1 delivery:", sum(1 for v in comp.values() for d in v.values() if len(d) > 1))
out("assignment_method contains 'random':", sum('random' in r['assignment_method'].lower() for r in ABT), "of", len(ABT))
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    vis = after = 0
    for req in R:
        sids = {s["scope_id"] for s in SCOPES_BY_CASE[req["case_id"]]}
        for cid_, arms in comp.items():
            if any(DELIV[d]["scope_id"] in sids for ds in arms.values() for d in ds):
                vis += 1
                after += comp_rep[cid_] > req["as_of"]
    out(f"{nm}: (request, comparison) pairs touching the request's scopes={vis}; comparison reported after as_of={after}")
pat = re.compile(r"(per arm|each arm|fee|\$\s?\d+[^.]*\b(arm|test|experiment))", re.I)
for nm, R in [("scored", SCORED), ("sample", SAMPLE)]:
    out(f"{nm}: questions with test-price language={sum(1 for r in R if pat.search(r['question']))}; "
        f"mentioning 'test' or 'experiment'={sum(1 for r in R if re.search(r'test|experiment', r['question'], re.I))}; "
        f"mentioning timestamp/opening/frame/video={sum(1 for r in R if re.search(r'timestamp|opening|frame|video|second', r['question'], re.I))}; "
        f"incentive_cost_usd set={sum(1 for r in R if r['incentive_cost_usd'])}; outcome_value_usd set={sum(1 for r in R if r['outcome_value_usd'])}")

H("D2b. Objectives used per campaign (scored + sample)")
for cid in sorted({r["campaign_id"] for r in SCORED + SAMPLE}):
    c = Counter(r["objective"] for r in SCORED + SAMPLE if r["campaign_id"] == cid)
    out(cid, dict(c))
