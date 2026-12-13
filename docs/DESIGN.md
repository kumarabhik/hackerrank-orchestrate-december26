# Design: "Are the Campaigns Working?" agent and evaluator

Every claim carries a tag:
- **[verified: …]** means a script check backs it. The check is in `docs/VERIFICATION.md`, and the raw output is in `docs/checks/verify_output.txt`.
- **[assumption]** is a design choice that no check covers.
- **[open]** is a question that needs data or the user's input.

Section references such as "§B" point to VERIFICATION.md.

## 1. Goals and non-goals

**Goals**
1. Produce exactly one plan for each of the 500 scored requests, written to `output.csv` at the repo root using the exact header **[verified: dataset/output.csv header, README "Output"]**.
2. Keep every number reproducible from the database records dated on or before `as_of`, and cite those records **[assumption]**.
3. Have an LLM interpret the question, the creatives and the tests, while code computes every metric and enforces every limit. Pure rule-based code is penalized **[verified: challenge page "Avoid having just deterministic or regex based code"]**.
4. Build an evaluator that gives one verdict per scored case, plus a usage report and traces inside `code.zip` **[verified: problem_statement "evaluation.md", SUBMISSION.md]**.

**Non-goals**
- Predicting performance beyond historical rates; there are no learned forecasters **[assumption]**.
- Editing `dataset/` or patching output rows by hand **[verified: SUBMISSION.md "must not edit it by hand"]**.
- Producing a perfect creative brief. Recommendations need to be grounded and cited, not polished **[assumption]**.

## 2. Inputs and data contract

The general cutoff rule: for each (delivery, event) or (delivery, metric), use the snapshot with the largest `reported_on ≤ as_of` **[verified: C2 270/270 status agreement]**.

### 2.1 Request rows
- **Fields:** case_id, campaign_id, question, as_of, decision_deadline, budget_usd, objective, success_event, outcome_value_usd, incentive_cost_usd, secondary_metric, secondary_operator, secondary_limit_pct.
- **Scored file:** 500 unique ids from case_36 to case_643 **[verified: A6]**. The sample file has 37 ids with no overlap **[verified: A6]**.
- **Traps:**
  - In 16 net_value requests, `outcome_value_usd` is blank and the per-ad value appears only in the question text (e.g. case_36) **[verified: C5b]**.
  - Some questions add extra gates, e.g. case_429: "spend only if both safety checks pass" **[verified: C5b]**.
  - `incentive_cost_usd` is set in 10 scored requests and in no sample **[verified: D3]**.

### 2.2 case_scopes
- **Key:** scope_id. Client scopes have a case_id; the 45 peer scopes do not **[verified: B5]**.
- **Traps:**
  - 468 scopes are ineligible **[verified: B5]**.
  - 78 within-case groups look alike on region, OS and platform but differ in eligibility, e.g. case_02 has Chicago scope_35 (ineligible) next to scope_40 (eligible) **[verified: B5; case_scopes scope_35, scope_40]**.
  - 29 scopes have max_spend = 0 (e.g. scope_115) **[verified: B5, C1b case_03]**.
  - **80 eligible scopes have max_spend NULL** and appear in 73 scored requests and no sample **[verified: B5, C5c]**.

### 2.3 ads and media
- **Key:** ad_id. There are 207 campaign ads and 14 peer ads; peer ads are never delivered in client scopes **[verified: A4, A5]**.
- **Traps:**
  - 6 carousel ads list several paths separated by newlines (ad_33, ad_36, ad_153 with 8 each) **[verified: A4]**.
  - 8 ads are text-only (e.g. ad_12) **[verified: A4]**.
  - Some media files are byte-identical across different creatives (chagee and ikea) **[verified: A1]**.

### 2.4 delivery_report
- **Key:** delivery_id, which links to scope_id and ad_id with no orphans **[verified: A5]**.
- **Cutoff rule:** use only deliveries with `delivery_date ≤ as_of` **[assumption]**.
- **Pooling:** an (ad, scope) pair with several deliveries is pooled by summing spend, outcomes, numerators and denominators **[verified: C2 R3 206/206]**.

### 2.5 outcome_reports
- **Key:** (delivery_id, event, reported_on), which is unique **[verified: A2]**.
- **Traps:**
  - 167 pairs have more than one snapshot, and in 114 scored-visible pairs the latest snapshot on or before `as_of` differs from the earliest **[verified: B1]**.
  - 62 pending rows have a NULL count and a set `settles_on` **[verified: B2]**.
  - 522 rows have a `measurement_definition`, 90 of them on peer deliveries **[verified: A7]**.

### 2.6 secondary_reports
- **Key:** (delivery_id, metric, reported_on) **[verified: A2]**.
- **Facts:** 77 rows have a pending numerator; no row has a zero denominator; window_days ranges from 2 to 8 **[verified: B3]**.
- **Trap:** a value that is pending at `as_of` and settles after the decision deadline still counts as pending. Example: secondary-report_04 settles on 2026-06-08 **[verified: C1b case_01]**.

### 2.7 ad_limits
- **Key:** (scope_id, ad_id). 194 keys have several rows over time **[verified: B4]**.
- **Rule:** use the row with the largest `effective_on`, among rows where both `effective_on ≤ as_of` and `reported_on ≤ as_of` **[assumption; consistent with C1 37/37]**.
- **Traps:**
  - 184 limits on scored scopes take effect after the request's `as_of` (none in the samples) **[verified: B4]**.
  - 21 limits are $0 **[verified: B4]**.
  - 18 rows also set `remaining_capacity`, which is probably measured in units **[open]**.

### 2.8 ab_tests
- **Shape:** 98 comparisons, each with 2 arms; 14 arms pool more than one delivery **[verified: D3]**.
- **Facts:**
  - 36 of 210 rows describe non-random assignment **[verified: D3]**.
  - No comparison was reported after the requesting case's `as_of` **[verified: D3]**.

### 2.9 video_segment_metrics
- 594 windows over 270 deliveries. All windows fall within the video's length, with no gaps **[verified: D1]**.

### 2.10 campaign_briefs
- 30 briefs, one per campaign. None states the secondary limit **[verified: A3, D2]**.
- The request's objective can differ from the brief's primary metric (D2b) **[verified: D2b]**. The request row governs **[assumption]**.

## 3. Hard invariants (must hold for every output row)

1. Σ allocation_usd + unallocated_budget_usd = budget_usd, to the cent **[verified: C3, 37/37 in samples]**.
2. Each funded scope satisfies `case_id = request.case_id` and `eligible = 1` **[verified: C3]**.
3. Each funded ad has `ad_source = 'campaign'` and the request's campaign_id **[verified: C3]**.
4. Each funded (ad, scope) has a primary marked confirmed, and a secondary that is confirmed and meets the limit **[verified: C2 R5 59/59]**.
5. Allocation ≤ the effective ad limit for that (ad, scope), and the total over all ads in a scope ≤ that scope's max_spend **[verified: C3, C4]**.
6. No record cited in evidence_refs has `reported_on > as_of` **[assumption]**.
7. Pending values are written as `null` with status `pending`, never as `0` **[verified: output_json.md; C2 status 270/270]**.
8. Each `_json` cell holds an array of objects, written as compact single-line UTF-8 with LF line endings **[verified: SUBMISSION.md; C3 key-sets]**.
9. Proposed test costs never reduce `unallocated_budget_usd` **[verified: problem_statement "calculated from the rollout allocations alone"]**.
10. Allocations are whole dollars **[verified: C3, 37/37 integer]**, as long as the caps are whole numbers **[assumption]**.

## 4. Architecture

1. **Load and index.** *Deterministic.* Read the SQLite files once into memory, keyed by every ID. This is pure input/output **[assumption]**.
2. **Media pre-pass.** *Vision model, run once and cached.* Caption every image and video frame. A model is needed because no table describes the creatives (§8).
3. **Evidence pack.** *Deterministic.* Build the candidate table for each case at `as_of` (§5). It is exact arithmetic that rule v2 already reproduces 37/37 **[verified: C1]**.
4. **Request interpretation.** *LLM.* Extract from the question any per-ad values, extra gates, test prices, ordering instructions and named records into a typed "directives" object. 16 net_value cases put their values only in the text **[verified: C5b]**, and none of this follows a regular pattern **[assumption]**.
5. **Allocation solve.** *Deterministic.* Run the §6 solver with the directives applied, so the arithmetic is guaranteed correct **[assumption]**.
6. **Planner.** *LLM using tools, in the ReAct style of Yao et al. 2022.* Write the decision metrics to include, the creative recommendations, the comparisons, the evidence notes and the rationale. The planner may question the solver's result but must not change any amount (§7).
7. **Validator and repair.** *Deterministic checks, with the LLM fixing only the text.* See §10.
8. **Writer and ledger.** *Deterministic.* Write the CSV row, the trace JSONL and the token usage (§12, §13).

## 5. Evidence pack

**One row per (ad, scope) with at least one delivery on or before `as_of` in this case's scopes:**
- ad_id, scope_id, eligible, ad_source, scope attributes, delivery_ids
- spend_usd, qualifying_outcomes, funnel counts
- `primary_value` and `primary_status`
- secondary numerator and denominator, `secondary_value`, `secondary_status`, `meets_limit`
- scope_cap, ad_cap with its limit_id, remaining_capacity, any future limits (listed but not applied)
- A/B comparison ids, segment ids, a pointer to the media cache, and every source record id

**Status values:**
- `confirmed`: every pooled delivery has a non-null value in its latest snapshot on or before `as_of`.
- `pending`: some pooled delivery's latest visible snapshot is NULL with `settles_on > as_of`.
- `unavailable`: there is no visible snapshot, or the denominator is 0.
- `partial_window`: the snapshot covers fewer days than the brief's window. Not seen in any sample **[open]**.
- `projected`: a forecast. It is only ever used in a proposed comparison, never in an allocation **[assumption]**.

**Formulas:**
- cpo = round(spend/outcomes, 2) **[verified: C2 R1 244/244, e.g. case_02 ad_01 scope_40 = 62/13 = 4.77]**
- rate = round(num/den × 100, 2) **[verified: C2 R3 206/206]**
- net = outcomes × value − spend − incentive **[verified for the incentive-free form: C2 R2 16/16, e.g. case_12 ad_51 scope_46 = 19×26 − 58 = 436]**. Whether incentive is charged per outcome or once **[open]**.
- `meets_limit`: the value passes the operator, and equality passes **[verified: C2 R4, e.g. case_25 ad_113 scope_94 94.0 ≥ 94]**.

## 6. Allocation logic

**Efficiency, used for ranking:**
- cost_per_outcome: outcomes/spend, i.e. the lowest cpo first **[verified: C1]**.
- max_confirmed_outcomes: outcomes/spend **[verified: C1 case_03]**.
- net_value: net/spend **[verified: C1 case_12, 5.39 > 4.70]**.

**Fundable rows:** the row satisfies invariants 2 to 4, has a cap greater than 0 (or NULL), and passes every directive gate.

**Solver:** sort the fundable rows by efficiency, descending, and give each one
amt = min(ad_cap, scope_room[scope], budget_left).
Then subtract amt from both the scope room and the budget left **[verified: C1 rule v2 37/37; v1 35/37]**.

**Unallocated:** unallocated = budget − Σ amt. It is never reduced by test costs **[verified: invariant 9]**.

**Why greedy instead of an LP or knapsack:**
- The objective is linear in spend, so with caps on spend greedy-by-ratio is optimal. That is the fractional-knapsack case, which Badanidiyuru, Kleinberg and Slivkins, "Bandits with Knapsacks", treat as the known-rates baseline **[assumption]**.
- Greedy is also transparent in rationales.

**Assumptions:**
- Historical rates hold at the funded level; there is no diminishing-returns model **[assumption]**. The rationale states this.
- A NULL scope max_spend means no scope cap, so the budget and ad limits bind **[open; 73 scored requests, no sample covers it]**.
- remaining_capacity is converted to dollars as capacity × historical cpo, and the smaller of that and max_spend applies **[open]**.
- Directives from the question override the default ordering only when they name records that exist; the validator checks this **[assumption]**.

## 7. Planner (LLM)

**Tools** (all filtered by `as_of`, read-only, returning record ids):
- get_request, get_brief
- list_scopes
- get_ads
- query_performance(ad?, scope?)
- get_ad_limits (including future limits, flagged)
- get_ab_test
- get_video_segments
- inspect_creative(ad_id, question, t_ms?)
- calc (cpo, rate, pooled rate, maximum tolerable failures, net, test cost)
- get_solver_plan

**How it runs:**
- The planner always sees the request, the brief, the compact evidence pack and the solver plan.
- It calls tools only to drill into creatives, A/B tests and segments, or to settle a question the pack leaves ambiguous **[assumption]**.
- It is capped at 8 tool calls per case and gets one repair turn **[assumption]**.
- The pack is kept short, and key facts go at its start and end, following Liu et al. 2023, "Lost in the Middle" **[assumption]**.

**May:**
- choose which metric rows to report
- write the creative recommendations, comparisons, evidence details and rationale
- flag a disagreement with the solver, which sends the directives back to stage 4 once

**May not:**
- change amounts, statuses or values
- cite ids that are not in the pack or in tool results

## 8. Creative pipeline

- **Images.** One vision-model call per unique media sha256 gives a caption, the OCR text, the people, objects and setting, and any visible price or qualifier **[assumption]**. Hashing deduplicates the 4 identical pairs **[verified: A1]**.
- **Videos.** Take frames with ffmpeg at every segment boundary and every 1 s, plus a contact sheet. The vision model tags each timestamp with scene, on-screen text and CTA **[assumption]**. All segment windows fall within the video length **[verified: D1]**.
- **Cache key:** (sha256, frame_ms, prompt_version). The cache is stored at `code/cache/media_tags.json` **[assumption]**.
- **Timestamps.** Use milliseconds from the start of the linked original video **[verified: problem_statement]**, cite them as `mm:ss–mm:ss`, and pair each with the video-segment id **[verified: sample case_01 "00:03–00:04", video-segment_02]**.
- **Carousels.** Split the newline-separated path list and cite images by their index **[verified: A4]**.
- **Creative-dependent limits.** Limits whose reason says, for example, "only if … legible on screen" are sent to inspect_creative before the scope is funded **[verified: B4 reason text]**. How such a check maps to an allowed or blocked limit **[open]**.

## 9. A/B tests

- **Completed tests.** Report status `analyzed`, the recorded comparison id and arm ids, the pooled per-arm primary and secondary results with their counts, which arms pass the limit, and which results are pending **[verified: output_json.md; samples ab-test_01]**.
- **Giving credit to one element.** A single element is credited only if assignment is random and held_fixed covers the other elements. Otherwise the arms are compared as whole ads **[verified: D3, 36 non-random rows]**.
- **Proposed tests.** Report status `proposed`, `comparison_id: null`, short arm names, `varied`, `held_fixed` and `decision_rule` **[verified: C3 key-sets]**.
- **Cost.**
  - estimated_cost_usd = Σ arm prices + fees.
  - available_for_test_usd = budget − Σ rollout.
  - fits_budget = cost ≤ available **[verified: C3 key-sets on 2 sample rows; problem_statement]**.
- **Deadline.** fits_deadline compares as_of + delivery days + reporting/settle days with the date in the request. It is emitted only when the request gives a date **[verified: output_json.md]**. Durations come from the window_days of comparable reports **[assumption]**.

## 10. Validator and repair loop

| Check | Action on failure |
|---|---|
| Invariants 1–10 | Re-run the solver; never let the LLM edit amounts |
| Every cited id exists, is on or before `as_of`, and belongs to the case's scopes or campaign | Drop the citation and ask the planner to re-cite once |
| Each reported value equals the recomputed value (±0.01) | Overwrite it with the computed value |
| A timestamp is cited without a segment id or frame tag | Remove the claim or re-inspect |
| A proposed test lacks arms, varied, held_fixed or decision_rule, or lacks the cost fields when prices are given | One repair turn, then fill in from a template |
| The JSON schema fails | Deterministic re-serialisation |

Repairs are driven by validator signals, not by the model criticising itself. Huang et al. 2023, "Large Language Models Cannot Self-Correct Reasoning Yet", report that self-critique without outside feedback does not help **[assumption]**.

## 11. Evaluator

**Inputs:** the traces and output rows. **Output:** one verdict per scored case (PASS / WARN / FAIL), with a reason and the steps behind it.

**Checks:**
- **Evidence:** the brief and scopes were retrieved; cited ids exist, are on or before `as_of` and are in scope; peer and ineligible records serve only as benchmarks or for contrast.
- **Reasoning:** recompute every reported metric from the cited records; segment timestamps exist; comparison arms match ab_tests; test cost and deadline figures add up.
- **Decision:** invariants 1–5; the funded order agrees with the efficiency ranking; the rationale names the objective and the limit.

**LLM judge:**
- Scores only whether the rationale and creative claims are supported by the cited evidence. It never judges the numbers.
- Uses a different model family or size from the planner, randomises option order and never sees the planner's own score. These controls follow the position, verbosity and self-preference biases reported by Zheng et al. 2023, "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena" **[assumption]**.

**Comparison with the samples:**
- Exact matches on allocation and unallocated, overlap of decision-metric rows, and overlap of evidence-id sets.
- The target is to keep baseline v2's 37/37 **[verified: C1]**.

## 12. Usage and cost tracking

- **Logged per call:** timestamp, case_id, stage, provider, model, input/output/cache tokens, latency, cache hit, and prompt hash.
- **Storage:** written to `code/traces/usage.jsonl`.
- **Report:** `evaluation/usage_report.md` is built from that file with per-model and overall totals, average tokens per request, and estimated cost from a pricing table recorded with its date **[assumption]**.

## 13. Output writer

- **Header:** `case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale` **[verified: dataset/output.csv]**.
- **JSON format:** `json.dumps(separators=(",",":"), ensure_ascii=False)`, with `[]` when empty, `null` when pending and `0` for a measured zero **[verified: README]**.
- **Producing the 500 rows:**
  - All 500 rows come from one run.
  - A failed case is re-run, not patched.
  - At the end the writer asserts 500 unique ids that match the request file **[assumption]**.

## 14. Risks

| Risk | Likelihood | Effect | Evidence that would show the design is wrong |
|---|---|---|---|
| The samples never exercise snapshot changes or future limits | High **[verified: B]** | Silent errors on 114 or 184 scored cases | The evaluator finds cited ids after `as_of`; the hidden score is low on those cases |
| Wrong reading of a NULL scope cap | Medium **[open]** | Over-allocation in 73 cases | A clarification, or the leaderboard dropping when NULL is treated as uncapped |
| remaining_capacity is misread | Medium **[open]** | 17 candidates mis-capped | Reason text or samples contradict the units reading |
| The LLM gets the directives wrong (values in the text, gates) | Medium **[assumption]** | Wrong ranking in the 16 or more such cases | Directive values not found in the question text |
| The vision model misreads small on-screen text | Medium **[assumption]** | Wrong creative-gated limits | Disagreement with the ad_copy text or a second-frame read |
| Greedy is not what the graders expect for proportional splits | Low **[verified: C1 37/37]** | Allocation mismatch | A scored-request pattern such as "split evenly" |
| Cost or latency overrun | Low **[assumption]** | Missed deadline | Usage ledger above about 30k tokens per case |

## 15. Build plan

| Milestone | Exit test |
|---|---|
| M1 Data layer, evidence pack, solver | 37/37 samples, 270/270 metrics (same as C1) |
| M2 Directive extractor (LLM) | Matches every hand-labelled directive in the 37 samples plus 20 scored spot checks |
| M3 Media pre-pass | 88 files tagged; every sample creative citation resolves |
| M4 Planner and validator | 0 invariant failures on the samples; sample evidence-id recall ≥ 0.8 |
| M5 Evaluator and judge | One verdict per sample, with a hand-audited agreement of at least 90% |
| M6 Full 500-case run | 500 rows; validator 0 FAIL; usage report generated |
| M7 Packaging | `code.zip`, `output.csv` and `chat_transcript.zip` all pass SUBMISSION.md checks |

## 16. Open questions for the user

1. Which provider and API key should the runs use?
2. Does a NULL scope `max_spend_usd` mean no cap, or a $0 cap?
3. Is `remaining_capacity` a unit cap that should be converted to dollars?
4. Is `incentive_cost_usd` charged per outcome or once per plan?
5. What cost ceiling applies to the full run?

## 17. Conflicts found

| # | Conflict | Finding |
|---|---|---|
| K1 | Whether case_636/637 collide or are typos | They are not typos and do not collide. Scored ids run from 36 to 643, and 636/637 are absent from the scored file **[verified: A6]** |
| K2 | ad_139 capped at $90 versus $120 | Different scopes: case_636 uses scope_327 with ad-limit_69 = $90, and case_637 uses scope_328 with ad-limit_70 = $120. Both are effective and reported on 2026-11-22. Both worked answers are correct **[verified: ad_limits ad-limit_69, ad-limit_70; C1]** |
| K3 | "9 SQLite tables" | The repo has 8 SQLite files; problem_statement names 8; no "9" appears in the docs **[verified: A2]** |
| K4 | The brief says scope_40 is ineligible (case_02) | Incorrect. The 30 Chicago requests come from scope_35 (ineligible): outcome-report_40, delivery_20, ad_03. scope_40 is eligible with a $77 cap **[verified: case_scopes scope_35, scope_40; C1b]** |
| K5 | The "one ad per scope" rule | Broken by case_16 (scope_93) and case_26 (scope_70). Shared scope cap with ad sub-caps (v2) explains both **[verified: C3, C4; ad-limit_05, ad-limit_06]** |
| K6 | Duplicate files | `marketing_requests - Copy.csv` and `sample_output - Copy.csv` are byte-identical local copies that are not in the clone. Three chagee image pairs and one ikea image pair are identical **[verified: A1]** |
| K7 | ad_36's media looked "missing" in the first script pass | The path is a newline-separated carousel list; there are 0 missing files **[verified: A4]** |
| K8 | Brief primary versus request objective | Differs in some requests of 10 campaigns (03, 06, 09, 17, 28 use max_confirmed_outcomes; 07, 18, 20, 22, 27 use net_value). The request row governs **[verified: D2b]** |
| K9 | Coverage gap in the samples | 0 sample cases for future limits, snapshot changes, NULL caps or incentive costs; scored counts are 184, 114, 73 and 10 **[verified: B4, B1, C5c, D3]** |
