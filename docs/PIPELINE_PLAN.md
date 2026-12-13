# Output pipeline plan (E41)

This file plans the missing pipeline that writes the allocation records. Written in block 2c; S1, S3, S6 and S7 updated in block 3; S4 and S7 updated in block 4; S4 updated in blocks 4b and 4c. Owner of every stage: kiro.

**Source of the stages.** DESIGN_v2.md does not exist yet, so the stages come from docs/DESIGN.md §4 "Architecture" (protected, read only). DESIGN.md step 1 (load and index) and step 3 (evidence pack) are one stage here. Step 7 (validator) and step 8 (writer) are also one stage.

**Rule for every acceptance run.** No run writes `output.csv` at the repository root until the user approves the final run (AGENTS.md R6). Development runs write `docs/checks/draft_output_<UTC stamp>.csv`, a new file each time. The column contract is the header in dataset/output.csv:

`case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`

## Stage status

| # | Stage (DESIGN.md §) | Status | Proof | Owner | Live key | Vision model | Acceptance check (command → expected printed output) |
|---|---|---|---|---|---|---|---|
| S1 | Evidence pack: load and index, candidate table at `as_of` (§4.1, §4.3, §5) | **built** (block 3) | code/evidence/data.py (read-only `mode=ro`), code/evidence/pack.py. evidence_port_check_20261212T200255Z.txt: "code/evidence reproduces challenge.candidates for 537 requests (2100 candidate rows): 0 differences", "sample allocations 37/37", "scored plans equal docs/checks/plans_after_fixA.json: 500/500"; evidence_tests_output_20261212T200232Z.txt "Ran 8 tests … OK" | kiro | no | no | `python -B -I docs/checks/evidence_port_check.py` → "0 differences", "sample allocations 37/37" (passes) |
| S2 | Solver, with all-or-nothing rows and NULL-cap flags (§6) | **built** | code/solver/milp.py, flags.py, rationale.py; docs/checks/fix_ab_output.txt "sample matches: 37 of 37", "partial bookings … after 0"; plans_fixA_output.txt "requests with a better plan: 0 of 10" | kiro | no | no | `python -B -I docs/checks/verify_saved_plans.py` → "matches the expected 10: True" (already passes: verify_saved_plans_20261212T182945Z.txt) |
| S2a | Creative gate, input to the solver (§8, D3) | **partial**: code and offline tests built, live run not done | code/gate/creative.py; gate_tests_output_20261212T184435Z.txt "Ran 10 tests … OK"; gate_nokey_check_20261212T184516Z.txt "sample matches (gated): 37 of 37" | kiro | **yes: GROQ_API_KEY** | no | `python -B -I docs/checks/gate_nokey_check.py` with the key set → "gate status: gate ran", "live calls: N" with N ≤ 40, "sample matches (gated): 37 of 37" |
| S3 | Writer and validator (§10, §13, invariants §3) | **built** (block 3); not yet wired into code/main.py (E50) | code/writer/ (format.py, csvfile.py), code/validator/checks.py, code/solver/allocate.py. sample_writer_check_20261212T200621Z.txt "MISMATCHES in solver-producible fields: 0", "metric rows equal on every sample field: 270" (first run: 4 mismatches, sample_writer_check_20261212T200601Z.txt); validator_check_20261212T200820Z.txt "planted-error tests: 8 run, 0 failures", "checks run: 370 … failures: 0"; writer_tests_output_20261212T200532Z.txt "Ran 6 tests … OK" | kiro | no | no | `python -B -I docs/checks/sample_writer_check.py` → "MISMATCHES … 0"; `python -B -I docs/checks/validator_check.py` → "VALIDATOR CHECK: PASS" (both pass). Still to do: a 500-row draft run → "invariant failures: 0" |
| S4 | Directive extractor, LLM (§4.4): per-ad values, extra gates, test prices, ordering, named records, caps, scenario spends, test deadlines in the question text | **built, live check failed: self-check 4 of 6 (case_44, case_158: model quotes not verbatim under prompt v3)** (block 4c) | code/extract/ (prompt extract-v3). Offline: extract_tests_output_20261213T054428Z.txt "Ran 15 tests … OK". Detector: detector_check_20261213T054429Z.txt "MISSES … 0" (281 of 500 scored requests fire; run 1 had 126 misses). Live: extract_rerun_20261213T054459Z.txt 8 calls, 0 failed, 3 rejected. extract_compare_20261213T054544Z.txt "self-check: 4 of 6 match", "samples: 5 of 5 … mismatches: 0" (case_636 test price fixed). s4_decision_4c_20261213T054633Z.txt "S4 blocked" | kiro | **yes: GROQ_API_KEY, GROQ_TEXT_MODEL (D9 final)** | no | Fix quote handling (E61), then `python -B -I docs/checks/extract_run.py --cap 8 --prefix extract_rerun …` on the 8 requests and `extract_compare.py` → "self-check: 6 of 6 match", "mismatches: 0" |
| S5 | Planner text, LLM (§4.6, §7): decision metrics, creative recommendations, comparisons, evidence notes, rationale. It may not change amounts | **not built** | Only the deterministic rationale sentence exists (code/solver/rationale.py) | kiro | **yes: GROQ_API_KEY** | no | `python -B -I docs/checks/planner_check.py` → "amounts changed by the planner: 0", "cited ids not in the evidence pack: 0", "validator failures on the 37 samples: 0" |
| S6 | Media pre-pass, vision (§4.2, §8): captions, OCR, video frames per media sha256 | **not built; blocked** | Block 3 live list (groq_models_20261212T195943Z.txt): the configured GROQ_VISION_MODEL is not in the list (groq_live_check_20261212T195943Z.txt "no match"). Only `qwen/qwen3.8-27b` lists image input. The user must set a listed id (DECISIONS_v2.md D9) | kiro | **yes: GROQ_API_KEY** | **yes**: GROQ_VISION_MODEL must be in the live list with image in input_modalities | `python -B -I docs/checks/groq_live_check.py` → "GROQ_VISION_MODEL = … match", "vision-capable: marked by the live list", a reply; then `python -B -I docs/checks/media_prepass_check.py` → "media files tagged: 88 of 88" |
| S7 | Evaluator (§11): one verdict per scored case, plus the usage report (§12) | **deterministic part built** (block 3); LLM judge and usage report not built | code/evaluation/evaluator.py, code/evaluation/main.py (recomputes from raw tables, independent of the evidence pack). evaluator_samples_20261212T200902Z.txt "PASS 22, WARN 15, FAIL 0"; block 4 labels (PENDING added; no-allocation matching the worked sample is PASS): evaluator_label_diff_20261213T052011Z.txt "AFTER (37 samples): PASS 23, PENDING 14, WARN 0, FAIL 0"; evaluator_tests_output_20261212T200926Z.txt "Ran 4 tests … OK" (planted errors fail) | kiro | no for the deterministic checks; the LLM judge needs GROQ_API_KEY | no | `python -B -I code/evaluation/main.py --draft <csv> --requests dataset/sample_marketing_requests.csv` → "FAIL 0" (passes on the samples) |

Notes on the table:
- **S2a with no key.** With no key the gate marks all 22 text and mixed pairs unknown, so code/main.py refuses the final run (E41, guard_check_20261212T184707Z.txt).
- **S6 blocked.** S6 stays blocked until the vision model name is confirmed from the live list. A wrong name is refused before any call (`ModelNotConfiguredError`, `VisionNotSupportedError`), but no media can be tagged until then.
- **Not yet chosen.** The acceptance scripts for S1, S3, S4, S5 and S6 do not exist yet; each is written in its own block. The numbers they must print come from existing outputs and files: 500 scored and 37 sample requests (fix_ab_output.txt line 2), 16 rule-based directive requests (E14), and 88 media files (dataset/media holds 88 files; DESIGN.md:272 "M3 Media pre-pass | 88 files tagged"). These are targets, not results.

## Build order

1. **S3 writer and validator, with S1 ported into code/evidence/ as its input.**
   - Reason: deterministic, needs no key, and is the only stage that yields a complete output file. Every later stage only fills text columns of rows that already validate.
   - Building it first means the header, the 500 case_ids, the JSON cells and invariants 1–10 can be checked before any LLM text is added.
   - The writer cannot run inside code/ while the evidence pack lives only in docs/checks, so S1's port is part of this step.
2. **S7 evaluator, deterministic checks only.**
   - Reason: it needs the draft file from step 1 and no key.
   - Having it before the LLM stages means each LLM stage is measured by a fixed checker, not by the model that produced the text. This follows DESIGN.md §10: repairs are driven by validator signals.
3. **Fix D smoke test, then the S2a creative gate live run.**
   - Reason: it is the first stage that needs GROQ_API_KEY, and it changes allocations in 20 requests.
   - The smoke test comes first because it confirms the model names in models.json against the live list with at most 5 calls.
4. **S4 directive extractor (LLM).**
   - Reason: it can change solver inputs, so it must come before the planner. The planner writes text about the final amounts.
   - The rule-based values for 16 requests give a fixed answer to check it against.
5. **S5 planner text (LLM).**
   - Reason: it writes only text columns and may not change amounts.
   - It needs the final amounts from steps 3–4 and the validator from step 1 to reject bad citations.
6. **S6 media pre-pass (vision).**
   - Reason: last, because it is blocked until a vision model is confirmed in the live list (step 3).
   - Until then, creative claims that need an image are left out or marked unknown, and S5 must not invent them.
7. **S7 evaluator, LLM judge and usage report; then the final 500-row run.**
   - Reason: the judge scores only the text that steps 5–6 produce.
   - The final run writes output.csv only with the user's approval (R6) and only after the guard in code/main.py passes.
