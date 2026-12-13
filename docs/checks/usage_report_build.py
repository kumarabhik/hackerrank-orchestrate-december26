"""Build code/evaluation/usage_report.md from code/traces/usage.jsonl, output.csv and the saved Groq model list.

- Submitted run: the run that wrote output.csv (its trace folder is code/traces/runs/run_<stamp>/, named with --run).
  Its live calls are the usage lines between its start and end times (taken from its trace files).
- Development calls: every usage line, per model and stage, so the reader can see what the build cost.
- Pricing: the per-token "pricing" field (prompt, completion) of docs/checks/groq_models_<stamp>.txt, with its fetch
  date. A model with no pricing entry gets "cost not estimated".
- Template-row count: output.csv rows whose rationale says "Template text".
Run: python -B -I docs/checks/usage_report_build.py --run code/traces/runs/run_<stamp>
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
ap = argparse.ArgumentParser()
ap.add_argument("--run", required=True)
ap.add_argument("--source-window", nargs=2, metavar=("START", "END"), default=None,
                help="UTC window of the live runs whose cached replies the submitted run reuses")
a = ap.parse_args()
lines = [json.loads(l) for l in (ROOT / "code/traces/usage.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
models_file = sorted((ROOT / "docs/checks").glob("groq_models_2*.txt"))[-1]
fetched = models_file.read_text(encoding="utf-8").splitlines()[0].replace("#", "").strip()
price = {}
for l in models_file.read_text(encoding="utf-8").splitlines():
    if l.startswith("{"):
        m = json.loads(l)
        if m.get("pricing") and "prompt" in m["pricing"] and "completion" in m["pricing"]:
            price[m["id"]] = (float(m["pricing"]["prompt"]), float(m["pricing"]["completion"]))
run = ROOT / a.run
times = []
for p in run.glob("case_*.json"):
    times.append(p.stat().st_mtime)
from datetime import datetime, timezone  # noqa: E402
t0 = datetime.fromtimestamp(min(times), timezone.utc).isoformat(timespec="milliseconds") if times else ""
t1 = datetime.fromtimestamp(max(times), timezone.utc).isoformat(timespec="milliseconds") if times else ""
run_lines = [u for u in lines if t0 and t0 <= u["timestamp"] <= t1 and u.get("status") != "cache_hit"]
rows = list(csv.DictReader(open(ROOT / "output.csv", encoding="utf-8", newline="")))
n_req = len(rows)
n_tpl = sum("Template text" in r["rationale"] for r in rows)


def live(u):
    return u.get("status") != "cache_hit" and u.get("cache_hit") is not True


agg = defaultdict(lambda: [0, 0, 0, 0])            # calls, failed, input, output
for u in lines:
    if not live(u):
        continue
    k = (u.get("provider") or "", u.get("model") or "(models list)", u.get("stage") or "")
    agg[k][0] += 1
    agg[k][1] += str(u.get("status", "")).startswith("failed")
    agg[k][2] += int(u.get("input_tokens") or 0)
    agg[k][3] += int(u.get("output_tokens") or 0)
per_model = defaultdict(lambda: [0, 0, 0, 0])
for (prov, model, stage), v in agg.items():
    for i in range(4):
        per_model[(prov, model)][i] += v[i]


def cost(model, inp, outp):
    if model not in price:
        return None
    pi, po = price[model]
    return inp * pi + outp * po


md = ["# Token usage and cost", "",
      "## Submitted run (the run that wrote output.csv)", "",
      f"- Run trace folder: `{run.relative_to(ROOT / 'code').as_posix()}` (inside code.zip); requests in the run: {n_req}.",
      f"- Live model calls in the run: {len(run_lines)}. Input tokens: {sum(int(u.get('input_tokens') or 0) for u in run_lines)}. "
      f"Output tokens: {sum(int(u.get('output_tokens') or 0) for u in run_lines)}.",
      f"- Total tokens: {sum(int(u.get('input_tokens') or 0) + int(u.get('output_tokens') or 0) for u in run_lines)}; "
      f"average per request: {sum(int(u.get('input_tokens') or 0) + int(u.get('output_tokens') or 0) for u in run_lines) / max(n_req, 1):.1f}.",
      f"- Estimated cost: ${sum(cost(u['model'], int(u.get('input_tokens') or 0), int(u.get('output_tokens') or 0)) or 0 for u in run_lines):.4f}; "
      f"per request: ${sum(cost(u['model'], int(u.get('input_tokens') or 0), int(u.get('output_tokens') or 0)) or 0 for u in run_lines) / max(n_req, 1):.6f}.",
      f"- Rows with template text (no LLM planner text): {n_tpl} of {n_req}. The run was made in offline mode "
      f"(`python -B code/main.py --use-saved-verdicts`): it reads the saved creative-gate verdicts and the packed cached "
      f"model replies (`traces/llm_cache/`) and makes no call.",
      ]
if a.source_window:
    sw = [u for u in lines if a.source_window[0] <= u["timestamp"] <= a.source_window[1] and live(u)
          and u.get("stage") in ("planner", "directive_extract")]
    si, so = sum(int(u.get("input_tokens") or 0) for u in sw), sum(int(u.get("output_tokens") or 0) for u in sw)
    sc = sum(cost(u["model"], int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)) or 0 for u in sw)
    md += [f"- The {n_req - n_tpl} LLM rows reuse replies of the live runs between {a.source_window[0]} and "
           f"{a.source_window[1]}: {len(sw)} model calls ({dict(__import__('collections').Counter(u['model'] for u in sw))}), "
           f"input tokens {si}, output tokens {so}, total {si + so}, average per request {(si + so) / max(n_req, 1):.1f}, "
           f"estimated cost ${sc:.4f} (per request ${sc / max(n_req, 1):.6f})."]
md += ["", "## All model calls made while building the solution (development)", "",
      f"Pricing source: the `pricing` field (USD per token) of the Groq models endpoint, saved in "
      f"`docs/checks/{models_file.name}` ({fetched}). Failed calls (HTTP 429 and others) are counted as calls; they "
      f"report 0 tokens.", "",
      "| provider | model | stage | calls | failed | input tokens | output tokens | estimated cost (USD) |",
      "|---|---|---|---|---|---|---|---|"]
for (prov, model, stage), v in sorted(agg.items()):
    c = cost(model, v[2], v[3])
    md.append(f"| {prov} | {model} | {stage} | {v[0]} | {v[1]} | {v[2]} | {v[3]} | "
              f"{'cost not estimated' if c is None else f'{c:.4f}'} |")
md += ["", "### Per model", "", "| provider | model | calls | input tokens | output tokens | estimated cost (USD) |",
       "|---|---|---|---|---|---|"]
tot = [0, 0, 0, 0.0]
for (prov, model), v in sorted(per_model.items()):
    c = cost(model, v[2], v[3])
    md.append(f"| {prov} | {model} | {v[0]} | {v[2]} | {v[3]} | {'cost not estimated' if c is None else f'{c:.4f}'} |")
    tot[0] += v[0]
    tot[1] += v[2]
    tot[2] += v[3]
    tot[3] += c or 0
md += [f"| total | | {tot[0]} | {tot[1]} | {tot[2]} | {tot[3]:.4f} (models with a price) |", "",
       f"Average per scored request over all development calls: {(tot[1] + tot[2]) / max(n_req, 1):.1f} tokens, "
       f"${tot[3] / max(n_req, 1):.6f}.", "",
       "Nondeterminism: the solver, writer, validator and evaluator are deterministic; model replies are cached by a hash "
       "of the full request, so a re-run with the same inputs reuses them and costs nothing."]
out = ROOT / "code/evaluation/usage_report.md"
out.write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
print("\n".join(md))
print(f"\nwritten: {out.relative_to(ROOT).as_posix()}")
