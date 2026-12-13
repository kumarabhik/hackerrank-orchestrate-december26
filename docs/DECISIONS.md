# Decisions D1–D5

**Evidence.** Every number below is printed in one of two files:
- `docs/checks/decisions_output.txt`, produced by `docs/checks/decisions.py` (D2, D4, and the "old" figures for D1, D3, D5).
- `docs/checks/finalise_output.txt`, produced by `docs/checks/finalise.py` (the final D1, D3, D5).

```
python -I docs/checks/decisions.py > docs/checks/decisions_output.txt
python -I docs/checks/finalise.py  > docs/checks/finalise_output.txt
```

Both scripts reuse the read-only evidence-table code in `docs/checks/challenge.py`. No paid model API was called. No vision model is configured, so every requirement that needs one is recorded as **unknown**.

**Baseline for every "plans changed" count.** The full chosen pipeline over the 500 scored requests: D1 + D2 + D3 (gate, then tie order) + D5 exact solver. Request typing (printed in decisions_output.txt):
- 484 standard requests
- 10 "full-budget alternatives" requests (D2)
- 6 requests that state per-ad values in the question text

**Status key.**
- `final`: settled by the files.
- `conditional`: rests on an assumption that the files neither confirm nor refute.
- `open`: not decidable yet.

---

## D1. NULL scope cap (eligible = 1, max_spend_usd IS NULL) [decision] status: conditional

- **Old choice (session 4).** NULL means no stated scope cap, chosen without checking the briefs for per-scope limits.
- **New choice.** The same reading, now **conditional** on a brief search that found no per-scope limit (finalise_output.txt §3a–3e).
  - NULL means "no stated cap", by assumption. The scope's room is unbounded; only the ad limit and the request budget cap spending.
  - Every NULL-cap allocation states "this scope has no stated spend cap" in the rationale.
  - The ≥50%-of-remaining-budget flag stays.
- **Why.**
  - **3a.** All 30 briefs were searched for cap / limit / maximum / per market / per region / per placement / no more than / at most / up to.
    - 30 sentences match, one per brief, and every one is "Testing allowance: Up to USD X of the total".
    - **0 sentences** mention both a scope word and a spend word.
    - So the branch "per-scope limit found → NULL is missing data" did **not** apply. No request ids are reported for it.
  - **3b.** Request budgets do not split the brief total.
    - Per campaign, the sum of request budgets is **2.65× (campaign_10) to 6.28× (campaign_16)** the brief total.
    - Requests are independent budget blocks, so the brief total cannot be used to infer a per-scope cap.
  - **3c.** There are **80 NULL-cap eligible scopes in 23 campaigns**. Campaigns 11, 18, 19, 22, 26, 28 and 30 have 0.
- **Counts (gated pipeline).**
  - **Plans changed by the $0 alternative: 67.** Examples: case_38, case_63, case_70, case_74, case_109.
  - **NULL-cap allocations taking ≥50% of the remaining budget: 53, in 51 requests.** The full list is printed; it starts case_38, case_63, case_70, case_74, case_115.
  - From decisions_output.txt (ungated): 75 NULL-cap allocations in 67 requests; 49 take ≥50% of the total budget.
- **What would flip it.** A brief, request or limit reason that states a per-scope spend limit. The decision then becomes "NULL is missing data" for that campaign.
- **Reversible:** yes. This is a single flag in the fundable-row builder.

`[decision] D1, status=conditional, chosen=NULL means no stated scope cap (assumption; no per-scope limit language in any brief), alternative=NULL means $0, changed-plans=67, flagged=53 allocations in 51 requests, reversible=yes`

## D2. Full-budget-alternative net-value requests (value and incentive outside the CSV) [decision] status: final

- **Which requests.** The 10 scored requests that say "The reservations are full-budget alternatives": case_59, 145, 245, 282, 291, 343, 346, 470, 518 and 626. The 6 requests that only state per-ad values in the question (case_36, 44, 158, 296, 532, 569) have no projection or incentive wording, so D2 doesn't apply to them. They go through the standard solver with the values from the text.
- **Chosen rule** (literal reading of the question):
  - Each eligible ad whose limit row (selected by the date rule) reads "full $P booking. Contribution is $C per qualifying order" is one option.
  - projected = floor(P × historical outcomes ÷ historical spend)
  - net = projected × C − projected × incentive_cost_usd − P
  - Fund at most one option: the one with the highest net, provided net > 0 and the settled secondary meets the limit. It is solved as a 0/1 MILP (D5).
  - Otherwise leave the whole budget unallocated.
- **Alternative.** Charge the incentive once per plan: net = projected × C − incentive − P.
- **Plans changed by the alternative: 0.**
  - The per-option nets differ, e.g. case_59 ad_101 nets 46.65 per order versus 57.65 once, but the winning option is the same in all 10.
  - 9 of 10 are funded. case_470 funds nothing because both options are negative under either rule (−44.0 and −35.25 per order).
- **Ambiguity.** **0 of 10** ambiguous. All 10 contain all four instructions: "per-order incentive", "rounding down", "at most one" and "subtract the reservation price". No sample has an incentive or full-budget alternatives (the printed list is `[]`), so no worked example exists. The reading rests on the question text alone.
- **Reversible:** yes. This is a single switch for the incentive mode.

`[decision] D2, status=final, chosen=literal (floor projection, per-order incentive, at most one, net>0), alternative=incentive once per plan, changed-plans=0, reversible=yes`

## D3. Creative requirements and ties [decision] status: final

- **Old choice (session 4).** Rank by efficiency, then ad_id, then scope_id. A creative requirement was never checked. In 9 requests (case_61, 64, 171, 267, 304, 326, 407, 452, 516), the ad_id tie-break funded the ad the requirement rules out (decisions_output.txt, D3b).
- **New choice.** A creative **gate runs before ranking**. The tie rule then applies only to rows that pass the gate. The model never chooses among ties.
  1. Extract each creative requirement from the question text.
  2. Give each (request, ad) pair a verdict from text fields only (ad_copy, cta, media filename).
     - Visual-only requirements → **unknown**. No vision model is configured; no guessing.
     - A text requirement → **pass** only if every key term appears (coverage 1.0); **fail** if none appear; otherwise unknown.
     - A mixed requirement → **fail** if none of its wording terms appear; otherwise unknown, because the visual half cannot be checked.
  3. Gate:
     - **fail** → excluded.
     - **unknown** → excluded from funding, and listed in the rationale for review.
     - **pass** → eligible.
  4. Rank by efficiency desc, ad_id asc, scope_id asc (numeric suffix).
- **Why.** The 9 contradictions show that treating a requirement as a tie-break can fund a non-compliant creative. Gating turns the model's job into compliance ("does this creative meet the requirement"), not preference. Genuine ties stay deterministic.
- **Extraction (1a–1b).**

  | Item | Count |
  |---|---|
  | Requests with an extracted requirement | **20** (all scored, 0 samples) |
  | Requirement category | "requires the shipped creative to use …", 20 |
  | Requirements naming an ad_id | **0** |
  | Requests that only point to a requirement stated elsewhere | 36 |
  | Manual-review candidates (creative words, no requirement extracted) | 285 |

  Requirement sentences that end in "?" are skipped. Example: case_237's "which on-screen wording must be retained?" asks for a requirement; it does not state one.
- **Verdicts (1d), 40 (request, ad) pairs.**

  | Verdict | Pairs |
  |---|---|
  | pass | **2** |
  | fail | **4** |
  | unknown | **34** |

  - Requirement types: visual 9, mixed 6, text 5.
  - The passes are case_267 → ad_47 and case_326 → ad_61.
  - Supplementary: 20 (request, ad, scope) rows in 10 scored requests carry a creative condition in the date-selected limit reason. All 20 are unknown from text.
- **Effect (1f).**
  - Samples: **37/37** with the gate.
  - **Scored plans changed vs ungated: 20.**
  - **Scored requests left with no fundable candidate: 18.**
  - Of the 9 old contradictions: case_267 and case_326 move to the passing ad. The other 7 are unfunded because both candidates are unknown or fail.
  - If the limit-reason conditions are also gated: 37/37 samples, 30 plans changed, 30 with no allocation. This is **not adopted**; see Open.
- **Cost.** 18 requests fund nothing until a vision-capable check turns their unknowns into pass/fail. That is the deliberate price of "do not guess".
- **Reversible:** yes. The gate is one filter step before ranking. Unknown can be re-mapped once a vision model is configured.
- **Open.** Gating on limit-reason creative conditions (20 rows / 10 requests) waits for the same vision check.

`[decision] D3, status=final, chosen=creative gate before ranking (fail excluded; unknown excluded and listed for review; pass eligible), then efficiency desc, ad_id asc, scope_id asc; model never picks among ties, alternative=ungated tie order, changed-plans=20 (18 left unfunded), verdicts pass=2 fail=4 unknown=34, sample match 37/37, reversible=yes`

## D4. A/B tests without random assignment [decision] status: final

- **Distinct values.** All distinct `assignment_method` strings are printed in full with their counts.
- **Tokens.** The random-like tokens present are: `random` 56, `randomized` 58, `randomization` 60.
  - Counting only {random, randomized, randomised, randomly} marks 114 rows as random. That would wrongly drop the 60 rows saying "…was established before randomization".
  - With `randomization` included: **174 rows random, 36 rows with no random token**, in **12 comparisons**. No comparison mixes the two classes. The 12 are ab-test_52, 58, 107, 161, 219, 355, 412, 449, 457, 541, 565 and 596.
- **What the 36 rows describe** (overlapping keyword counts):

  | Description | Rows |
  |---|---|
  | Roster pre-assignment or reconciliation | 27 |
  | Audience expansion that refilled an arm from the general pool | 3 |
  | Late returns adjustment | 3 |
  | Session/browser keying | 3 |

  The first group is "not random". The other three are measurement-integrity problems, which also argue against crediting a single element.
- **Chosen.** For these 12 comparisons, do not credit a single changed element. Compare the arms as whole ads. Set the comparisons_json status to `analyzed` with the note "assignment not random (roster pre-assigned / contamination noted)".
- **Alternative.** Credit the changed element when held_fixed covers everything else. held_fixed says, for example, "offer and CTA, same media and original body copy, same market, channel and delivery dates…".
- **Plans changed by the alternative: 0.** The solver does not read A/B results. The alternative changes comparisons_json and creative recommendations in 12 scored requests (case_52, case_58, case_107, case_161, case_219, …).
- **Reversible:** yes.

`[decision] D4, status=final, chosen=no single-element credit for the 12 comparisons without a random token, alternative=credit if held_fixed covers the rest, changed-plans=0 (12 requests' comparisons_json change), reversible=yes`

## D5. Solver [decision] status: final

- **Old choice (session 4).** An exact MILP with greedy as cross-check. No library version was pinned, and there was no rule for non-optimal results.
- **New choice.**
  - Library: `scipy.optimize.milp` (HiGHS).
    - Version **scipy 1.17.1**, from module `scipy.optimize._milp`.
    - PuLP and OR-Tools are not installed.
    - Pin the exact version (`scipy==1.17.1`) in requirements.txt when the solution is built. requirements.txt is not created this session because no solution code is written.
  - **Fail the request run if any solve returns a status other than optimal (0).** There is no silent fallback.
  - Greedy runs as a **cross-check only**. It never supplies the answer.
  - The model itself is unchanged:
    - Variables: an integer whole-dollar amount and a binary flag per fundable (ad, scope) row.
    - Constraints: ad limit, scope cap, budget.
    - Objective: maximize efficiency × dollars. A second solve applies D3's tie order while staying at the optimum.
    - D2 requests use the 0/1 at-most-one model.
- **Why.** A pinned exact solver with a hard status check is reproducible. Greedy has no 0/1 mode for D2.
- **Counts (finalise_output.txt §2).**
  - **Determinism:** the gated pipeline was run twice on all 500 requests. **0 requests differ.**
  - Statuses observed: 4036 solves, all status 0 "Optimization terminated successfully".
  - **Exact vs greedy after the gate: 491 agree, 9 disagree.** All 9 are D2 full-budget-alternative requests: case_59, 145, 245, 282, 291, 343, 346, 518, 626. The MILP is right there; see the old D5 reasoning below.
  - Sample match 37/37.
- **Old D5 figures (decisions_output.txt, ungated).**
  - 9 disagreements, same ids.
  - 0 invariant violations on 500 plans.
  - 498 of 500 plans fund something.
- **Open: indivisible bookings (1g).**
  - 20 (request, ad, scope) rows in 10 scored requests have a limit reason that says "indivisible booking / no partial placement".
  - The current model treats them as ordinary caps. **10 gated plans book a partial amount**; for example, case_54 books ad_41 at 89.0 of a 150.0 booking.
  - Modelling them needs a 0/1 "all or nothing" variable on those rows. That is a small extension of the same MILP, but it is not decided this session.
- **Reversible:** yes. Greedy stays implemented as the cross-check.

`[decision] D5, status=final, chosen=scipy.optimize.milp (HiGHS) scipy==1.17.1 pinned, fail on non-optimal status, greedy cross-check only, alternative=greedy only, changed-plans=9 (all D2), determinism diff=0, reversible=yes; open sub-item=indivisible bookings (10 partial plans)`

---

## Summary

| Decision | Status | Chosen | Alternative | Plans changed | Sample match |
|---|---|---|---|---|---|
| D1 NULL scope cap | conditional | No stated cap (assumption; 0 per-scope limit sentences in 30 briefs); ≥50% flag on 53 allocations in 51 requests | $0 | 67 | — |
| D2 Full-budget alternatives | final | Literal: floor projection, per-order incentive, at most one, net > 0 | Incentive once per plan | 0 | — (no sample covers it) |
| D3 Creative gate + ties | final | Gate before ranking (fail and unknown excluded; unknown listed for review), then efficiency, ad_id, scope_id; the model never picks | Ungated tie order | 20 (18 left unfunded); verdicts 2 pass / 4 fail / 34 unknown | 37/37 |
| D4 Assignment not random | final | No single-element credit (12 comparisons, 36 rows) | Credit if held_fixed covers the rest | 0 (12 requests' comparisons_json change) | — |
| D5 Solver | final | scipy 1.17.1 milp/HiGHS, pinned, fail if not optimal; greedy cross-check | Greedy only | 9 (all D2); 0 run-to-run diffs | 37/37 |

**Open items not decidable from the files.**
- 34 unknown creative verdicts, plus 20 limit-reason creative conditions. These need a vision model.
- Indivisible bookings: 10 partial plans.
- Whether NULL really means "no cap" (D1 assumption).
