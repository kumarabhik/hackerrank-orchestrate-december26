# DECISIONS v2

This file extends docs/DECISIONS.md (protected, unchanged). Each decision names the output file and line that prints its evidence. Evidence files: `docs/checks/fix_ab_output.txt` (run 1) and `docs/checks/fix_ab_output_run2.txt` (run 2, a separate process), both produced by `python -I docs/checks/fix_ab.py`.

## Fix A. Indivisible bookings are all-or-nothing

**Status: final.**

**Rule.** When the limit selected for a (request, ad, scope) row says "no partial placement" or "indivisible", the allocation to that row is either the full limit amount or zero. The MILP (`scipy.optimize.milp`, scipy 1.17.1) has one binary variable `y` per such row, with `x = amount * y` (code/solver/milp.py lines 61–71). The limit still has to fit the request budget and any stated scope cap, otherwise `y = 0`.

**Evidence.**
- Rows: `fix_ab_output.txt:27` prints "rows: 20 in 10 requests (scored 10, sample 0)". Both phrases appear in each of the 20 reasons ("indivisible": 20, "no partial placement": 20). The count of all ad_limits rows containing either phrase, over all dates and ads, is also 20 (`fix_ab_output.txt:6`); set equality with the 20 selected rows was not checked separately.
- Before: `fix_ab_output.txt:115` prints "partial bookings (rows): before (decisions.py BASE) 10; after 0".
- Changed plans: 10 case_ids (case_54, case_63, case_197, case_247, case_307, case_308, case_440, case_477, case_520, case_586). Each previously booked two ads in the scope with a partial amount on one of them. Each now books one ad at its full amount and leaves the remainder unallocated ($7 to $16). No plan outside these 10 changed (`fix_ab_output.txt`, "changed plans outside the 10 requests … 0").
- Samples: `fix_ab_output.txt:140` prints "sample matches: 37 of 37". None of the 20 rows belongs to a sample request.
- Control: with the indivisible rows switched off, the new solver reproduces `decisions.py` in all scored requests (0 differences), so the constraint is the only change.
- Determinism: `fix_ab_output.txt:146` prints 0 differing requests between two passes in one process. Two separate processes print the same plan signature `8ef5571e…facff1afd`, and their output files are byte-identical.

**Limits of this evidence.**
- "Previous decisions output" is `dec.BASE`, the in-process plans of docs/checks/decisions.py. Those plans were never saved to a file; decisions_output.txt prints only summaries. Block 2a.5 re-ran that code fresh and saved the plans: `docs/checks/plans_before_fixA.json` (sha256 026cc00c…7ab5c) and `docs/checks/plans_after_fixA.json` (sha256 036af79d…91942), `plans_fixA_output.txt` lines 9 and 14.
- The solver file was already present as a DRAFT from the interrupted run. This session reviewed it, checked it against three synthetic cases and the 500-request run, and left it unchanged.
- Counts use the 500 scored requests plus the 37 sample requests (537 in total). "500 requests" in the task means the scored file.

## D1. A NULL scope max_spend means no scope cap

**Status: final. The user can override it.** To override, change the NULL reading in `decisions.fundable` (`null_cap`) and re-run `fix_ab.py`; Fix B's flag list then needs a recount.

**Rule.** A scope whose `max_spend_usd` is NULL has no scope cap. Ad limits and the request budget still bind. An allocation into a NULL-cap scope whose amount exceeds the pooled spend of that (ad, scope) pair on deliveries on or before `as_of` carries the rationale flag "funded above observed historical spend". The flag is for review; it changes no allocation. Implementation: `code/solver/flags.py`, `rationale_flags`.

**Evidence** (`fix_ab_output.txt`, step 8).
- Line 152: 69 allocations into NULL-cap scopes in 67 requests (all scored; none in the samples). No row lacks positive history.
- Line 154: 5 rows above 1.0, in 5 requests: case_70, case_74, case_348, case_422, case_634.
- Line 156: maximum ratio 2.06 (case_74, ad_127, scope_352: funded $160 against $77.56 of history).
- The flagged rows are saved in `docs/checks/fix_b_flags.json`.

**Limits of this evidence.** No code writes output.csv yet. The flag exists as a function and a saved list; the pipeline that writes the rationale must call `rationale_flags`. The flag is not yet in any output row.

## Block 2a.5 confirmation of Fix A (evidence: `docs/checks/plans_fixA_output.txt`)

**Fix A stays final.** Re-confirmed from the saved files without a solver run: `docs/checks/verify_saved_plans_20261212T182945Z.txt` prints both JSON hashes as MATCH, 500 cases each, and "matches the expected 10: True". Every challenge step passed:
- Plan diff before/after, read back from the two saved files: exactly the 10 expected case_ids differ (line 31, "CHECK 5 … OK").
- Four synthetic cases pass: budget fits, budget one dollar short, exact fit, scope room below the booking (line 59, "synthetic cases passed: 4 of 4").
- In all 10 changed requests an independent exact dynamic programme finds no plan with a higher value or more spend (line 96, "requests with a better plan: 0 of 10"). Solver status is 0 for every solve. HiGHS status 0 means optimal within its default relative gap of 1e-4, so the exact claim rests on the dynamic programme, not on the status.
- Leftover budget of $7 to $16 in those requests cannot fund the other row in the scope: that row is an all-or-nothing booking of $53 to $75 (`plans_fixA_output.txt`, step 7 "unfunded fundable rows").
- NULL-cap count: before 75 allocations in 67 requests, after 69 in 67 (lines 101–102). Six requests (case_63, case_197, case_440, case_477, case_520, case_586) went from two NULL-cap allocations to one; the other four changed requests sit in capped scopes. Net removed: 6 (line 110).

## Fix B: status of the output implementation

**Decision D1: final (unchanged).** **Output status: in code, not yet in output.** (Block 2a.5 wrote this as "recorded, not in output"; the meaning is the same.)
- Code: `code/solver/flags.py` (`rationale_flags`) and `code/solver/rationale.py` (`build_rationale`, appends "; funded above observed historical spend" to the rationale text). Five offline unit tests pass (`python -B -I -m unittest discover -s code/solver -p "test_rationale.py" -v`).
- Rows: `docs/checks/step9_10_output.txt` line 30 prints the rationale of case_74 with the flag; line 31 prints an unflagged row without it.
- History window: line 25 of the same file: every delivery used in the 5 flagged rows is dated on or before as_of; the ratios are unchanged.
- No output.csv is written in this block, so the flag is not in the deliverable yet.

## D3. Creative gate (Fix C)

**Status: final (Block 5c).** Live run `docs/checks/gate_live_run_20261213T064935Z.txt`: 40 pairs judged; 22 live calls (cap 40), 0 provider errors, 0 quote rejections; verdicts pass 6, fail 5, unknown 29 (9 mixed passes capped to unknown, 18 visual-only pairs not sent); every pass has a quote the code found verbatim in the ad copy or CTA; 7 keyword passes demoted (coverage 1.00, model not pass); 17 scored plans change; samples 37/37. Verdicts saved in `gate_verdicts_20261213T064935Z.json`. The gate's max_tokens was raised from 120 to 1000 before the run because the text model reasons before answering (D9). Open consequence: E74 (visual and mixed requirements excluded until visual evidence exists).

Earlier status: provisional. It becomes final only after GROQ_API_KEY is set and the gate has run on the 40 (request, ad) pairs.

**Rule (code/gate/creative.py).**
- Visual-only requirements are unknown and never reach a model.
- Text and mixed requirements go to the configured Groq text model through code/providers/ only, at temperature 0. The reply must be one of pass, fail or unknown, with a verbatim quote from ad_copy or cta.
- A pass or fail whose quote is not verbatim becomes unknown, and `quote_rejections` counts it.
- A mixed pass is capped to unknown, because the visual part is unverified.
- Keyword coverage only orders candidates.
- At most 40 live calls, cached on disk by a hash of the prompt. Cached answers are still served after the cap.
- With no GROQ_API_KEY no call is made and the status reads "gate skipped: no GROQ_API_KEY".
- Gate decision: fail is excluded, unknown is excluded and listed for review, pass is eligible. Ties are then broken by efficiency, ad_id, scope_id.

**Offline evidence.**
- `docs/checks/gate_tests_output_20261212T184435Z.txt`: "Ran 10 tests … OK". The tests cover a verbatim quote accepted, a non-verbatim quote rejected and counted, keyword coverage 1.00 still unknown, a 40-call cap (45 prompts → 40 live calls, 5 refused), a cache hit with no second call, the no-key path, and a visual requirement that never reaches the model.
- The first run failed one test because of a test-data error; that output is kept in gate_tests_output_20261212T184422Z.txt.
- `docs/checks/gate_nokey_check_20261212T184516Z.txt` (no key):
  - 20 requests have a creative requirement: 9 visual, 6 mixed, 5 text.
  - There are 40 pairs; 22 of them have a text or mixed requirement.
  - All 40 pairs are unknown and 0 calls were made.
  - 20 scored plans change against the gate-free plans; 22 requests have no allocation (2 already empty without the gate).
  - Samples: 37 of 37.

**What is missing for final:** a live run with the key; verdict totals, quote rejections and calls used from that run; and the sample check repeated afterwards.

## The 500-row run

**Blocked on GROQ_API_KEY.**
- `code/main.py` stops before any output: `docs/checks/guard_check_20261212T184707Z.txt` prints exit code 2, "STOPPED: GROQ_API_KEY is not set, and 11 requests have 11 text or mixed creative requirements …", and "files added at the repo root: []".
- With the key set, it still stops with exit code 3, because the allocation pipeline that writes output.csv is not implemented yet (roadmap P3.5 / P6.4).

## D9. Groq model names (Block 3 steps 4–7; final in Block 4b)

**Status: final (Block 4b).** Text: `openai/gpt-oss-120b`. Vision: `qwen/qwen3.8-27b`. The history below is kept.

**Block 3 status: provisional, NOT confirmed live.** Both ids configured in .env at that time were missing from the live Groq list, so no generation call was made with either.

**Live check** (2026-12-12, clock 19:59:43Z):
- `docs/checks/groq_models_20261212T195943Z.txt`: 11 models with non-secret fields.
- `docs/checks/groq_live_check_20261212T195943Z.txt`: the check output.

| Role | Variable | Configured id | In the live list | Result |
|---|---|---|---|---|
| text | GROQ_TEXT_MODEL | `llama-3.3-70b-versatile` | no | step 5 stopped; closest by spelling: `allam-2-7b` (a string match, not a recommendation) |
| vision | GROQ_VISION_MODEL | `llama/llama-4-scout-17b-16e-instruct` | no | step 6 stopped; no vision call |

**What the live list shows** (`docs/checks/groq_models_table.py` over the saved file):
- The list marks capability with `input_modalities`, `output_modalities` and `supported_features`.
- **Image input:** only `qwen/qwen3.8-27b` lists image input.
- **Text in and text out:** `allam-2-7b`, `meta-llama/llama-prompt-guard-2-22m`, `meta-llama/llama-prompt-guard-2-86m`, `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `openai/gpt-oss-safeguard-20b`, `qwen/qwen3.8-27b`.

**User decision (open).** Set GROQ_TEXT_MODEL and GROQ_VISION_MODEL in .env to ids from this list, then re-run `python -B -I docs/checks/groq_live_check.py` (at most 3 calls).

**Block 4 update (2026-12-13).**
- **Chosen ids:** the user chose GROQ_TEXT_MODEL = `openai/gpt-oss-120b` and GROQ_VISION_MODEL = `qwen/qwen3.8-27b`. Both are in the live list again today (`docs/checks/groq_models_20261213T051804Z.txt`), and `qwen/qwen3.8-27b` lists image input.
- **What the check found:** the live check (`docs/checks/groq_live_check_20261213T051804Z.txt`) still read the earlier ids from .env (`llama-3.3-70b-versatile`, `llama/llama-4-scout-17b-16e-instruct`), and both were "no match".
- **Why:** .env was last modified at 2026-12-12T19:54:54Z (file metadata only; the file was not opened), so the new names have not been saved to it yet.
- **Status: provisional.** It becomes final when a re-run of groq_live_check.py prints "match" for both and gets a text reply and a vision reply.

**Block 4b update (2026-12-13). Status: final.**
- **Names:** .env was saved at 2026-12-13T05:28:55Z (metadata). Through the loader both names match the live list (`docs/checks/model_name_check_20261213T052932Z.txt`), and GROQ_VISION_MODEL lists image input.
- **Text** (`openai/gpt-oss-120b`): `docs/checks/groq_live_check_20261213T053027Z.txt` prints "GROQ_TEXT_MODEL: match" and a reply 'OK', and the API reports the configured id.
- **Vision** (`qwen/qwen3.8-27b`):
  - The first call in that run failed with HTTP 400, "Image must have at least 32 pixels in each dimension". The 1×1 test image was below the API minimum; the model was not at fault.
  - The re-check with a 32×32 image (`docs/checks/vision_recheck_20261213T053348Z.txt`) prints "GROQ_VISION_MODEL: match", reply 'Red', and that the API reports the configured id.
- **Token limit:** both check calls used max_tokens 256, because the two models reason before answering.
- No id was chosen here.
- Recommendation, for the user to confirm:
  - **Text:** `openai/gpt-oss-120b` or `openai/gpt-oss-20b` (131072 context, json_mode and structured_outputs, which the gate's JSON verdict needs).
  - **Vision:** `qwen/qwen3.8-27b`, the only id with image input.
- These ids are hosted on Groq and called through the Groq endpoint, so D6 (Groq and OpenAI-compatible clients only, no Claude API) still holds.

## R2. Block size (AGENTS.md, Working rules v3)

**Status: final (set by the user in Block 3).**
- **Old rule:** "Work in blocks of 10 to 15 steps per session. Stop at the boundary."
- **New rule:** "Blocks have 10 to 20 steps. Blocks that change the solver or any figure have at most 15 steps."
- **Reason:** blocks that only add code, tests and records can run longer without losing control. Blocks that change allocations or reported numbers keep the tighter limit, because each changed figure needs its own printed check.
- Block 3 has 17 steps and does not change the solver.
- The text above "Working rules v3" in AGENTS.md is unchanged; `docs/checks/AGENTS_original.md` still holds the original.

## D12. The evaluator must fail on planted errors (Block 4f)

**Status: final.** Steps 4–6 of Block 4f passed.

**Rule.** Each kind of error found so far has a test that plants it in a real row, and the evaluator must return FAIL for each:
- over the shared cap (case_82);
- a funded scope that is not eligible (case_16);
- a cited record dated after as_of;
- a pending value written as 0 (case_58);
- a total allocation above the budget, even when a negative unallocated amount keeps the balance (case_02);
- a wrong metric value;
- a scope from another case;
- an unknown id.

The evaluator must also accept a measured zero (case_170, a confirmed secondary rate of 0) and fail null written in its place.

**New checks** (code/evaluation/evaluator.py):
- **E7:** total allocation ≤ budget, and unallocated ≥ 0.
- **E8, shared cap:** the cap is read by the evaluator's own parser from the question; the covered scopes come from the raw case_scopes table; the raw delivery_report lists where the named ads delivered. It FAILs when the draft allocates more than the cap to the named ads.

**Evidence.**
- `evaluator_tests_output_20261213T061330Z.txt`: "Ran 12 tests … OK".
- `nullzero_tests_output_20261213T061330Z.txt`: "Ran 3 tests … OK".
- `evaluator_samples_20261213T061437Z.txt`: "PASS 23, PENDING 14, WARN 0, FAIL 0", unchanged.
- `evaluator_scored_20261213T061439Z.txt`: "PASS 209, PENDING 289, WARN 2, FAIL 0".
- `pending_breakdown_20261213T061530Z.txt`: "E8 shared-cap check ran on 18 requests; over the cap: 0".

**Limit (E70).** PASS means every built check passes. It does not mean the case is complete: 108 of the 209 PASS cases still depend on S4 or S6.

## D11. Shared caps stated in the question are hard constraints (E62, Block 4d)

**Status: final.** Steps 7–12 of Block 4d passed.

**Rule.**
- A shared cap stated in a request's question is a hard constraint on the total allocated to the ads it covers, across every scope of the request.
- The cap in force is the latest "shared cap published and effective on DATE was/is $X" sentence with DATE on or before as_of.
- Existing ad limits, scope caps, the all-or-nothing rule and the budget still apply.
- Implementation: code/solver/textcaps.py (parser), `group_caps` in code/solver/milp.py, plan_request in code/solver/allocate.py. Validator invariant I11.

**Meaning used (pooled across scopes), with evidence** (`docs/checks/shared_cap_read_20261213T055648Z.txt`):
- All 18 questions say "The shared cap covers ad_X and ad_Y together", naming two ads and no scope.
- "Shared" and "together" pool the spend of the named ads.
- No sentence restricts the cap to a market or scope.
- Read as "pooled across scopes": 18; "per scope": 0; "ambiguous": 0. No question was needed.
- A question with a cap amount but no coverage sentence raises AmbiguousCap instead of being guessed (test `test_cap_without_coverage_is_not_guessed`).

**In force:** 18 of 18 at as_of (same file, step 3).

**Checks.**
- `milp_tests_output_20261213T055832Z.txt`: 9 of 9 pass. Under the cap, the plan is unchanged; over the cap, it is reduced to fit; at the cap, it is accepted; a zero cap allocates nothing; only the named ads are bound; the cap also works with an all-or-nothing row.
- `textcap_resolve_20261213T055908Z.txt`:
  - 9 plans changed, exactly the 9 that were over. Each is now at its cap; for example case_82 went from 125 to 110 against a cap of 110.
  - 18 of 18 are at or below the cap.
  - 978 MILP solves, all status 0 (optimal).
  - Samples 37/37; determinism 0 differences.
  - New plans: `plans_after_textcap_20261213T055908Z.json`.
- `validator_500_20261213T060021Z.txt`: I1–I11 on 500 plans, 0 failures. The first run found an unrelated writer bug (E66).
- `sample_writer_check_20261213T060042Z.txt`: 0 mismatches on the solver-producible fields.
- `evaluator_before_after_20261213T060130Z.txt`: samples PASS 23 / PENDING 14 before and after; scored PASS 209 / PENDING 289 / WARN 2 / FAIL 0, with 0 verdict changes. The evaluator has no shared-cap check (E68).

**Limit.** No sample request has a shared cap, so the 37/37 sample check cannot test this rule (E65).

## D10. S4 acceptance rule (stricter, Block 4c) and the extractor schema

**Status: final (set by the user in Block 4c).**

**Rule.** S4 passes for the 500-row run only if:
- every checkable field on the 6 self-check and 2 sample requests matches, with zero mismatches;
- no case failed;
- every rejected value is explained;
- the detector check over the 500 scored questions shows zero misses.

**Reason.** In Block 4b the earlier rule allowed an "explained" mismatch. The explanation there pointed at a defect that could recur in 14 scored requests. A mismatch on a request with a known answer is now always a block.

**Schema change (prompt extract-v2, then extract-v3; code/extract/extractor.py).**
- **Test prices:** they have their own field, `test_prices: [{amount_usd_per_arm, quote}]`, with one amount per arm. The prompt says never to put a test price in per_ad_values.
- **per_ad_values:** an `ad_id` must have the form ad_ followed by digits and must appear in the question text. The placeholder `ad_N` is rejected ("not an ad id").
- **Example:** the schema example is marked "EXAMPLE ONLY" and uses made-up text, with the ad id `ad_000`, which does not exist in the dataset and is rejected if copied.
- **v3 fields:** v3 adds `caps`, `scenario_spends` and `test_deadlines`. The Block 4c detector check found requests that state these kinds and that the first detector missed.

**Evidence.**
- extract_tests_output_20261213T054428Z.txt: "Ran 15 tests … OK".
- detector_check_20261213T054208Z.txt: 126 misses. detector_check_20261213T054429Z.txt: 0 misses.
- extract_compare_20261213T054544Z.txt: case_636 "test price per arm (USD) expected [25.0] extracted [25.0] -> match".

**Result under this rule (s4_decision_4c_20261213T054633Z.txt): S4 blocked.**
- The self-check matched 4 of 6, because the model's quotes were not verbatim for case_44 and case_158.

## D8. Output pipeline build order (E41)

**Status: provisional.** It becomes final when step 1 (writer and validator) passes its acceptance check in docs/PIPELINE_PLAN.md.

**Order.**
1. Writer and validator, with the evidence pack ported into code/evidence/.
2. Evaluator, deterministic checks.
3. Fix D smoke test, then the creative gate live run.
4. Directive extractor (LLM).
5. Planner text (LLM).
6. Media pre-pass (vision; blocked until a vision model is confirmed in the live list).
7. LLM judge and usage report, then the final 500-row run with the user's approval.

**Evidence.**
- **E41:** no pipeline writes the allocation records. code/main.py stops with exit 3 after pre-flight (guard_check_20261212T184707Z.txt), and code/evaluation/main.py is 0 bytes.
- **Stage statuses (docs/PIPELINE_PLAN.md "Stage status"):**
  - Solver: built. fix_ab_output.txt prints "sample matches: 37 of 37".
  - Creative gate: partial, offline only.
  - Evidence pack: partial, check code only (challenge.py:84 `candidates`).
  - Directive extractor: partial, rules only (decisions.py:51, :59, :158).
  - Writer and validator, planner, media pre-pass and evaluator: not built.
  - models.json lists only placeholder names, with no vision model enabled.

**Reason for the order.** Deterministic stages first, so a complete draft output can be checked (header, 500 case_ids, JSON cells, invariants) before any LLM text is added. Then key-gated stages in the order they affect amounts (gate, directives) and text (planner). Vision is last because it is blocked.

## D7. Where traces go (E36)

**Status: provisional.** It becomes final once the first real run puts scored traces in code/traces/ and a `--write` build of code.zip passes the key scan.

**Evidence (quoted).**
- SUBMISSION.md:13: "Include the scored agent traces and both reports."
- SUBMISSION.md:69: "Put the scored agent traces in `code.zip` and the generated allocation records in `output.csv`."
- README.md:111: `code.zip` holds "Runnable agent, evaluator, and tools, plus prompts, dependencies, configuration templates, a solution README, scored agent traces, and both evaluation reports".
- SUBMISSION.md:9: `chat_transcript.zip` holds "`log.txt` and `agent-trace.zip` at the root of the archive".
- SUBMISSION.md:62: "Use agent_trace_instructions.md to export the relevant sessions, inspect them, and create `agent-trace.zip`."
- agent_trace_instructions.md:5: "The trace archive for December is `agent-trace.zip`. Put it alongside `log.txt` inside `chat_transcript.zip`."

**Reading.** The spec names two kinds of trace:
- The solution's *scored agent traces* go in code.zip.
- The *coding-agent sessions* (Claude Code, Kiro) go in agent-trace.zip inside chat_transcript.zip.

code/traces/ holds runtime data of the solution, so it is the first kind.

**Rule.**
- code.zip includes code/traces/.
- The packaging script stops with exit code 2 if any packed file matches a key pattern.
- code/cache/ stays out of code.zip.
- Git still ignores both directories (.gitignore lines 11 and 12).
- agent-trace.zip is built separately from exported coding-agent sessions per agent_trace_instructions.md, not from code/traces/.

**Checks.** `docs/checks/package_dryrun_output_20261212T184300Z.txt` prints:
- "SELF-TEST 1 (exclusions; traces packed): PASS".
- "SELF-TEST 2 (key scan catches a leak in traces/): PASS".
- `git check-ignore` prints `.gitignore:11:code/traces/` for code/traces/ files.

The script change is in docs/checks/package_code_zip.py. The pre-edit copy is package_code_zip_pre_E36_20261212T184232Z.py.txt.

## D13. Zero outcomes under cost_per_outcome (E71, Block 5a) - final

Decision (user, Block 5a): a row with zero outcomes cannot meet a cost-per-outcome target. It is not fundable under cost_per_outcome, and its cost per outcome is null with status "confirmed".

Evidence (`docs/checks/d13_impact_20261213T063548Z.txt`):
- "D13 rows (cost_per_outcome, eligible, passes secondary, confirmed, spend > 0, outcomes 0): 10"
- "of these, admitted by the current fundable(): 0"; "allocations to them in the saved scored plans: 0"; "allocations to them in the worked samples: 0"; "plans that change when D13 removes them: 0"
- "writer primary (value, status) for D13 rows present in metrics: {(None, 'confirmed'): 10}"

Applied: the rule is named in `code/solver/allocate.py` `fundable()` (the logic was already in place) and tested in `code/writer/test_nullzero.py` (`nullzero_tests_output_20261213T063620Z.txt`, 4 tests OK). Plans changed: 0 (`plans_after_textcap_20261213T063639Z.json` equals the 4d plans for 500 of 500).

## D14. Kiro owns the whole project (Block 5a) - final

Decision (user, Block 5a): Claude Code is unavailable; every block and roadmap item assigned to claude-code is assigned to kiro. R8 (a Kiro result is accepted only after the claude-code side runs its command) is replaced by: kiro runs the acceptance command and prints the result in the same block. Every roadmap owner is set to kiro.

## D16. Organisation ids are redacted (E76, block 5d-finish) - final

Provider error text has any organisation id replaced with "<redacted-org>" before it is logged, stored or printed (`code/providers/base.py` `redact_org`, applied inside `redact`, and again in the planner's attempt records). Pattern: `org_` or `org-` followed by at least 10 letters or digits, including a digit; a first, looser pattern also matched the file name `org_scan`, which showed it was too broad (org_scan_20261213T071802Z.txt). Test: `code/providers/test_redact_org.py`, 3 of 3 OK (redact_org_tests_output_20261213T071840Z.txt): a planted error string with an organisation id is stored and logged with no id. The three files that held an id were moved to `docs/checks/quarantine/` (git-ignored, outside every zip path) with redacted copies written under new names (quarantine_e76_20261213T071736Z.txt); scan: 0 matches outside quarantine (org_scan_20261213T071840Z.txt).

## D17. Compact planner prompt and token limits (E75, block 5d-finish) - final

- Input: at most 2,000 tokens per planner call, by `providers.estimate_tokens` = ceil(utf-8 bytes / 3), the estimator the token pacer uses. Calibration: Groq reported 2,840 input tokens for a prompt of 11,080 bytes (3.9 bytes per token), so the estimate over-counts by about 30% (token_calibration_20261213T071423Z.txt).
- The prompt carries `planner/context.compact(ctx)`: tables with one header row, scope dimensions once per scope, sentences shared by both arms of a test once, empty columns and trailing empty cells dropped, identical ad copy listed once, the brief without markdown, one-letter status codes with a legend, a shorter system prompt. Video segments are shown only when the question asks about openings, timestamps, segments, playbacks, shots, scenes, cuts or CTA clicks, and only for eligible-scope deliveries; ineligible-scope rows keep their metrics but not their record ids. The planner's check accepts exactly the record ids and numbers shown in the prompt.
- Sizes (planner_token_sizes_20261213T072425Z.txt): 37 samples min 1,067, median 1,758, max 1,945; 500 scored min 1,080, median 1,278, max 2,061, with 6 scored requests between 2,002 and 2,061 (case_127, 249, 394, 612, 638, 639). They are sent as they are; the token pacer waits for room.
- Output: max_tokens 1,500 (was 6,000). Prompt version planner-v2.

## D18. Planner calls send reasoning_effort "low" (E78, block 5d-close) - final

- The planner's calls to openai/gpt-oss-120b send `reasoning_effort: "low"`. The parameter is sent only to GPT-OSS models (openai/gpt-oss-120b, openai/gpt-oss-20b), because Groq documents it only for GPT-OSS 20B and 120B. Vision calls never send it, and other models never receive it.
- Source, as given by the user in the block 5d-close prompt: Groq's reasoning page, https://console.groq.com/docs/reasoning. The user states that the default on Groq is "xhigh", which caused the truncation in E78 (6 of 12 planner replies used the whole 1,500 output tokens). The page was not fetched in this session (the fetch was declined in block 5d-finish), so this citation and the default are the user's.
- Code: `code/providers/base.py` `request_extras` (constant `REASONING_EFFORT = "low"`, `GPT_OSS_MODELS`); a caller only switches it on with `complete(..., low_reasoning=True)` and cannot pass another value. Only the planner switches it on; the creative gate and the directive extractor keep their verified requests and cache keys (D3, D10). The extra parameter is part of the cache key only when present.
- A reply with finish reason "length", or JSON that cannot be parsed, is a failed attempt and is never merged.
- Tests: reasoning_effort_tests_output_20261213T090037Z.txt (5 of 5), planner_tests_output_20261213T090037Z.txt (14 of 14).
- Fallback (only if step 5 still shows a cut-off reply): planner max_tokens 2,500. Not needed: the probe (planner_probe_20261213T090130Z.txt) returned finish reason "stop" with parsed JSON for case_01, case_02 and case_03 (429, 123 and 781 output tokens).
- Change made during the step-6 run: an evidence ref whose source_id is not in the evidence is dropped in the merge and counted (`dropped_refs` in the trace), instead of rejecting the whole reply. The model often joined an ad and a scope into one made-up id (ad_08_scope_76), which cost a retry each time. Output never cites an unknown id either way. Comparison ids and creative source ids stay strict (rejected). Test: planner_tests_output_20261213T090804Z.txt (15 of 15).

## D19. Derived numbers, claim check I12, required test I13, dropped ids, replay of cached replies (block 5d-final) - final

- Derived numbers are computed in code and listed in the evidence with ids (`code/planner/derived.py`: id `derived_N`, name, formula, value). The planner may cite only listed values or the context's own numbers; the derived list is in the planner-v4 prompt and in the number check. Example: case_07's 143 is `derived_2`, funded total = 78 + 65. case_20's 87 is not a value: the reply wrote the id ad_87 as "Ad<U+202F>87", so "Ad N" is read as the id ad_N when ad_N is in the evidence (every other number is still checked). Evidence: d19_tests_output_20261213T101410Z.txt.
- A deterministic claim check, I12, compares every "meets" or "does not meet" statement with the computed result for its ad, arm and limit (`code/planner/claims.py`; validator `check_i12`; also inside the planner's reply check so a live retry can fix it). The planner's case_01 finding ("secondary meets <=10% rule" with a 12% arm) fails it; the worked-sample wording passes.
- I13: when the question asks for a test, the output must contain a proposed comparison. The trigger words were calibrated on the 37 worked samples: 7 questions trigger it and exactly those 7 worked answers have a proposed test ("testable" was added after case_30 was missed).
- A dropped evidence id (written by the planner, not in the evidence) is counted; the evaluator gives WARN (E10) for any case with one; a rationale that refers to a dropped id is rejected.
- Rationale length: problem_statement.md, SUBMISSION.md and README.md state no limit; the only wording is "A brief explanation" (problem_statement.md:86) and "a brief rationale" (README.md:75) (rationale_limit_trace_20261213T100741Z.txt). The earlier 300-character limit had no source; the limit is now 600 characters.
- Every rule change is applied to all completed cases by re-validating their cached raw replies with no new call (`code/planner/replay.py`: each prompt the traced run sent is rebuilt from the frozen planner-v3 prompt and the stored reasons, and read from the cache with a provider whose live-call cap is 0).
- Note: I13 fails a deterministic draft that has no planner text and whose question asks for a test. That is by design; the 500-row draft checks from block 5a predate the planner.
- Refinements made during the block, each with a test (d19_tests_output_20261213T102500Z.txt, 22 of 22 planner tests):
  - per-ad totals across eligible scopes were added to the derived list after case_06's 37 (18 + 19 outcomes) and 105 (51 + 54 spend) for ad_27;
  - an ad named without a scope is narrowed by the region the clause names; if the result is still mixed, the clause is not checked (case_03: Chicago has two ad_08 scopes, 17.39% and 4.35%). This is a known limit of I12;
  - prompt planner-v4.1 (shapes for analyzed and proposed comparisons; a rationale of 2 to 4 sentences) and an optional case note, used once for case_32, whose decision rule had invented a "28% lift" threshold.
- D17 amended: with the derived list the planner-v4 prompt is up to 2,708 estimated input tokens on the samples (planner_token_sizes_20261213T101751Z.txt; the estimate over-counts by about 30%). Token pacing keeps calls under GROQ_TPM, so the 2,000 target from D17 is no longer a hard limit.

## D21. Submitted output and offline reproduction (block 6) - final

- `python -B code/main.py --use-saved-verdicts` (offline mode, the default) is the one command that produced the submitted `output.csv`: 500 rows, exact header, ids equal to the scored file, validator 0 failures (I1-I13), evaluator PASS 101, PENDING 382, WARN 17, FAIL 0 (main_final_20261213T115019Z.txt).
- It makes no call: creative-gate verdicts come from the saved D3 run (`code/traces/gate/`), model replies from the packed cache (`code/traces/llm_cache/`, 137 replies; pack_llm_cache.py, 0 keys, 0 ids). A case without a cached planner reply gets template text, and its rationale says "Template text".
- Rows: LLM text 11 (case_55 to case_121, the first 11 requests that ask for a test, from 20 live planner calls), template text 489.
- `--use-saved-verdicts` lets the gate guard accept the saved verdicts instead of a key, only when they cover every request with a text or mixed requirement (test in code/gate/test_guard.py). The default behaviour of the guard is unchanged.
- Reproduction checked three ways: dry run and final run identical; a run with no key and no .env identical; a clean extraction of code.zip with a copy of dataset/ identical (sha256 9dd10a61...69c8).
- D20 (captions in the gate) was not started; GROQ_API_KEY_2 is not set, so the second-key step was skipped (D22 was never recorded).

## Pending

| Item | Status |
|---|---|
| Fix C, creative gate (text judgements through Groq) | code and offline tests done; live run pending: needs GROQ_API_KEY |
| Fix D, provider smoke test | code and offline tests done; live run pending: needs GROQ_API_KEY (docs/checks/provider_smoke_v2.py; provider_smoke_output_20261212T184607Z.txt prints "smoke test skipped: no GROQ_API_KEY", 0 clients built) |
| 500-row run | blocked on GROQ_API_KEY, then on the missing allocation pipeline |
