# Challenge of docs/DESIGN.md

**Evidence.** Every number below is printed in `docs/checks/challenge_output.txt`. That file is produced by `docs/checks/challenge.py`:

```
py -I docs/checks/challenge.py > docs/checks/challenge_output.txt
```

The script opens SQLite read-only (`mode=ro` URIs), uses repo-relative paths, and contains no answer constants.

**Section names.** "§" refers to DESIGN.md. "VER" refers to VERIFICATION.md.

## 1. Summary

1. **The solver doesn't fit some request types (N1).** 10 scored net_value requests ask for a choice between *full-budget alternatives* with floor-projected outcomes and per-order incentives. Greedy cap-filling (§6) cannot express that. Their contribution terms are in `ad_limits.reason`, not in the question text or the CSV.
2. **§2.1 and §4 misstate where values live (P5e).** Only 6 of the 16 "value only in question text" requests have the value in the text. The other 10 have none there.
3. **Tie-breaking decides 31 scored allocations (N2, P1).** These are exact efficiency ties, and reversing the tie order changes the allocation. 24 of the 31 carry creative-gate wording. The design names no tie-break rule.
4. **K9 and §14 numbers have the wrong units (P2).**
   - 114 is outcome series (84 requests); 184 is limit rows (142 requests).
   - Allocations that actually change: 44 requests if the snapshot cutoff is ignored, 73 if the limit dates are ignored, and 67 if a NULL cap means $0.
5. **The samples are not blind to the cutoff (P1c, P11).** 31 sample cases have secondary series with snapshots after `as_of`, and ignoring the cutoff changes 6 sample allocations. "Samples exercise none of the snapshot traps" holds only for outcome-count changes.
6. **The "31 if NULL = $0" figure is stale (P5a).** It came from a pre-v2 variant. Under the adopted v2 it is 68 (strict $0) or 36 ($0 unless an ad limit exists).
7. **The case_429 explanation is wrong (P3).** The second gate is not implemented. The no-fund result comes from the request's own `>= 94` metric, where the values are 93.0 and 92.0.
8. **Some [verified] tags rest on documents, not scripts (P9).** 10 tags cite only a document and 2 cite nothing checkable. The tag counts are 82 / 29 / 8 after excluding the legend, not 82 / 30 / 9.
9. **The "Bandits with Knapsacks" citation doesn't support the greedy claim (P10).** That claim is fractional-knapsack optimality; BwK is about learning with unknown rates.
10. **The remaining_capacity open question is moot (N4).** Every scored capacity row is 0 with max_spend 0.

## 2. Problems P1–P12

### P1. v1 versus v2 (the 37/37 rule)

**Verdict: PARTLY.** Affects §6, §15 M1 and §17 K5.

- **The rule as implemented.**
  - Fundable means: an eligible client scope of this case, a campaign ad of this campaign, a confirmed primary with more than 0 outcomes, and a confirmed secondary that meets the limit.
  - Rows are sorted by efficiency, descending: outcomes/spend, or net/spend for net_value.
  - Ties use a stable sort: case_scopes rowid order, then first-delivery order.
  - Each row gets min(ad cap, remaining scope room, remaining budget).
- **v1 has two readings.**
  - v1 picks the best ad per scope *before* dropping $0-cap rows: **34/37** (misses case_16, case_26, case_35).
  - v1b drops $0-cap rows first, which is how VER was run: **35/37**.
  - v2 gets **37/37**.
- **(a) Generalization.**
  - v2 was adopted after two misses. Both have the same structure: an ad limit below the scope cap (ad-limit_05 is $30 against scope_93's $75; ad-limit_06 is $25 against scope_70's $105).
  - That structure exists in **163** scored requests.
  - Nothing in the samples contradicts v2, but only 2 samples discriminate between v1 and v2, so the evidence is thin rather than fitted.
- **(b) Scored requests where v1 and v2 allocate differently: 12.** These are case_54, 63, 197, 236, 247, 307, 308, 440, 477, 520, 586 and 614. In each, v2 adds a second ad to the same scope and drives unallocated to 0.
- **Ties.**
  - **32** requests have exact efficiency ties among fundable rows.
  - In **31** of them (none in the samples), reversing the tie order changes the allocation.
  - Example: in case_61, ad_63 and ad_64 in scope_1087 both have spend 635.16 and 78 outcomes. The forward order funds ad_63 with $140; the reversed order funds ad_64.
- **(c) Sample exposure** (distinct case_ids, computed):

| Trap | Scored cases (units) | Sample cases (units) |
|---|---|---|
| eligible NULL-cap scope | 73 (80 scopes) | 0 |
| incentive_cost_usd set | 10 | 0 |
| limit row effective after as_of | 142 (184 rows) | 0 |
| outcome series: latest visible ≠ earliest | 84 (114 series) | 0 |
| outcome series with snapshot after as_of | 53 (54) | 0 |
| **secondary series with snapshot after as_of** | 11 (11) | **31 (60)** |

### P2. Units of 114, 184, 73 and 10

**Verdict: CONFIRMED.** Affects §2.5, §2.7, §14 and §17 K9.

**Units of the four numbers:**

| Number | Unit | Distinct scored requests |
|---|---|---|
| 114 | outcome series | 84 |
| 184 | limit rows | 142 |
| 116 | limit rows reported after as_of | 74 |
| 73 | requests (80 eligible NULL-cap scopes) | 73 |
| 10 | requests with incentive_cost_usd | 10 |

**Decision impact** — scored requests whose v2 allocation changes under each alternative reading:

| Alternative reading | Scored requests changed |
|---|---|
| Ignore the snapshot cutoff | **44** (and 6 samples) |
| Include deliveries after as_of | 0 |
| Use the latest limit row regardless of dates | **73** |
| Use the limit's reported_on only | 51 |
| effective_on ≤ decision_deadline | 0 |
| NULL scope cap = $0 | **67** |

### P3. case_429

**Verdict: CONFIRMED.** Affects VER C5b and §2.1.

- The question requires "first-attempt floor ≥94%" **and** "zero live-mode misroutes … apply separately".
- `verify_dataset.py` never mentions `live_mode` and never reads the question text. In other words, the second gate is not implemented.
- The eligible rows are:
  - ad_107 / scope_548: first_attempt 93.0, live_mode_misrouting 0.0
  - ad_108 / scope_548: first_attempt 92.0, live_mode_misrouting 0.0
- The baseline therefore funds nothing because both ads fail the request's own `>= 94` gate. Both would *pass* the second gate. The VER attribution ("a second gate") is wrong, although the outcome (no funding) is right.

### P4. A/B assignment

**Verdict: PARTLY.** The suspected bug is refuted, but the design's label is unsupported. Affects §2.8, §9 and §11.

- There are 195 distinct raw strings. No string contains "non-random" or "not random".
  - By class: random 174, other 36.
  - The naive `'random' in text` test also gives 174, so the count did not change.
- The 36 "other" rows form **12 comparisons**, all reading "independent post-flight roster reconciliation … second treatment batch was preassigned on the same roster" (e.g. ab-test_412).
- They describe preassignment, not non-random assignment. §2.8 and §9 call them "non-random", which no text states.

### P5. Numbers printed nowhere

**Verdict: PARTLY.**

- **(a) "31 if NULL = $0" — stale.**
  - The script reproduces 31 only with v1b plus "NULL = $0 unless an ad limit exists".
  - Under the adopted v2: 36 with that same reading, **68** with a strict $0.
  - Of the 75 NULL-cap allocations (in 67 requests), all 75 are lost under a strict $0.
  - Affects VER C5 and §6.
- **(b) Status agreement 270/270 — now printed.** primary 270/270, secondary 270/270, meets_limit 270/270.
- **(c) ad-limit_05 and ad-limit_06 — rows printed.** ad-limit_05: scope_93, ad_69, $30, reason "available stock". ad-limit_06: scope_70, ad_120, $25. The scope caps are 75 and 105.
- **(d) secondary-report_04 — row printed.** Numerator NULL, denominator 28, reported 2026-06-05, settles_on 2026-06-08. case_01's as_of is 2026-06-05 and its deadline is 2026-06-07. secondary-report_05 later shows 0/28 on 2026-06-08.
- **(e) "16 values only in the text" — REFUTED.**
  - 6 requests name per-ad dollar values in the text: case_36, 44, 158, 296, 532 and 569, at $22/$25 or $18/$25.
  - **10** requests (case_59, 145, 245, 282, 291, 343, 346, 470, 518 and 626) have no value in the text. Their contribution is in `ad_limits.reason`, e.g. ad-limit_737: "Contribution is $9.20 per qualifying order … before the per-order incentive".
  - Affects §2.1 and §4.

### P6. Wording of the case_02 brief

**Verdict: CONFIRMED.** The K4 wording misleads. Affects §17 K4 and VER known-conflict 2.

- case_02 belongs to campaign_01 (ikea.md). Its only relevant sentence: "Encourage adults in New York City and Chicago who own an eligible IKEA chest of drawers or dresser…".
- No brief contains any scope_, ad_, case_, delivery_ or ad-limit_ ID (count 0), and none names scope_40.
- K4's "brief" meant the *session prompt's* hand-checked list, not a campaign brief.
- The substance of K4 stands. scope_35 is ineligible and scope_40 is eligible ($77), and the two **differ only in age_band, 18–24 versus 18+**. That age band is the real "city name alone" trap.

### P7. Objective mismatches

**Verdict: PARTLY.** Affects §17 K8 and §2.10.

| Campaigns | Brief primary | Request objectives | Reading |
|---|---|---|---|
| 02 | "Net fulfilled units" | max_confirmed 19, net_value 2 | **Match**: max_confirmed counts the brief's unit |
| 03, 06, 09, 17, 28 | "Cost per …" | max_confirmed 4/2/2/2/2 | **Match for allocation**: both rank by outcomes/spend (§6) |
| 11, 26 | "Net contribution" | net_value 21 each | Match |
| 07, 18, 20, 22, 27 | "Cost per …" | net_value 2 each | **Real mismatch.** All 10 are the incentive / full-budget-alternative requests (N1) |
| others | "Cost per …" | cost_per_outcome | Match |

- With a constant per-outcome value, net/spend ranks rows identically to outcomes/spend: identical in 36 of 36 scored net_value requests that have a value. The ranking differs only when per-ad values differ or an incentive applies.
- K8's "differs in 10 campaigns" therefore overstates the mismatch. Only the 10 requests in N1 are a different decision problem.

### P8. Greedy allocation into NULL-cap scopes

**Verdict: CONFIRMED** (high risk). Affects §6 and §14.

- 75 allocations fall in NULL-cap scopes. What limits each one:
  - budget: 29
  - ad limit: 38
  - ad limit equal to the budget: 8
- 37 of them take **all** the remaining budget.
- **49** NULL-cap allocations take ≥50% of the budget, in 49 requests. Examples: case_38, 70, 74, 116 and 179 put 100% of the budget into a single (ad, scope) pair. The full list is in the output.
- Funded amount divided by historical spend: median 0.16, max 2.06. The extrapolation is mild in the median but up to about 2× at the max.

### P9. Tag inventory

**Verdict: CONFIRMED.** Affects the legend and every section.

- Excluding the legend (one tag of each type), the substantive counts are **82 verified, 29 assumption, 8 open**. The previous reply said 30 and 9 because it counted the legend.
- **10 [verified] tags cite only a document:** L13, L15, L16, L20, L98, L194 (problem_statement), L200, L207, L247 and L248.
- 3 tags mix a document with a script section: L96, L97 and L206.
- 2 tags cite neither a section nor a document: L148 ("invariant 9") and L194 ("sample case_01 …").
- Proposal: replace document-only tags with `[source: <doc>]`, and make L148 and L194 point at P5d and the C3 output.

### P10. Citations

**Verdict: PARTLY.** Affects §6, §7, §10 and §11. Titles were verified by web search (sources at the end).

| Paper | Claim in DESIGN | Supports it? |
|---|---|---|
| Badanidiyuru, Kleinberg, Slivkins, "Bandits with Knapsacks" (arXiv 1305.2545; FOCS 2013) | Greedy-by-ratio is optimal under linear caps | **No.** BwK is about *learning* under resource constraints with unknown rates. The supporting result is the greedy solution of the **fractional knapsack / bounded LP** (Dantzig, 1957; this attribution is from memory and was not web-verified). BwK is relevant only if exploration (funding to learn) were in scope; otherwise drop it. Note that greedy optimality does not hold for the full-budget alternatives of N1 (an integer, 0/1 choice) |
| Huang et al., "LLMs Cannot Self-Correct Reasoning Yet" (arXiv 2310.01798; ICLR 2024) | Repairs driven by validator signals, not self-critique | **Yes.** The paper shows intrinsic self-correction without external feedback does not help and can hurt |
| Zheng et al., "Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena" (arXiv 2306.05685; NeurIPS 2023) | Position, verbosity and self-preference biases; option order randomized | **Yes**, for the biases and position swapping. "Use a different model family" is a reasonable inference from self-enhancement bias, not a result tested in the paper |
| Liu et al., "Lost in the Middle" (arXiv 2307.03172; TACL 2024) | Key facts at the start and end; a short pack | **Yes** (U-shaped accuracy by position) |
| Yao et al., "ReAct" (arXiv 2210.03629; ICLR 2023) | Tool-using planner loop | **Yes** |

### P11. What the samples validate

**Verdict: PARTLY.** Affects §14 and §15.

| Design decision | Validated by samples? | Evidence |
|---|---|---|
| cpo, rate and net formulas; pooling weighted by denominator | Yes | 270/270 metric and status agreement; pooled rates never flip when unweighted (0) |
| Secondary pending at cutoff is not funded | **Yes** | 31 sample cases with post-as_of secondary snapshots; ignoring the cutoff changes 6 sample plans |
| Equality passes at the limit | Yes (3 rows) | VER C2 |
| Shared scope cap with ad sub-caps (v2) | Weakly (2 cases) | case_16, case_26 |
| Outcome snapshot changes before the cutoff | **No** | 0 sample cases versus 84 scored |
| Limits effective after as_of | **No** | 0 versus 142 |
| NULL scope cap | **No** | 0 versus 73 |
| Incentive costs and full-budget alternatives | **No** | 0 versus 10 |
| Tie-breaking | **No** | the only sample tie (case_05) never changes the allocation; 31 scored allocations do |
| Creative-gated funding | **No** | 0 sample tie cases; 24 tie-dependent scored cases carry gate wording |

### P12. Other failure paths

**Verdict: REFUTED** (no counterexamples). Affects §2.

| Check | Result |
|---|---|
| success_event visible only on peer deliveries | 0 |
| secondary_metric visible only on peer deliveries | 0 |
| Requests with no eligible-scope delivery on or before as_of | 0 |
| Deliveries after as_of in a request's scopes | 0, and 0 with visible snapshots |
| Limit rows effective ≤ as_of but reported after as_of | 0 |
| Segment rows reported after as_of | 0 |
| Media paths or file hashes shared across campaign_ids | 0 / 0 (the duplicate images in VER A1 are within one campaign) |
| Pooled rates mixing different window_days | 0 |
| Pooling | 10 eligible scored rows pool more than one delivery; 0 flip meets_limit under an unweighted mean |

## 3. New problems

| ID | Verdict | Finding (numbers from the output) | Affects |
|---|---|---|---|
| **N1** | CONFIRMED | 10 net_value requests (2 each in campaigns 07, 18, 20, 22 and 27) say "full-budget alternatives … use at most one … project whole outcomes = floor(price × historical outcomes per dollar) … subtract the per-order incentive … then subtract the reservation price". Their contribution terms are in `ad_limits.reason` (36 rows, 12 requests). This is a 0/1 choice, not greedy cap-filling, and baseline v2 funds none of them | §5, §6, §7 |
| **N2** | CONFIRMED | 31 scored allocations depend on tie order. 24 of them have creative-gate wording in the question (20 questions) or in a limit reason (44 requests). 437 scope/date groups contain two ads with identical spend, i.e. paired trial variants. The tie must be broken by inspecting the creative, not by row order | §6, §8 |
| **N3** | CONFIRMED | `ad_limits.reason` carries business terms: 160 creative conditions, 70 reservation/price, 70 future windows, 104 provisional/earlier. The date rule picks no row whose text negates itself; the 4 regex hits are false positives on gate text. case_59's "Not approved for the current booking" row (effective 07-25) is excluded by as_of 2026-07-24. The date rule is safe, but the reasons must be *read* | §2.7, §6, §8 |
| **N4** | CONFIRMED | All 17 eligible scored rows with remaining_capacity have capacity 0 and max_spend 0. The only non-zero capacity is ad-limit_01 (12 units × $9.00 = 108 > $55, so it doesn't bind). The §6 and §16 open question has no effect | §6, §16 |
| **N5** | CONFIRMED | v1's score depends on whether $0-cap rows are dropped before choosing the best ad per scope: 34 versus 35 | §6, VER C1a |
| **N6** | CONFIRMED | 31 scored rows pass the secondary limit but have a *pending primary*. The design handles them (not fundable), but they need a `pending` primary status in decision_metrics, which no sample shows | §5 |
| **N7** | CONFIRMED | Samples report decision_metrics only for eligible rows: 270 reported, 256 ineligible omitted. §7 should say so | §7, §13 |
| **N8** | CONFIRMED (supports the design) | 0 non-integer budgets, caps, ad limits or v2 allocations, so invariant 10 holds without assumption | §3 |

## 4. Proposed edits to DESIGN.md (not applied)

| Section | Current text | Proposed text |
|---|---|---|
| §2.1 | "In 16 net_value requests, `outcome_value_usd` is blank and the per-ad value appears only in the question text" | "Of 16 net_value requests with blank `outcome_value_usd`, 6 state per-ad values in the question text. 10 take signed contributions from `ad_limits.reason` and an `incentive_cost_usd`, and use a full-budget-alternative rule [verified: CHALLENGE P5e, N1]" |
| §2.7 | "use the row with the largest `effective_on`…" | Add: "`reason` also carries contribution terms, reservation prices and creative conditions (160 rows), and the planner must read them [verified: CHALLENGE N3]" |
| §2.8 / §9 | "36 of 210 rows describe non-random assignment" | "36 rows (12 comparisons) describe roster-based preassignment with post-flight reconciliation. Treat their randomization as unproven [verified: CHALLENGE P4]" |
| §6 | Greedy only | Add a second mode for "full-budget alternatives": project floor(price × outcomes/spend), net = outcomes × contribution − outcomes × incentive − price, and pick the single best option with positive net. Add a tie rule: resolve ties by creative gate first, then by lower spend, then flag it in the trace |
| §6 | "Bandits with Knapsacks … known-rates baseline" | "Greedy-by-ratio is optimal for the fractional knapsack / bounded LP (Dantzig 1957). BwK applies only if exploration is in scope" |
| §6 / §16 | remaining_capacity [open] | "Moot: every scored capacity row is 0 with a $0 cap [verified: CHALLENGE N4]" |
| §14 / §17 K9 | "Silent errors on 114 or 184 scored cases" | "114 series in 84 requests; 184 limit rows in 142 requests. Decision impact: 44 requests (snapshot cutoff), 73 (limit dates), 67 (NULL cap = $0)" |
| §17 K9 | "0 sample cases for … snapshot changes" | "0 for outcome-count changes; 31 sample cases do exercise secondary snapshots after as_of" |
| §17 K4 | "The brief says scope_40 is ineligible" | "The session prompt said…; no campaign brief names any scope. scope_35 and scope_40 differ only in age_band" |
| §17 K8 | "Differs in some requests of 10 campaigns" | Use the P7 table: real mismatches are only the 10 N1 requests |
| Legend and tags | `[verified: <doc>]` | `[source: <doc>]` for the 10 document-only tags; fix L148 and L194 |
| VER C5 | "31 if NULL = $0" | "68 (strict $0) or 36 (v2, $0 unless an ad limit exists)" |

## 5. Open questions only you can answer

1. **NULL scope cap.** Does it mean no cap or $0? This changes 67 scored allocations, and 49 NULL-cap allocations take ≥50% of the budget.
2. **N1 requests.** Should they follow the question's full-budget-alternative recipe literally? In particular, should the incentive be charged per projected outcome?
3. **Ties broken by creative gates.** Is it acceptable that a vision-model judgment decides 24 or more scored allocations?
4. **The 12 roster-preassigned comparisons.** Should they count as controlled tests?

## 6. Files created in this session

| File | sha256 |
|---|---|
| docs/checks/challenge.py | `4ccbad290d4534534bc39086829fafd45c38878cad6c3c6bc3e04863fdea6eb9` |
| docs/checks/challenge_output.txt | `8b272e6571cf73f33009cc12e64c5414cfb7e5dd48ed811bcf63beea20251c84` |
| docs/CHALLENGE.md | recorded in log.txt (a file cannot contain its own hash) |

**Sources for P10:**
- [arXiv 1305.2545 (BwK)](https://arxiv.org/abs/1305.2545v1)
- [arXiv 2310.01798 (Huang et al.)](https://arxiv.org/abs/2310.01798)
- [arXiv 2306.05685 (Zheng et al.)](https://arxiv.org/abs/2306.05685)
- [arXiv 2307.03172 (Liu et al.)](https://arxiv.org/abs/2307.03172v3)
- [arXiv 2210.03629 (Yao et al.)](https://arxiv.org/abs/2210.03629)
