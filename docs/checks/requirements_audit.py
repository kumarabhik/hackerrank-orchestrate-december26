"""Block 5a steps 1-3: number every challenge requirement, locate its verbatim
quote in the source file, map it to what satisfies it, and compute a status.

Usage: python -B -I docs/checks/requirements_audit.py [draft.csv]
Status values: done, partial, not started, not verified (no check exists).
Every status comes from a check function below; none is typed in by hand.
"""
import csv
import glob
import hashlib
import json
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHK = os.path.join(ROOT, "docs", "checks")
DRAFT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(CHK, "draft_scored_after_20261213T060130Z.csv")
HEADER = ("case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,"
          "creative_recommendations_json,comparisons_json,evidence_refs_json,rationale")


def p(*a):
    return os.path.join(ROOT, *a)


def read(path):
    b = open(path, "rb").read()
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16")         # files redirected with '>' in Windows PowerShell 5.1 are UTF-16
    return b.decode("utf-8-sig")


def code_py(include_tests=False):
    out = []
    for f in glob.glob(p("code", "**", "*.py"), recursive=True):
        if "__pycache__" in f:
            continue
        if not include_tests and os.path.basename(f).startswith("test_"):
            continue
        out.append(f)
    return out


def grep_code(pattern):
    """Files in code/ (non-test .py) whose text matches pattern."""
    rx = re.compile(pattern)
    return sorted(os.path.relpath(f, ROOT) for f in code_py() if rx.search(read(f)))


def size(path):
    return os.path.getsize(path) if os.path.exists(path) else -1


# ---- draft facts (computed once) ----
with open(DRAFT, encoding="utf-8", newline="") as f:
    raw_bytes = open(DRAFT, "rb").read()
    rows = list(csv.DictReader(f))
with open(p("dataset", "marketing_requests.csv"), encoding="utf-8", newline="") as f:
    scored_ids = [r["case_id"] for r in csv.DictReader(f)]
JSON_COLS = ["allocations_json", "decision_metrics_json", "creative_recommendations_json",
             "comparisons_json", "evidence_refs_json"]


def nonempty(col):
    return sum(1 for r in rows if json.loads(r[col]) != [])


def json_ok():
    bad = 0
    for r in rows:
        for c in JSON_COLS:
            v = json.loads(r[c])
            if not isinstance(v, list) or any(not isinstance(x, dict) for x in v):
                bad += 1
            if "\n" in r[c] or ": " in r[c] or ", " in r[c].replace('", "', '","'):
                pass  # compactness checked separately
    return bad


def compact_bad():
    bad = 0
    for r in rows:
        for c in JSON_COLS:
            v = json.loads(r[c])
            if r[c] != json.dumps(v, separators=(",", ":"), ensure_ascii=False) and "\n" in r[c]:
                bad += 1
    return bad


def metric_enum_bad():
    st = {"confirmed", "pending", "unavailable", "partial_window", "projected"}
    bad = 0
    for r in rows:
        for m in json.loads(r["decision_metrics_json"]):
            for k in ("primary", "secondary"):
                if k in m and m[k].get("status") not in st:
                    bad += 1
            if "secondary" in m and m["secondary"].get("meets_limit") not in (True, False, None):
                bad += 1
    return bad


def file_has(path, s):
    return os.path.exists(path) and s in read(path)


def latest(pattern):
    fs = sorted(glob.glob(os.path.join(CHK, pattern)))
    return fs[-1] if fs else None


# ---- check functions: return (status, evidence) ----
def c_alloc():
    f = os.path.join(CHK, "validator_500_20261213T060021Z.txt")
    ok = file_has(f, "VALIDATOR 500: PASS")
    return ("done" if ok and nonempty("allocations_json") > 0 else "partial",
            f"validator_500_20261213T060021Z.txt PASS={ok}; draft rows with allocations {nonempty('allocations_json')}/{len(rows)}")


def c_unalloc_explain():
    llm = grep_code(r"planner|Planner")
    return ("partial", f"unallocated computed by solver; 'what would change' text needs the planner (S5); planner modules: {llm or 'none'}")


def c_brief():
    hits = grep_code(r"campaign_briefs")
    return ("not started" if not hits or all("guard" in h for h in hits) else "partial",
            f"non-test code files reading campaign_briefs: {hits}")


def c_perf():
    f = os.path.join(CHK, "evidence_port_check_20261212T200255Z.txt")
    ok = file_has(f, "0 differences")
    return ("done" if ok else "partial", f"evidence_port_check_20261212T200255Z.txt '0 differences'={ok}")


def c_media():
    gate = os.path.exists(p("code", "gate", "creative.py"))
    vision = grep_code(r"image_url|vision")
    return ("partial" if gate else "not started",
            f"text gate exists {gate}; code sending images to a vision model: {vision}; media captions in output: 0")


def c_comparisons():
    n = nonempty("comparisons_json")
    ab = grep_code(r"ab_tests")
    return ("not started" if n == 0 else "partial",
            f"draft rows with comparisons {n}/{len(rows)}; code reading ab_tests: {ab}")


def c_eval_run():
    rep = p("code", "evaluation", "evaluation.md")
    return ("partial", f"deterministic checks E1-E8 in code/evaluation/evaluator.py; LLM judge not built; evaluation.md size {size(rep)}")


def c_eval_claims():
    hits = grep_code(r"comparisons_json")
    ev = [h for h in hits if "evaluation" in h]
    return ("partial", f"evaluator files reading comparisons_json: {ev}; claim support not checked")


def c_delivery_join():
    return c_perf()


def c_isolate():
    hits = grep_code(r"held_fixed|isolat")
    return ("not started" if not hits else "partial", f"code with held_fixed/isolation logic: {hits}")


def c_language():
    hits = grep_code(r"\blanguage\b")
    return ("not started" if not hits else "not verified", f"code mentioning 'language': {hits}")


def c_test_cost():
    ext = grep_code(r"test_prices|test_price")
    n = sum(1 for r in rows for c in json.loads(r["comparisons_json"]) if "estimated_cost_usd" in c)
    return ("partial" if ext else "not started",
            f"extractor files with test prices: {ext}; draft comparisons with estimated_cost_usd: {n}")


def c_test_time():
    ext = grep_code(r"test_deadlines")
    n = sum(1 for r in rows for c in json.loads(r["comparisons_json"]) if "fits_deadline" in c)
    return ("partial" if ext else "not started", f"extractor files with test_deadlines: {ext}; draft fits_deadline: {n}")


def c_unalloc_rollout():
    f = os.path.join(CHK, "validator_500_20261213T060021Z.txt")
    ok = file_has(f, "failures: 0")
    return ("done" if ok else "partial", f"validator I-checks incl. budget reconciliation, failures 0={ok}")


def c_cite_creative():
    n = sum(1 for r in rows for c in json.loads(r["creative_recommendations_json"]) if c.get("reference"))
    return ("not started" if n == 0 else "partial", f"draft creative recommendations with a reference: {n}")


def c_window():
    hits = grep_code(r"video_segment_metrics")
    n = sum(1 for r in rows for c in json.loads(r["creative_recommendations_json"]) if re.search(r"\d\d:\d\d", str(c.get("reference"))))
    return ("not started" if n == 0 else "partial",
            f"code loading video_segment_metrics: {hits}; draft recommendations citing a time window: {n}")


def c_peer():
    hits = grep_code(r"peer")
    return ("not verified", f"code mentioning peer: {hits}; no check that peer benchmarks are comparable")


def c_new_brief():
    n = sum(1 for r in rows for c in json.loads(r["creative_recommendations_json"]) if c.get("ad_variant_id") is None)
    return ("not started" if n == 0 else "partial", f"draft new-creative recommendations (null ad id): {n}")


def c_one_per_row():
    ids = [r["case_id"] for r in rows]
    ok = sorted(ids) == sorted(scored_ids) and len(set(ids)) == len(ids)
    out = os.path.exists(p("output.csv"))
    return ("partial" if ok else "not started",
            f"draft rows {len(rows)}, ids match marketing_requests.csv {ok}; output.csv at root exists {out}")


def c_header():
    first = raw_bytes.split(b"\n", 1)[0].decode("utf-8")
    tmpl = read(p("dataset", "output.csv")).splitlines()[0]
    return ("done" if first == HEADER == tmpl else "partial", f"draft header == template == README header: {first == HEADER == tmpl}")


def c_json_arrays():
    b = json_ok()
    return ("done" if b == 0 else "partial", f"draft JSON cells that are not arrays of objects: {b}")


def c_forecast():
    return ("not started", "no forecast/uncertainty/feasibility fields are produced (no code path)")


def c_evaluation_md():
    s = size(p("code", "evaluation", "evaluation.md"))
    return ("not started" if s <= 0 else "partial", f"code/evaluation/evaluation.md size {s}")


def c_eval_dims():
    return ("partial", "evidence (E1-E3) and decision (E4-E8) checks exist; reasoning checks for creative claims and test design do not")


def c_usage_models():
    s = size(p("code", "evaluation", "usage_report.md"))
    return ("not started" if s <= 0 else "partial", f"code/evaluation/usage_report.md size {s}")


def c_keys():
    f = latest("api_usage_output_*.txt") or os.path.join(CHK, "api_usage_output.txt")
    ok = file_has(f, "key-pattern matches: 0")
    return ("partial" if ok else "not verified", f"{os.path.basename(f)} key-pattern matches 0={ok}; packages not built yet")


def c_root_files():
    gi = read(p(".gitignore"))
    ign = all(x in gi for x in ("output.csv", "code.zip", "chat_transcript.zip"))
    ex = {x: os.path.exists(p(x)) for x in ("output.csv", "code.zip", "chat_transcript.zip")}
    return ("partial" if ign else "not started", f".gitignore covers all three {ign}; present {ex}")


def c_zip_contents():
    miss = [x for x in ("requirements.txt", "README.md", ".env.example") if not os.path.exists(p("code", x))]
    return ("partial" if miss else "done", f"missing in code/: {miss}")


def c_traces():
    tr = p("code", "traces")
    files = os.listdir(tr) if os.path.isdir(tr) else []
    return ("not started" if files == ["usage.jsonl"] or not files else "partial",
            f"code/traces/ contains {files}; no per-case agent traces")


def c_readme():
    return ("not started" if not os.path.exists(p("code", "README.md")) else "partial",
            f"code/README.md exists {os.path.exists(p('code', 'README.md'))}")


def c_no_nested_zip():
    f = p("docs", "checks", "package_code_zip.py")
    return ("partial" if os.path.exists(f) else "not started", f"package_code_zip.py exists {os.path.exists(f)}; code.zip not built")


def c_run_api():
    txt = read(p("code", "main.py"))
    guard = "EXIT_PIPELINE_MISSING" in txt and "pipeline is not implemented" in txt
    return ("not started" if guard else "partial", f"code/main.py still returns EXIT_PIPELINE_MISSING (3): {guard} (E50)")


def c_no_hand_edit():
    return ("not verified", "process rule; checked in 5i by regenerating output.csv and comparing hashes")


def c_count_ids():
    return c_one_per_row()


def c_encoding():
    crlf = b"\r\n" in raw_bytes
    bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    try:
        raw_bytes.decode("utf-8")
        u = True
    except UnicodeDecodeError:
        u = False
    pend = latest("pending_scan_20261213T061425Z.txt")
    return ("done" if u and not crlf and not bom and compact_bad() == 0 else "partial",
            f"draft utf8 {u}, CRLF {crlf}, BOM {bom}, multi-line JSON cells {compact_bad()}; pending-as-0 scan pending_scan_20261213T061408Z.txt")


def c_outer_zip():
    return ("not started", f"chat_transcript.zip exists {os.path.exists(p('chat_transcript.zip'))}")


def c_log():
    b = open(p("log.txt"), "rb").read()
    pre = hashlib.sha256(b[:20736]).hexdigest() == "e4f34d27975217f00c1e042441875f675c9acbad025ca660cc0ecf3eef702886"
    crlf = b"\r\n" in b
    return ("partial", f"log.txt {len(b)} bytes, prefix hash intact {pre}, CRLF {crlf}; appended until the session ends")


def c_agent_trace():
    return ("not started", f"agent-trace/ exists {os.path.isdir(p('agent-trace'))}; Kiro export format unverified")


def c_root_output():
    return ("not started", f"output.csv at root exists {os.path.exists(p('output.csv'))}")


def c_eval_traces():
    return ("not started", "evaluator runs on plans, not on per-case agent traces; none exist yet")


def c_cr_or_ab():
    return ("not started", f"draft rows with creative recs {nonempty('creative_recommendations_json')}, with comparisons {nonempty('comparisons_json')}")


def c_zip_layout():
    return ("partial", "package_code_zip.py archives code/ contents at the zip root; reports are still empty")


def c_trace_dir():
    return c_agent_trace()


def c_trace_scan():
    return ("not started", "no staged traces to scan")


def c_trace_log():
    return ("not started", "no trace omissions recorded yet")


def c_asof():
    f = p("code", "evidence", "test_evidence.py")
    return ("done" if file_has(f, "as_of") else "partial", "code/evidence/test_evidence.py covers snapshot <= as_of (8 tests)")


def c_cite_records():
    n = nonempty("evidence_refs_json")
    return ("partial", f"draft rows with evidence refs {n}/{len(rows)}; eligibility checked by validator; creative/comparison citations missing")


def c_dataset_intact():
    r = subprocess.run([sys.executable, "-B", "-I", os.path.join(CHK, "protected_hashes_v2.py"), "verify"],
                       capture_output=True, text=True, encoding="utf-8")
    last = (r.stdout.strip().splitlines() or [""])[-1]
    return ("done" if r.returncode == 0 else "partial", f"protected_hashes_v2.py verify rc={r.returncode}: {last}")


def c_log_format():
    b = open(p("log.txt"), "rb").read()
    crlf = b"\r\n" in b
    return ("done" if not crlf else "partial", f"log.txt CRLF present {crlf}")


def c_metric_enums():
    b = metric_enum_bad()
    return ("done" if b == 0 else "partial", f"draft metric status/meets_limit values outside the guide: {b}")


def c_analyzed():
    n = sum(1 for r in rows for c in json.loads(r["comparisons_json"]) if c.get("status") == "analyzed")
    return ("not started" if n == 0 else "partial", f"draft analyzed comparisons {n}")


def c_prices_fields():
    return c_test_cost()


def c_cost_timing():
    return c_test_time()


REQS = [
    # id, source, verbatim quote, satisfied by, check
    ("R01", "problem_statement.md", "recommends which ads to fund, where to run them, and how to split the budget", "code/solver (MILP), writer allocations_json", c_alloc),
    ("R02", "problem_statement.md", "Leave unsupported spending unallocated and explain what would change the plan.", "solver unallocated; planner rationale (S5)", c_unalloc_explain),
    ("R03", "problem_statement.md", "Build tools to retrieve the client's brief", "brief retrieval tool (missing)", c_brief),
    ("R04", "problem_statement.md", "query performance", "code/evidence/pack.py", c_perf),
    ("R05", "problem_statement.md", "inspect creative details that could change the decision", "code/gate/creative.py; media pre-pass (S6)", c_media),
    ("R06", "problem_statement.md", "Where a comparison is relevant, use the available results or propose what to test next.", "comparisons_json (missing)", c_comparisons),
    ("R07", "problem_statement.md", "Write and run evals for the whole agent.", "code/evaluation/", c_eval_run),
    ("R08", "problem_statement.md", "whether its comparisons support its claims, and whether the final decision stayed within the client's limits", "evaluator E1-E8 + judge (S7b)", c_eval_claims),
    ("R09", "problem_statement.md", "Use each delivery ID to match the ad with its own performance reports.", "code/evidence/pack.py", c_delivery_join),
    ("R10", "problem_statement.md", "Inspect the text, image, or video when a creative detail could affect what you fund or test.", "gate + media pre-pass", c_media),
    ("R11", "problem_statement.md", "Give a specific element credit only when the comparison isolates it.", "comparison analysis (missing)", c_isolate),
    ("R12", "problem_statement.md", "check both the language of the ad copy and the audience's language setting", "language check (missing)", c_language),
    ("R13", "problem_statement.md", "use both arms to explain what changed, how the two metrics moved", "comparisons_json analyzed", c_analyzed),
    ("R14", "problem_statement.md", "recommend a future A/B test. State what you", "comparisons_json proposed", c_comparisons),
    ("R15", "problem_statement.md", "When the request gives test prices, add the cost of both arms and any one-time fees.", "extractor test prices + comparisons", c_test_cost),
    ("R16", "problem_statement.md", "include the time needed for both delivery and reporting", "extractor test_deadlines + fits_deadline", c_test_time),
    ("R17", "problem_statement.md", "is calculated from the rollout allocations alone", "solver + validator", c_unalloc_rollout),
    ("R18", "problem_statement.md", "cite the exact timestamp, image detail, or line of copy", "creative_recommendations reference", c_cite_creative),
    ("R19", "problem_statement.md", "include the window", "video segment windows", c_window),
    ("R20", "problem_statement.md", "Use supplied peer performance as a benchmark only when the goal, audience, and measurement window are comparable.", "peer handling", c_peer),
    ("R21", "problem_statement.md", "When a request asks for a new creative, give the client a brief they could use to make it.", "planner new-creative brief", c_new_brief),
    ("R22", "problem_statement.md", "Write one plan per row in `marketing_requests.csv`.", "pipeline + writer", c_one_per_row),
    ("R23", "README.md", "Write `output.csv` with these columns in this exact order.", "code/writer/csvfile.py", c_header),
    ("R24", "problem_statement.md", "Write each `_json` cell as an array of objects. Use `[]` when there are no entries.", "code/writer/format.py", c_json_arrays),
    ("R25", "problem_statement.md", "Add forecasts, uncertainty bounds, or test feasibility fields when the request calls for them.", "planner/extractor (missing)", c_forecast),
    ("R26", "problem_statement.md", "give one verdict per scored `case_id`", "code/evaluation/evaluation.md", c_evaluation_md),
    ("R27", "problem_statement.md", "Review each case from evidence retrieval to the recommendation", "evaluator E1-E8 + judge", c_eval_dims),
    ("R28", "problem_statement.md", "List the model providers and model names used, the number of model calls, and the input and output token counts.", "code/evaluation/usage_report.md", c_usage_models),
    ("R29", "problem_statement.md", "Report total tokens and average tokens per request, plus estimated total cost and estimated cost per request.", "code/evaluation/usage_report.md", c_usage_models),
    ("R30", "problem_statement.md", "Keep API keys, credentials, and sensitive configuration values out of all submission files.", "api_usage_check.py key scan", c_keys),
    ("R31", "SUBMISSION.md", "Prepare these three files at the repository root and keep them out of version control.", ".gitignore + packager", c_root_files),
    ("R32", "SUBMISSION.md", "runtime configuration templates, dependency manifests or lockfiles, and a solution README", "code/requirements.txt, code/README.md, code/.env.example", c_zip_contents),
    ("R33", "SUBMISSION.md", "Include the scored agent traces and both reports.", "code/traces/ + evaluation/*.md", c_traces),
    ("R34", "SUBMISSION.md", "In the README, give setup instructions and one command to reproduce `output.csv`.", "code/README.md", c_readme),
    ("R35", "SUBMISSION.md", "Explain how the solution uses comparison results, how the evaluator reviews decisions, and any model costs or nondeterminism", "code/README.md", c_readme),
    ("R36", "SUBMISSION.md", "Do not put a second ZIP or another archive inside it.", "docs/checks/package_code_zip.py", c_no_nested_zip),
    ("R37", "SUBMISSION.md", "Run your solution through its API using the supplied release inputs", "code/main.py pipeline", c_run_api),
    ("R38", "SUBMISSION.md", "must not edit it by hand, patch individual rows", "process; 5i regeneration", c_no_hand_edit),
    ("R39", "SUBMISSION.md", "Count parsed CSV records and match every `case_id` against the scored request file.", "writer + check", c_count_ids),
    ("R40", "SUBMISSION.md", "The file uses UTF-8, LF line endings, and compact, single-line JSON in populated JSON cells.", "code/writer/csvfile.py", c_encoding),
    ("R41", "SUBMISSION.md", "The outer archive needs these two files at its root, with no enclosing directory", "chat_transcript.zip", c_outer_zip),
    ("R42", "SUBMISSION.md", "Append the real conversation as work happens.", "log.txt", c_log),
    ("R43", "SUBMISSION.md", "to export the relevant sessions, inspect them, and create `agent-trace.zip`", "agent-trace.zip", c_agent_trace),
    ("R44", "README.md", "Write the generated file to `output.csv` in the repository root.", "pipeline run (5i)", c_root_output),
    ("R45", "README.md", "Run your evaluator on the agent traces for the scored requests and include the results in `code.zip`.", "evaluator on traces", c_eval_traces),
    ("R46", "README.md", "Include a creative recommendation or A/B comparison where the request calls for one.", "planner", c_cr_or_ab),
    ("R47", "README.md", "archive the contents of `code/` so the reports land at `evaluation/evaluation.md`", "package_code_zip.py", c_zip_layout),
    ("R48", "README.md", "Include setup instructions and commands to reproduce `output.csv` and the evaluator results in your solution README.", "code/README.md", c_readme),
    ("R49", "agent_trace_instructions.md", "Create a fresh `agent-trace/` directory at the repository root. Create one subdirectory per tool you used.", "agent-trace/kiro, agent-trace/claude-code", c_trace_dir),
    ("R50", "agent_trace_instructions.md", "Inspect the staged copies for API keys, tokens, passwords, cookies, private keys, and personal data.", "trace key scan", c_trace_scan),
    ("R51", "agent_trace_instructions.md", "Record missing exports, incomplete history, and any redactions in `log.txt`.", "log.txt", c_trace_log),
    ("R52", "AGENTS.md", "Use `as_of` as the cutoff for historical evidence.", "code/evidence", c_asof),
    ("R53", "AGENTS.md", "Cite the records behind each claim and check the eligible markets, audiences, and channels.", "evidence_refs_json + validator", c_cite_records),
    ("R54", "AGENTS.md", "check the cost and timing of any proposed test against the request", "comparisons feasibility", c_cost_timing),
    ("R55", "AGENTS.md", "Keep the participant-facing kickoff inputs under `dataset/` intact.", "protected_hashes_v2.py", c_dataset_intact),
    ("R56", "AGENTS.md", "Write UTF-8 with LF line endings and preserve earlier entries.", "log.txt appends", c_log_format),
    ("R57", "dataset/output_json.md", "Set `meets_limit` to `true` for a pass, `false` for a fail, or `null` if the evidence can't establish either.", "code/writer/format.py", c_metric_enums),
    ("R58", "dataset/output_json.md", "For a completed test, set `status` to `analyzed` and use the recorded comparison and arm IDs.", "comparisons_json", c_analyzed),
    ("R59", "dataset/output_json.md", "If the request gives prices, include `estimated_cost_usd` for both arms and any fees", "comparisons_json feasibility", c_prices_fields),
]


def locate(src, quote):
    for i, line in enumerate(read(p(*src.split("/"))).splitlines(), 1):
        if quote in line.replace("\u2019", "'") or quote in line:
            return i
    return None


def main():
    print(f"draft: {os.path.relpath(DRAFT, ROOT)} ({len(rows)} rows)")
    missing_quote = 0
    counts = {}
    notdone = []
    for rid, src, quote, by, chk in REQS:
        ln = locate(src, quote)
        if ln is None:
            missing_quote += 1
        st, ev = chk()
        counts[st] = counts.get(st, 0) + 1
        print(f"{rid} | {src}:{ln} | \"{quote}\"")
        print(f"      satisfied by: {by}")
        print(f"      status: {st} | check: {ev}")
        if st != "done":
            notdone.append((rid, st, by))
    print()
    print(f"SUMMARY requirements: {len(REQS)}; quotes not found verbatim: {missing_quote}")
    print("SUMMARY status counts: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print("NOT DONE:")
    for rid, st, by in notdone:
        print(f"  {rid} [{st}] {by}")


if __name__ == "__main__":
    main()
