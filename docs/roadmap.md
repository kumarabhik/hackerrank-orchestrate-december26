# Roadmap

Markers: `[ ]` not started · `[~]` partial · `[x]` completed.
All items are owned by kiro (D14, block 5a). Item text records who did earlier work.
Every acceptance check is a command or a printed line. A box is ticked only when that output exists.

## What I am doing now

- **Current step:** Submission files built (output.csv 500 rows: 11 LLM text, 489 template text; code.zip; agent-trace.zip; chat_transcript.zip). Next, when calls are available: `python -B code/main.py --mode live --live-cap 40 --live-tests-first --use-saved-verdicts` to upgrade template rows (489 still to run with LLM text), then rebuild the zips.
- **Open before the 500-row run:** E80 (S4 missed case_637's "$25-per-arm" price; needs a decision), E79 judgement part (Block 5f), E74 (resolved by 5e).
- **Owner from now on:** kiro for everything (D14).
- **Next three steps:** 5d.1 planner input (evidence pack, brief, comparisons, gate verdicts) and output schema; 5d.2 guard: the planner may not change amounts, statuses or values; 5d.3 deterministic fallback after 3 failures, then the 37-sample run.
- **Block 5c result:** gate live (D3 final): 22 calls, pass 6, fail 5, unknown 29, 0 quote rejections, 7 keyword passes demoted, 17 scored plans change, samples 37/37; E74 open (visual and mixed requirements excluded).
- **Block 5b result:** E61 and E63 closed; S4 passes D10 (6 of 6, 5 of 5, 0 rejected, 0 failed); 0 live calls (8 cache hits).
- **Block 5a result:** 59 requirements audited (done 11, partial 19, not started 27, not verified 2; requirements_audit_20261213T063147Z.txt); gap items G1-G10 (P7); E70 closed (evaluator E9; 500 drafts PASS 101, PENDING 397, WARN 2, FAIL 0); D13 final (0 plans changed); D14 final; plan in docs/PLAN_REMAINING.md (1,509 to 4,696 live calls left, 8 to 24 days at 200 a day).
- **Blockers:** none for 5b. The GROQ_API_KEY and openai blockers listed in earlier blocks are resolved (P0.9).

---

## P0 Setup

- [x] **A1** Inventory files changed under docs/ and code/ in the last 3 days, and mark them DRAFT. Owner: kiro. Check: `find docs code -type f -mtime -3` was printed in session A.
- [x] **A2** List every markdown file with its size and a one-line purpose. Owner: kiro. Check: `find . -iname "*.md"` was printed in session A.
- [x] **A3** Read the required files in order and give a one-line summary of each. Owner: kiro. Check: summaries printed in the session A reply.
- [x] **A4** Create this roadmap. Owner: kiro. Check: `docs/roadmap.md` exists with phases P0–P6.
- [x] **A5** Create docs/system.md (errors and fixes, decisions, assumptions). Owner: kiro. Check: `docs/system.md` exists with E01–E12 from the prompt.
- [x] **A6** Append "Working rules v3" to AGENTS.md and keep the original text. Owner: kiro. Check: `cmp` of the first N bytes of AGENTS.md against `docs/checks/AGENTS_original.md` was printed.
- [x] **A7** Enable graphify (code-only, local AST, no LLM). Owner: kiro. Check: `graphify extract . --code-only --out docs/graph` printed "258 nodes, 527 edges, 11 communities".
- [x] **A8** Run the session A stop checks: protected-file hashes, key-pattern grep, log entry. Owner: kiro. Check: printed in the session A reply.
- [x] **P0.9** Set `GROQ_API_KEY` and install the `openai` package. Done: GROQ_API_KEY set from .env (env_presence_20261212T195702Z.txt), openai 3.68.0 installed (E42 closed), models confirmed live (D9 final). Owner: kiro.

## P1 Data and evidence

- [x] **P1.1** Verify the dataset (inventory, cutoff traps, 37/37 baseline). Owner: kiro. Check: `docs/checks/verify_output.txt` prints "SUMMARY allocations match 37/37".
- [x] **P1.2** Challenge DESIGN.md (P1–P12, N1–N8). Owner: kiro. Check: `docs/checks/challenge_output.txt` exists.
- [x] **P1.3** (done in block 3: code/evidence/; evidence_port_check_20261212T200255Z.txt "0 differences", "sample allocations 37/37") Move the evidence-pack code from `docs/checks/challenge.py` into `code/evidence/`. Owner: kiro. Check: the new module reproduces "37/37" and "270/270" in a fresh check output.
- [x] **P1.4** (done in block 3: code/evidence/test_evidence.py covers snapshot <= as_of, delivery date and the limit date rule; 8 tests OK; path is code/evidence, not code/tests) Unit tests for the cutoff rule (snapshot ≤ as_of, limit date rule). Owner: kiro. Check: `python -I -m unittest discover -s code/tests` prints OK.
- [~] **P1.5** (built as S4 in code/extract/; E61 fixed in block 5b: self-check 6 of 6 and samples 5 of 5, extract_compare_20261213T064552Z.txt; the 10 full-budget-alternative requests are not in the printed table yet) Directive extractor (LLM) for per-ad values, extra gates and test prices in question text. Owner: kiro. Check: matches the 6 text-value requests and the 10 full-budget-alternative requests in a printed table.
- [ ] **P1.6** Derive the SQLite file list from problem_statement.md instead of the hardcoded list in verify_dataset.py:109 (E01). Owner: kiro. Check: a new check prints the parsed names and "Missing vs named: []".

## P2 Solver and gate

- [x] **P2.1** Exact MILP solver (D5) in the check scripts. Owner: kiro. Check: `docs/checks/finalise_output.txt` prints "requests differing between run 1 and run 2: 0".
- [x] **P2.2** (done in block 2a; evidence fix_ab_output.txt) Move the solver to `code/solver/milp.py`. This is a DRAFT from the interrupted run. Owner: kiro. Check: `docs/checks/fixes_v2_output.txt` prints "scored plans differing from decisions.py BASE … : 0", re-run in session C.
- [x] **C1** (done in block 2a; evidence fix_ab_output.txt) All-or-nothing bookings: one binary per indivisible row; allocation = full limit amount or 0. DRAFT. Owner: kiro. Check: re-run `python -I docs/checks/fixes_v2.py`. Expect "rows: 20 in 10 requests", "after 0" partial bookings, "samples matching sample_output.csv: 37/37", and a DECISIONS_v2 entry.
- [x] **C2** (live run done in block 5c: gate_live_run_20261213T064935Z.txt, 22 calls, pass 6 / fail 5 / unknown 29, 0 quote rejections, 7 keyword passes demoted, samples 37/37; D3 final; open E74) Creative gate v2: LLM text judgment, verbatim quote, keyword ordering only, cap of 40 calls. DRAFT; the LLM path has not been exercised (no key). Owner: kiro. Check: the fixes_v2 output prints verdict totals, rejections, calls used, "keyword-only passes demoted", and "samples … 37/37".
- [x] **C3** (done in block 2a; D1 final in DECISIONS_v2.md) NULL-cap funding above observed history: flag only, no cap. DRAFT. Owner: kiro. Check: the fixes_v2 output prints "ratio > 1.0: … max ratio …", and the rows are listed in DECISIONS_v2 as open.
- [~] **P2.3** (Fix A and D1 written in block 2a; the rest is open) Write DECISIONS_v2.md (D1–D5 plus C1–C3 items) with the file that prints each count. Owner: kiro. Check: every cited number is found by grep in a docs/checks output.
- [~] **P2.4** (validator built: I1-I11 in code/validator/, 0 failures on 500 plans, validator_500_20261213T060021Z.txt; repair loop not built) Validator and repair loop (invariants 1–10, citation checks). Owner: kiro. Check: 0 invariant failures printed on the 37 samples.
- [~] **P2.5** (code/solver/test_milp.py: shared caps, all-or-nothing with a cap; budget, scope caps and ties are covered only by check scripts) Unit tests for the solver: budget, scope caps, all-or-nothing, ties. Owner: kiro. Check: `python -I -m unittest discover -s code/tests` prints OK.

## P3 Providers and creative checks

- [~] **P3.1** Provider adapters for Groq and OpenAI, with cache, usage log, retries and call cap. Offline tests pass; the live path has not been exercised. Owner: kiro. Check: `docs/checks/provider_tests_output.txt` prints "Ran 19 tests … OK".
- [~] **C4** (code and offline tests done; live run pending; use docs/checks/provider_smoke_v2.py) Groq smoke test (at most 5 live calls; no OpenAI). Blocked on P0.9. Owner: kiro. Check: `python -I docs/checks/provider_smoke.py` writes `docs/checks/provider_smoke_output.txt` with "S6 live calls: groq=… (cap 5 each)".
- [x] **P3.2** (superseded by D9: model ids come from GROQ_TEXT_MODEL and GROQ_VISION_MODEL in .env, confirmed live) Replace the placeholder names in models.json with names from `list_models()`, and set vision flags only for confirmed models. Owner: kiro. Check: smoke test S1 prints "configured names not in the API list: none".
- [ ] **P3.3** Media pre-pass (vision captions and frames per media sha256). Owner: kiro. Check: 88 files tagged, printed count.
- [ ] **P3.4** Prompt templates for creative checks. Owner: kiro. Check: a template lint script prints every placeholder resolved.
- [x] **P3.5** (block 5d-final: 37 of 37 samples planned, 0 fallbacks, 0 cut-offs, I12 and I13 0, evaluator FAIL 0, planner_samples_table_20261213T104119Z.txt; open: E79 judgement part, E80) Planner (LLM using tools) that writes the metrics, creative recommendations, comparisons and rationale. Owner: kiro. Check: 0 validator failures on the 37 samples.
- [ ] **C5** DESIGN_v2.md: same 17 sections, corrected figures, every [verified] tag pointing at a printed line, under 3,500 words. Owner: kiro. Check: a tag-check script prints "unmatched [verified] tags: 0" and a word count under 3500.
- [ ] **C6** Session C summary, then update roadmap and system. Owner: kiro. Check: printed summary.

## P4 Kiro tasks

- [ ] **B1** Split the work between claude-code and kiro; write `docs/kiro/TASK_01.md`… (at most 12), each with goal, inputs, output path and acceptance command. Owner: kiro. Check: printed table and files present.
- [ ] **P4.1** Accept the Kiro results: claude-code runs each acceptance command and prints the result. Owner: kiro. Check: one printed result per task.

## P5 Usability review

- [ ] **B2** Write docs/REVIEW_UX.md: one command, dry run, progress and cost, errors, README, resumability, glossary. Owner: kiro. Check: every question has a printed answer and severity.
- [ ] **B3** Implicit requirements, each marked [assumption]. Owner: kiro. Check: printed list.
- [ ] **B4** Update the roadmap after session B. Owner: kiro. Check: "What I am doing now" points at the next step.

## P6 Packaging

- [ ] **P6.1** Solution README for judges, with Windows and Linux commands. Owner: kiro. Check: the README commands run from a clean checkout and are printed.
- [~] **P6.2** (deterministic evaluator built with E1-E8, 12 evaluator tests and 2 entry-point tests, code/evaluation/; the LLM judge and the 500-row evaluation.md are not) Evaluator (one verdict per scored case) and its tests. Owner: kiro. Check: `code/evaluation/evaluation.md` has 500 verdict rows (printed count).
- [ ] **P6.3** Usage-report template filled from `code/traces/usage.jsonl`. Owner: kiro. Check: `code/evaluation/usage_report.md` prints per-model totals.
- [ ] **P6.4** Full 500-request run producing `output.csv`. Needs the user's go-ahead (R6). Owner: kiro. Check: header plus 500 unique case_ids, printed.
- [ ] **P6.5** code.zip, chat_transcript.zip and agent-trace.zip per SUBMISSION.md, with no docs/graph and no secrets. Owner: kiro. Check: `python -m zipfile -l` listings printed, and the key-pattern grep prints 0.

## Kiro blocks (owner: kiro)

- [x] **K1.1–K1.10** API usage check. Check: `python -I docs/checks/api_usage_check.py` writes docs/checks/api_usage_output.txt ("matches in code/: 0", "tests run: 19", "key-pattern matches: 0"). D6 is final in docs/system.md.
- [x] **K2a Fix A and Fix B** Block 2a. Check: python -B -I docs/checks/fix_ab.py (output docs/checks/fix_ab_output.txt): 20 rows in 10 requests, partial bookings 10 -> 0, 10 plans changed, samples 37 of 37, determinism 0 differing, 5 rows above history (max 2.06).
- [x] **K2a.5 Challenges to Fix A and B** closed except two open items: the Fix B flag is not in an output file yet (no pipeline), and the scored-agent-traces versus code/traces/ exclusion conflict (docs/system.md E34, E36). Checks: docs/checks/plans_fixA_output.txt, step1_baseline_output.txt, step9_10_output.txt, package_dryrun_output.txt, rationale_tests_output.txt.
- [~] **K2b part 1 Fix C (creative gate) and Fix D (provider smoke test)**: code and offline tests done; live run pending. Checks: gate_tests_output_20261212T184435Z.txt (10 of 10 OK), gate_nokey_check_20261212T184516Z.txt (samples 37 of 37), provider_smoke_output_20261212T184607Z.txt (no call made), guard_check_20261212T184707Z.txt (main.py exit 2, no output).
- [x] **K2b part 2** Key-gated live run of Fix D then Fix C. Fix D: models confirmed live in block 4b (D9). Fix C: block 5c (D3 final).
- [ ] **K3.1–K3.8** DESIGN_v2.md, REVIEW_UX.md, docs/kiro/ task files, roadmap.
- [ ] **K4.1–K4.6** Final checks. The start-of-session protected-file hashes are in docs/checks/protected_sha256_kiro_start.txt (verify with `python -I docs/checks/protected_hashes.py verify`).
- [x] **K2c** .env setup and openai package: .env.example, .gitignore exception, packaging refusal of env files, environment loader with .env fallback (8 tests OK), presence check by name, key scan 0. openai 3.68.0 installed (E42 closed). Pipeline plan written (docs/PIPELINE_PLAN.md, D8 provisional).
- [x] **K3** Block 3: evidence pack ported (S1, 0 differences over 537 requests, samples 37/37), writer (S3, 0 mismatches on 270 sample metric rows), validator (invariants 1-10, 0 failures on 37 samples, 8 planted-error tests), deterministic evaluator (S7, 37 samples: PASS 22, WARN 15, FAIL 0), 76 offline tests OK. Live: 1 call (models.list); both .env model ids not in the live list (E45). Open: E50 (main.py not wired end to end).
- [~] **K4** Block 4: evaluator labels fixed (37 samples: PASS 23, PENDING 14, WARN 0, FAIL 0); call budget estimated (677 to 4677 calls, 4 to 24 days at 200/day); S4 built with 9 offline tests OK. Blocked: model check (E45), so the sample run, the comparison and the S4 decision are not done (E53). 1 live call (models.list).
- [~] **K4b** Block 4b: models confirmed live (D9 final; text reply 'OK', vision reply 'Red' after a 32x32 image); self-check 6 of 6; samples 4 of 5 fields; S4 blocked by E56. 12 live calls (cap 12).
- [~] **K4c** Block 4c: test inventory (27 of 28 modules have tests; code/evaluation/main.py has none); failed calls now logged and the log reconciled (14 lines = 14 calls); prompt v3 fixes the test price (case_636 25 per arm) and placeholder ids; detector 0 misses (281 requests); S4 blocked by E61; E62 found. 8 live calls.
- [x] **K4d** Block 4d: shared caps in the question text are hard solver constraints (D11 final, E62 closed): 9 plans changed, 18 of 18 caps met, 978 solves optimal, samples 37/37, determinism 0, validator I11 0 failures on 500, writer 0 mismatches; writer and evaluator pending-value bugs fixed (E66, E67). 0 live calls.
- [x] **K4f** Block 4f: evaluator fails on planted errors (D12 final; E8 shared cap, E7 budget; 12 evaluator tests OK); cap values 18 of 18 match the newer sentence; pending scan 67 of 67 null; samples unchanged (PASS 23, PENDING 14); 500 drafts FAIL 0; code/evaluation/main.py now tested; roadmap corrections verified (8 of 8 supported). E68 closed; E70 to E73 recorded. 0 live calls.
- [x] **K4g** Block 4g (planned as 4e, done in 5b): E61 (code locates the sentence for each value) and E63 (case_28 regression test), then the S4 re-run. Owner: kiro. Moved to Block 5b.
- [x] **K5b** Block 5b: E61 and E63 closed; S4 passes D10 (extract_compare_20261213T064552Z.txt: 6 of 6, 5 of 5); 0 live calls.
- [x] **K5c** Block 5c: creative gate live run (gate_live_run_20261213T064935Z.txt); D3 final; 22 live calls.
- [x] **K5a** Block 5a: requirement audit 59 items (requirements_audit_20261213T063147Z.txt), format contract check (format_contract_20261213T063237Z.txt), E70 closed (evaluator E9, 16 tests OK), D13 final (d13_impact_20261213T063548Z.txt, 0 plans changed), samples 37/37 and shared caps 18/18 (textcap_resolve_20261213T063639Z.txt), validator 0 failures on 500 (validator_500_20261213T063703Z.txt), evaluator FAIL 0 (evaluator_before_after_20261213T063714Z.txt), call budget (remaining_calls_20261213T063854Z.txt), docs/PLAN_REMAINING.md, D14. 0 live calls.
- [ ] **K5** Block 5: planner text (S5), owner kiro. Starts only after S4 passes.

## P7 Requirement gaps (Block 5a audit, docs/checks/requirements_audit_20261213T063147Z.txt)

Each item lists the requirement ids it closes. Check for every item: re-run `python -B -I docs/checks/requirements_audit.py <draft>` and the listed ids print `status: done`.

- [ ] **G1** Brief retrieval tool: read `dataset/campaign_briefs/<campaign>.md` and pass the goal, audience, outcome and deadline to the planner (R03). Owner: kiro. Block 5d.
- [ ] **G2** Comparisons: analyzed A/B results from ab_tests.sqlite with both arms, isolation rule and language check; proposed tests with arms, varied, held fixed and a decision rule; test cost, budget fit and deadline fit when the request gives prices or dates (R06, R11, R12, R13, R14, R15, R16, R25, R54, R58, R59). Owner: kiro. Block 5d.
- [ ] **G3** Creative evidence: media captions and video frames (D15), creative recommendations with an exact timestamp, image detail or copy line, video window bounds, new-creative briefs (R05, R10, R18, R19, R21, R46). Owner: kiro. Blocks 5e and 5d.
- [ ] **G4** Peer benchmarks used only when goal, audience and window are comparable, with a check (R20). Owner: kiro. Block 5d.
- [ ] **G5** Evaluator: LLM judge for claim support, one verdict per scored case in `code/evaluation/evaluation.md`, run on per-case agent traces that are packed in code.zip (R07, R08, R26, R27, R33, R45). Owner: kiro. Blocks 5f and 5g.
- [ ] **G6** `code/evaluation/usage_report.md` from `code/traces/usage.jsonl` for the final run: providers, models, calls, input and output tokens, totals, per-request averages, cost with a dated pricing table (R28, R29). Owner: kiro. Block 5f.
- [ ] **G7** Solution README, `code/requirements.txt` and a configuration template inside code/ (R32, R34, R35, R48). Owner: kiro. Block 5g.
- [ ] **G8** Wire `code/main.py` end to end (E50) and generate `output.csv` at the root from the run, never by hand (R02, R22, R37, R38, R39, R44). Owner: kiro. Blocks 5d and 5i.
- [ ] **G9** Packaging: code.zip (no nested archive, reports at `evaluation/`), key scan 0 over all three uploads (R30, R31, R36, R47). Owner: kiro. Block 5h.
- [ ] **G10** chat_transcript.zip with log.txt and agent-trace.zip at the root; agent-trace/ staged per tool, scanned for secrets, omissions recorded in log.txt (R41, R42, R43, R49, R50, R51). Owner: kiro. Block 5h.
