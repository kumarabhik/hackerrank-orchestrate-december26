"""Acceptance checks for Kiro tasks (AGENTS.md R8). Owned by the claude-code side; Kiro must not edit this file.

    python -I docs/checks/kiro_accept.py task01      (one task)
    python -I docs/checks/kiro_accept.py all         (every task; prints a summary table)

Each check prints its evidence and ends with "RESULT taskNN: ACCEPT | REJECT | NOT DELIVERED | BLOCKED (reason)".
Exit code: 0 if every requested task is ACCEPT, else 1. No network, no API key. Keys are blanked in child processes.
Run from the repository root.
"""
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path.cwd()
PY = sys.executable
KEY_RE = re.compile(r"gsk_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}|"
                    r"ghp_[A-Za-z0-9]{36}|xox[bpa]-[A-Za-z0-9-]{10,}|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def out(*a):
    print(*a, flush=True)


def env_no_keys():
    e = dict(os.environ)
    for k in ("GROQ_API_KEY", "OPENAI_API_KEY"):
        e[k] = ""
    return e


def run(cmd, timeout=600):
    out("$ " + " ".join(str(c) for c in cmd))
    p = subprocess.run([str(c) for c in cmd], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, env=env_no_keys())
    text = (p.stdout or "") + (p.stderr or "")
    for line in text.strip().splitlines()[-12:]:
        out("   | " + line)
    out(f"   exit={p.returncode}")
    return p.returncode, text


def key_free(paths):
    hits = 0
    for p in paths:
        p = Path(p)
        files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()] if p.exists() else []
        for f in files:
            try:
                hits += len(KEY_RE.findall(f.read_text(encoding="utf-8", errors="ignore")))
            except OSError:
                pass
    out(f"key-pattern matches in delivered files: {hits}")
    return hits == 0


def unittest_check(test_file, min_tests, must_contain):
    f = ROOT / test_file
    if not f.exists():
        return "NOT DELIVERED", f"{test_file} missing"
    src = f.read_text(encoding="utf-8")
    names = re.findall(r"def (test_\w+)", src)
    missing = [w for w in must_contain if not any(w in n for n in names)]
    out(f"test functions: {len(names)} (minimum {min_tests}); required name fragments missing: {missing or 'none'}")
    rc, text = run([PY, "-I", str(f)])
    m = re.search(r"Ran (\d+) tests?", text)
    ran = int(m.group(1)) if m else 0
    ok = rc == 0 and re.search(r"^OK", text, re.M) and ran >= min_tests and not missing and key_free([f])
    return ("ACCEPT" if ok else "REJECT"), f"ran={ran}"


# ----------------------------------------------------------------------------- tasks
def task01():
    return unittest_check("code/tests/test_solver.py", 8,
                          ["budget", "scope_cap", "ad_cap", "indivisible", "tie", "non_optimal", "empty", "null_cap"])


def task02():
    if not (ROOT / "code/evidence/cutoff.py").exists():
        if (ROOT / "code/tests/test_cutoff.py").exists():
            return "BLOCKED", "tests delivered; code/evidence/cutoff.py (roadmap P1.3, claude-code) not written yet"
        return "NOT DELIVERED", "code/tests/test_cutoff.py missing (and P1.3 not done)"
    return unittest_check("code/tests/test_cutoff.py", 10,
                          ["pick_snapshot", "select_limit", "pooled_primary", "pooled_secondary", "equality", "pending",
                           "unavailable", "after_as_of"])


def task03():
    return unittest_check("code/providers/test_providers_extra.py", 8,
                          ["jpeg", "webp", "unsupported", "redact", "backoff", "cache_file", "usage_fields", "list_models"])


def task04():
    f = ROOT / "code/README.md"
    if not f.exists():
        return "NOT DELIVERED", "code/README.md missing"
    t = f.read_text(encoding="utf-8")
    heads = [h.strip().lower() for h in re.findall(r"^#+\s*(.+)$", t, re.M)]
    need = ["setup", "run", "dry run", "tests", "outputs", "troubleshooting", "reproducibility", "secrets", "planned"]
    miss = [n for n in need if not any(h.startswith(n) for h in heads)]
    words = len(re.findall(r"\S+", t))
    has_bash, has_ps = "```bash" in t, "```powershell" in t
    paths = sorted(set(re.findall(r"`((?:code|docs|dataset)/[^`\s]+)`", t)))
    planned_part = t.split("Planned", 1)[1] if "Planned" in t else ""
    bad = [p for p in paths if not (ROOT / p.rstrip("/")).exists() and p not in planned_part]
    out(f"headings missing: {miss or 'none'}; words: {words} (max 1500); bash block: {has_bash}; powershell block: {has_ps}")
    out(f"repo paths cited: {len(paths)}; missing and not under 'Planned': {bad or 'none'}")
    ok = not miss and words <= 1500 and has_bash and has_ps and not bad and key_free([f])
    return ("ACCEPT" if ok else "REJECT"), f"words={words}"


ALLOWED_PH = {"requirement", "ad_copy", "cta", "image_ref", "frame_ms", "segment_id", "prompt_version"}
TEMPLATES = {"creative_text_check.md": {"requirement", "ad_copy", "cta"},
             "creative_image_check.md": {"requirement", "image_ref"},
             "creative_video_frame_check.md": {"requirement", "image_ref", "frame_ms", "segment_id"}}


def task05():
    d = ROOT / "code/prompts"
    if not d.exists():
        return "NOT DELIVERED", "code/prompts/ missing"
    ok = True
    for name, req in TEMPLATES.items():
        f = d / name
        if not f.exists():
            out(f"{name}: missing"); ok = False; continue
        t = f.read_text(encoding="utf-8")
        ph = set(re.findall(r"\{(\w+)\}", t))
        unknown, missing = ph - ALLOWED_PH, req - ph
        has_ver = bool(re.search(r"^prompt_version:\s*\S+", t, re.M))
        has_schema = all(s in t for s in ('"verdict"', '"quote"', "pass", "fail", "unknown"))
        out(f"{name}: placeholders={sorted(ph)} unknown={sorted(unknown) or 'none'} missing={sorted(missing) or 'none'} "
            f"prompt_version line={has_ver} verdict/quote schema={has_schema}")
        ok &= not unknown and not missing and has_ver and has_schema
    ok &= key_free([d])
    return ("ACCEPT" if ok else "REJECT"), ""


def _eval_run(output_csv, report):
    return run([PY, "-I", "code/evaluation/main.py", "--requests", "dataset/sample_marketing_requests.csv",
                "--output", output_csv, "--report", report])


def task06():
    if not (ROOT / "code/evaluation/main.py").exists() or (ROOT / "code/evaluation/main.py").stat().st_size == 0:
        return "NOT DELIVERED", "code/evaluation/main.py empty"
    tmp = Path(tempfile.mkdtemp(prefix="kiro06_"))
    try:
        rep = tmp / "evaluation_sample.md"
        rc, _ = _eval_run("dataset/sample_output.csv", rep)
        ids = [r["case_id"] for r in csv.DictReader(open(ROOT / "dataset/sample_marketing_requests.csv", encoding="utf-8"))]
        rows = re.findall(r"^\|\s*(case_\d+)\s*\|\s*(PASS|WARN|FAIL)\s*\|", rep.read_text(encoding="utf-8"), re.M) if rep.exists() else []
        got = [c for c, _ in rows]
        out(f"clean run: verdict rows={len(rows)} (expect {len(ids)}); ids match request file once each: {sorted(got) == sorted(ids)}; "
            f"FAIL rows={sum(1 for _, v in rows if v == 'FAIL')} (expect 0)")
        # corrupted copy: break one budget reconciliation
        src = list(csv.DictReader(open(ROOT / "dataset/sample_output.csv", encoding="utf-8", newline="")))
        victim = src[0]["case_id"]
        src[0]["unallocated_budget_usd"] = str(float(src[0]["unallocated_budget_usd"]) + 1)
        bad = tmp / "corrupt_output.csv"
        with open(bad, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(src[0].keys())); w.writeheader(); w.writerows(src)
        rep2 = tmp / "evaluation_corrupt.md"
        rc2, _ = _eval_run(str(bad), rep2)
        t2 = rep2.read_text(encoding="utf-8") if rep2.exists() else ""
        m = re.search(rf"^\|\s*{victim}\s*\|\s*(PASS|WARN|FAIL)\s*\|(.*)$", t2, re.M)
        caught = bool(m and m.group(1) == "FAIL" and "budget" in m.group(2).lower())
        out(f"corrupted run: {victim} verdict={m.group(1) if m else None}; reason mentions budget: {caught}")
        ok = rc == 0 and len(rows) == len(ids) and sorted(got) == sorted(ids) and \
            all(v != "FAIL" for _, v in rows) and caught and key_free([ROOT / "code/evaluation"])
        return ("ACCEPT" if ok else "REJECT"), ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def task07():
    return unittest_check("code/evaluation/test_evaluation.py", 6,
                          ["header", "json", "budget", "duplicate", "missing_case", "unknown_case"])


def task08():
    b = ROOT / "code/evaluation/build_usage_report.py"
    pj = ROOT / "code/evaluation/pricing.json"
    if not b.exists() or not pj.exists():
        return "NOT DELIVERED", "build_usage_report.py or pricing.json missing"
    pricing = json.loads(pj.read_text(encoding="utf-8"))
    out(f"pricing.json recorded_on: {pricing.get('recorded_on')}; models priced: {len(pricing.get('models', {}))}")
    tmp = Path(tempfile.mkdtemp(prefix="kiro08_"))
    try:
        recs = [  # independent fixture written by the checker
            {"provider": "groq", "model": "m-a", "stage": "s", "case_id": "case_1", "input_tokens": 100, "output_tokens": 10, "cache_hit": False},
            {"provider": "groq", "model": "m-a", "stage": "s", "case_id": "case_2", "input_tokens": 200, "output_tokens": 20, "cache_hit": False},
            {"provider": "groq", "model": "m-a", "stage": "s", "case_id": "case_2", "input_tokens": 200, "output_tokens": 20, "cache_hit": True},
            {"provider": "openai", "model": "m-b", "stage": "s", "case_id": "case_3", "input_tokens": 50, "output_tokens": 5, "cache_hit": False},
        ]
        fx = tmp / "usage.jsonl"
        fx.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")
        rep = tmp / "usage_report.md"
        rc, _ = run([PY, "-I", str(b), "--usage", fx, "--pricing", pj, "--requests", "3", "--out", rep])
        t = rep.read_text(encoding="utf-8") if rep.exists() else ""
        live = [r for r in recs if not r["cache_hit"]]
        exp = {"calls": len(live), "in": sum(r["input_tokens"] for r in live), "out": sum(r["output_tokens"] for r in live)}
        exp["total"] = exp["in"] + exp["out"]
        exp["avg"] = round(exp["total"] / 3, 2)
        checks = {k: (str(v) in t) for k, v in exp.items()}
        per_model = all(m in t for m in ("m-a", "m-b"))
        out(f"expected (live calls only): {exp}; found in report: {checks}; per-model rows: {per_model}; "
            f"cache hits reported separately: {'cache' in t.lower()}")
        ok = rc == 0 and all(checks.values()) and per_model and "cache" in t.lower() and key_free([b, pj])
        return ("ACCEPT" if ok else "REJECT"), ""
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


TASKS = {f"task0{i}": f for i, f in enumerate([task01, task02, task03, task04, task05, task06, task07, task08], 1)}

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    want = sys.argv[1:] or ["all"]
    names = list(TASKS) if want == ["all"] else want
    results = {}
    for n in names:
        if n not in TASKS:
            out(f"unknown task {n}; choose from {list(TASKS)} or all"); sys.exit(2)
        out("=" * 70 + f"\n{n}\n" + "=" * 70)
        try:
            verdict, note = TASKS[n]()
        except Exception as e:  # noqa: BLE001 - report, do not hide
            verdict, note = "REJECT", f"checker error: {type(e).__name__}: {e}"
        results[n] = (verdict, note)
        out(f"RESULT {n}: {verdict}{' (' + note + ')' if note else ''}")
    if len(names) > 1:
        out("\n| task | result | note |\n|---|---|---|")
        for n, (v, note) in results.items():
            out(f"| {n} | {v} | {note} |")
    sys.exit(0 if all(v == "ACCEPT" for v, _ in results.values()) else 1)
