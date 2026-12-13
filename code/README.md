# Campaign budget agent: solution README

This folder is the solution for HackerRank Orchestrate December 2026, "Are the Campaigns Working?". It turns each
scored request into one row of `output.csv`: the ads and scopes to fund with amounts, the unallocated budget, the
primary and secondary metrics with the limit check, creative recommendations, comparisons, citations and a rationale.

## Ten-minute path

1. Put the contents of `code.zip` in the `code/` folder of a checkout of the challenge repository (the run reads
   `../dataset/`).
2. Install Python 3.11 and the three dependencies.
3. Run one command. It needs no API key and makes no model call (`--use-saved-verdicts`, offline mode is the
   default): the saved creative-gate verdicts and the cached model replies the submitted rows used are packed in
   `traces/gate/` and `traces/llm_cache/`. It rewrites `output.csv` at the repository root only when every check
   passes.

### Linux or macOS

```bash
git clone https://github.com/interviewstreet/hackerrank-orchestrate-december26.git
cd hackerrank-orchestrate-december26
mkdir -p code && unzip -o ../code.zip -d code        # adjust the path to where code.zip is
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r code/requirements.txt
python -B code/main.py --use-saved-verdicts
python -B code/evaluation/main.py --draft output.csv  # evaluator on the written file
python -B -m unittest discover -s code/planner -p "test_*.py"   # one of the test suites (each folder has its own)
```

### Windows PowerShell

```powershell
git clone https://github.com/interviewstreet/hackerrank-orchestrate-december26.git
cd hackerrank-orchestrate-december26
Expand-Archive -Path ..\code.zip -DestinationPath .\code -Force   # adjust the path to where code.zip is
py -3.11 -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r code\requirements.txt
py -B code\main.py --use-saved-verdicts
py -B code\evaluation\main.py --draft output.csv
py -B -m unittest discover -s code\planner -p "test_*.py"
```

Expected output of the run: `rows 500; ids match the scored file True; header exact True`, `text: LLM 11, template
489`, `validator failures: 0`, `evaluator: PASS 101, PENDING 382, WARN 17, FAIL 0`, `written: output.csv (500 rows)`.
The file is byte-identical across runs, with or without a key (sha256
`9dd10a618d06e314b77778cf424bf208f614c6e523a8d8a643595a34832169c8` for the submitted file).

### Live mode (optional, uses the Groq API)

Copy `.env.example` to `.env` at the repository root and fill in `GROQ_API_KEY`, `GROQ_TEXT_MODEL`
(`openai/gpt-oss-120b`) and `GROQ_VISION_MODEL` (`qwen/qwen3.8-27b`). Then:

```bash
python -B code/main.py --mode live --live-cap 40 --live-tests-first
```

Planner text is written for up to 40 calls (with `--live-tests-first`, only for requests whose question asks for a
test); the rest get template text. Calls are paced to `GROQ_TPM` tokens per minute, a 429 waits the time the server
asks for (up to 120 s; a longer wait stops the planner), and every call is logged to `code/traces/usage.jsonl`.

## How it works

| Stage | Code | What it does |
|---|---|---|
| Evidence | `evidence/` | Joins scopes, deliveries, outcome and secondary reports and ad limits for each request, using only records dated on or before `as_of` (latest snapshot per delivery). |
| Solver | `solver/` | Exact MILP (scipy `milp`): maximise the objective's efficiency within the budget, scope caps, ad limits, all-or-nothing bookings and shared caps stated in the question. Only eligible client ads whose secondary metric is confirmed and meets the limit are fundable. |
| Creative gate | `gate/` | Text requirements in the question are judged by the text model with a verbatim quote from the ad copy; visual and mixed requirements stay unknown and are excluded (D3). The verdicts of the live run are saved in `traces/gate/`. |
| Directives | `extract/` | The text model reads per-ad values, test prices, caps and deadlines from the question; every value must appear in the question (D10, E61). The run reads cached replies only. |
| Planner | `planner/` | One model call per case writes creative recommendations, comparisons and the rationale. It cannot change amounts, statuses or values; every id, timestamp and number it writes is checked against the evidence and a list of derived values computed in code. |
| Media | `media/` | Image captions keyed by sha256 (S6). |
| Validator | `validator/` | Invariants I1 to I13: budget balance, eligibility, ad and scope caps, cutoff dates, pending values written as null, JSON format, shared caps, claim check (I12) and the requested test (I13). |
| Evaluator | `evaluation/` | One verdict per case (PASS, PENDING, WARN, FAIL), recomputing the numbers from the raw tables; `evaluation/evaluation.md` lists them. |
| Writer | `writer/` | Exact header from `dataset/output.csv`, UTF-8, LF, compact JSON, null for pending, 0 for measured zero. |

**Comparisons.** A completed A/B test is used when its arms' deliveries belong to the case and it was reported by
`as_of`. Code computes each arm's spend, outcomes, cost per outcome and secondary rate; the planner describes them and
may credit a single element only when the test isolates it. When the question asks for a test, the row carries a
proposed comparison with arms, what changes, what stays fixed and a decision rule; test costs come from code
(`estimated_cost_usd` = two arms x the per-arm price, `available_for_test_usd` = budget left after rollout), never
from the model.

**How the evaluator reviews decisions.** Evidence: cited ids exist and are dated on or before `as_of`; funded scopes
are the case's and eligible. Reasoning: spend, outcomes, primary and secondary values are recomputed independently.
Decision: the allocation stays within the budget and the shared cap; a case that depends on a stage that was not run
for it is PENDING, never PASS.

**Cost and nondeterminism.** The submitted run made no model call; its 11 LLM rows reuse 20 planner calls of earlier
live runs (see `evaluation/usage_report.md`). Model replies are cached by a hash of the full request (model,
temperature, max_tokens, prompt and parameters), so a re-run with the same inputs reuses them and costs nothing. The
solver and every check are deterministic. A new live call can return different text; it is checked the same way.

## Known limits

- **Template rows: 489 of 500.** 11 scored rows have LLM planner text (11 of the 68 questions that ask for a test,
  in case_id order); the daily call budget ran out before the rest. Every template row says "Template text" in its
  rationale. For a question that asks for a test, the template adds a proposed comparison whose decision rule uses only
  the request's primary metric and secondary limit; template rows have no creative recommendation.
- **Open items that affect scoring:**
  - E74: visual and mixed creative requirements are excluded by rule, so 15 of the 20 requests with a creative
    requirement fund nothing (17 rows have no allocation in total).
  - E80: directive extraction missed a hyphenated "$25-per-arm" price on a sample; scored rows carry no test-cost
    fields because no scored request has cached directives with a per-arm price.
  - S6 media: 12 of 56 unique images are captioned and no video frame is; captions are not yet used by the gate.
  - E79 (judgement part): beyond meets / does-not-meet, claims are not checked by code; a model judge was not run.
  - Evaluator PENDING 382: those cases depend on directive extraction, media or planner text that was not run.
- **Rules tuned to the worked samples:** the trigger words of I13 ("the question asks for a test") were calibrated
  on the 37 worked samples so that exactly the 7 samples with a proposed test trigger it ("testable" was added after
  case_30). The derived-value list gained per-ad totals after case_06, and the claim check gained region narrowing
  after case_03. On new requests these rules may miss or over-trigger.
