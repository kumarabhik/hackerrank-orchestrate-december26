# Dataset Verification (design phase)

Every number below was produced by `docs/checks/verify_dataset.py`. The raw output is `docs/checks/verify_output.txt`, 564 lines.

- **Run with:** `py -I docs/checks/verify_dataset.py > docs/checks/verify_output.txt`
- **Hardcoded answers:** none. The script derives everything from `dataset/` and the request row, and compares against `sample_output.csv` only after deriving.
- **Run date:** 2026-12-12. Python 3.11.9, ffprobe from the local ffmpeg build.

---

## A. Inventory

### A1. Files and hashes
- **Contents of dataset/:** 8 SQLite files, 30 briefs, 88 media files, 4 CSVs plus 2 copies, and `output_json.md`.
- **Six groups of byte-identical files:**

| sha256 (prefix) | Files | Note |
|---|---|---|
| `bd60db76ca825e5e` | `marketing_requests.csv`, `marketing_requests - Copy.csv` | The copy was **not in the fresh clone**. It is a local duplicate. |
| `5b960ed99295102a` | `sample_output.csv`, `sample_output - Copy.csv` | The copy was **not in the fresh clone**. It is a local duplicate. |
| `951577ec…`, `bc48b620…`, `d62dd3a0…` | `chagee/tiramisu-teas-1-…-0{1,2,3}.jpg` = `tiramisu-teas-2-…-0{1,2,3}.jpg` | Two Chagee carousels use identical images. |
| `a925d723be15e7ba` | `ikea/wall-anchoring-dresser-…jpg` = `ikea/wall-anchoring-family-safety-…-preview-…jpg` | Two IKEA creatives share one image. |

### A2. SQLite
- **Files found:** 8. All 8 are named in problem_statement "Files Provided", so none is missing.
- **The "9 tables" claim:** the problem statement does not say 9; `grep` found no such text. **Conflict K3** (section 17 of DESIGN.md).

| Table | Rows | Keys / UNIQUE | CHECKs that matter |
|---|---|---|---|
| ab_tests | 210 | PK (comparison_id, arm_id, delivery_id) | none |
| ad_limits | 792 | PK limit_id | max_spend ≥ 0; capacity ≥ 0; at least one of the two is set |
| ads | 221 | PK ad_id; UNIQUE (campaign_id, ad_id) | ad_source ∈ {campaign, peer} |
| case_scopes | 1239 | PK scope_id | eligible ∈ {0,1}; case_id NULL ⇔ eligible NULL and max_spend NULL |
| delivery_report | 2155 | PK delivery_id | counts ≥ 0 |
| outcome_reports | 4571 | PK report_id; UNIQUE (delivery_id, event, reported_on) | stage ∈ {funnel, outcome}; settles_on set ⇒ count NULL |
| secondary_reports | 2193 | PK report_id; UNIQUE (delivery_id, metric, reported_on) | 0 ≤ numerator ≤ denominator; settles_on set ⇒ numerator NULL |
| video_segment_metrics | 594 | PK segment_report_id | end > start; playbacks_at_end ≤ playbacks_at_start |

### A3. Briefs
- 30 brief files map to 30 unique campaign_ids.
- The request files use 30 campaign_ids. None lacks a brief, and no brief is unused.

### A4. Media
- 213 of 221 ads have a media_path.
  - 8 are text-only: ad_12, ad_58 to ad_62, ad_162, ad_163.
- Missing files: 0. Orphan files: 0.
- 60 .jpg and 28 .mp4 files.
- Ads by source and media type: campaign/image 107, campaign/video 92, campaign/none 8, peer/image 14.
- **Trap:** 6 ads have a newline-separated list of media paths (carousels).
  - ad_33, ad_36 and ad_153 have 8 images each.
  - ad_103, ad_104 and ad_106 have 3 images each.
- Several media files are shared across ads. For example, `att/bring-your-phone-still…jpg` is used by 4 ads.

### A5. Referential integrity
All orphan counts are **0**. That covers:
- delivery.scope_id and delivery.ad_id
- the delivery_id in outcome, secondary, segment and ab_tests rows
- ad_limits scope_id and ad_id
- ad_limits (scope, ad) pairs that have no delivery

There are also 0 campaign ads in peer scopes and 0 peer ads in client scopes.

### A6. Request coverage
- **Scored:** 500 rows, 500 unique ids, range case_36 to case_643.
- **Sample:** 37 rows, 37 unique ids: case_01 to case_35, plus case_636 and case_637.
- Overlap between sample and scored: **0**. Every request has case_scopes rows and at least one eligible scope.

### A7. Vocabulary
- Unknown success_event or secondary_metric values: 0 in both files.
- Every request's success_event and secondary_metric appear in that request's own scopes.
- **Objectives, scored:** cost_per_outcome 418, net_value 52, max_confirmed_outcomes 30.
- **Objectives, sample:** 34 / 2 / 1.
- **Operators:** scored `<=` 490 and `>=` 10; sample 33 and 4.
- **measurement_definition:** set on 522 of 4571 outcome rows, 90 of them on peer deliveries.

---

## B. Cutoff and snapshot traps

| Check | Scored | Sample | Whole table |
|---|---|---|---|
| (delivery, event) pairs with more than 1 outcome snapshot | 167 visible | **0** | 167 of 4402 |
| … latest-on-or-before-as_of count differs from the earliest count | **114** | 0 | 167 of 167 differ |
| Outcome rows with count NULL | | | 62, all with settles_on |
| settles_on set but count not NULL | | | 0 |
| Latest visible count NULL even though settles_on ≤ as_of | 0 | 0 | |
| Secondary pairs with more than 1 snapshot | 15 visible (5 differ) | 61 visible (0 differ) | 76 of 2116 |
| Secondary rows with numerator NULL | | | 77, all with settles_on |
| Secondary rows with denominator 0 | | | 0 |
| ad_limits with effective_on later than reported_on | | | 68 |
| Limits on a request's scopes with effective_on later than as_of | **184 of 782** | 0 of 10 | |
| Limits on a request's scopes with reported_on later than as_of | **116 of 782** | 0 of 10 | |

- **window_days (secondary reports):** {2: 3, 3: 1660, 4: 6, 5: 6, 6: 10, 7: 502, 8: 6}.
- **ad_limits:**
  - 774 rows set max_spend only, 18 set both max_spend and remaining_capacity, and 0 set capacity only.
  - 21 rows have max_spend = 0.
  - 194 of the 424 (scope, ad) keys have more than one row.
- **What remaining_capacity measures:** the reason text on the 18 rows that set both talks about stock, slots and units, not dollars. Example: ad-limit_01 sets $55 and capacity 12. Whether it is units is therefore an inference from text. **[open]**
- **case_scopes:**
  - 1239 scopes: 468 ineligible, 726 eligible, 45 peer.
  - 29 have max_spend = 0.
  - **80 eligible scopes have max_spend NULL.**
  - scope_id is the primary key, so each scope belongs to at most one case.
  - 78 within-case groups share region, OS and platform but mix eligible and ineligible scopes. This is the "city name alone" trap.

**Key finding:** the 37 samples exercise **none** of the snapshot-change traps and **none** of the limits that take effect after as_of. The scored set has 114 and 184 of them respectively.

---

## C. Reproducing the worked answers

### C1. Rule baseline
The baseline is described in DESIGN.md §6.

| Variant | Exact allocations + unallocated |
|---|---|
| v1: best single ad per scope, cap = min(scope cap, ad cap) | 35 of 37 (misses case_16 and case_26) |
| **v2: the scope cap is a shared pool and an ad limit is a sub-cap inside it; greedy over (ad, scope) pairs** | **37 of 37** |

- The decision-metric rows in `sample_output` were recomputed: **270 of 270** match on primary value, secondary value and status.
- The hand-checked targets all reproduce from the data:
  - **case_01:** ad_12/scope_110 = 55 (ad-limit_01) and ad_13/scope_29 = 110; unallocated 15. ad_13/scope_110 has a rate of 12.0, which fails ≤10. ad_12/scope_29 is pending (secondary-report_04 settles 2026-06-08).
  - **case_02:** ad_05/scope_54 = 77 and ad_04/scope_40 = 77; unallocated 17. ad_01/scope_40 = 62/13 = 4.77.
  - **case_03:** ad_06/scope_76 = 73; unallocated 112. ad_08/scope_115 has a rate of 19.05, and scope_115 has max_spend 0.
  - **case_12:** ad_53/scope_101 = 75 and ad_53/scope_46 = 50; unallocated 0. Net 329/61 = 5.39 versus 343/73 = 4.70. ad_51/scope_46 nets 19·26 − 58 = 436 but has a rate of 17.39, which fails ≤13.

### C2. Rules checked against the sample metrics (0 counterexamples)
| Rule | Rows checked | Counterexamples |
|---|---|---|
| R1 cost_per_outcome = round(spend/outcomes, 2) | 244 | 0 |
| R2 net = outcomes·outcome_value − spend (incentive never present in samples) | 16 | 0 |
| R3 rate = round(num/den·100, 2), pooled over deliveries | 206 | 0 |
| R4 equality passes for both operators | 3 (case_15 ad_65 5.0≤5; case_21 ad_92 10.0≤10; case_25 ad_113 94.0≥94) | 0 |
| R5 a funded (ad, scope) has a confirmed secondary that meets the limit | 59 | 0 |
| Status agreement, sample versus derived | 270 | 0 |

### C3. Structural claims on sample_output
| Claim | Result |
|---|---|
| allocations + unallocated = budget | holds in 37 of 37 |
| each allocation ≤ min(scope cap, effective ad cap) | 0 violations |
| at most one ad per scope | **false in 2 cases:** case_16 (scope_93: ad_69 30 + ad_70 45), case_26 (scope_70: ad_120 25 + ad_117 50) |
| no ineligible or peer scope funded, no peer ad funded | 0 violations |
| no allocation where the secondary is pending | 0 violations |
| integer allocations | 37 of 37 |
| empty allocation (everything unallocated) | case_13, case_34 |

- **JSON key sets seen in the samples:**
  - decision_metrics rows add `spend_usd` and `qualifying_outcomes` (266 of 270 rows).
  - creative_recommendations rows can add `reason` and `source_id`.
  - Proposed comparisons with prices add `estimated_cost_usd`, `available_for_test_usd` and `fits_budget`.
- **Status values used:**
  - primary: confirmed 270
  - secondary: confirmed 206, pending 64
  - comparisons: analyzed 2, proposed 7
- **evidence_refs source_id prefixes:** case, scope, delivery, outcome-report, secondary-report, ad-limit, ab-test, video-segment, ad.

### C4. Which rule the exceptions follow
case_16 and case_26 break "one ad per scope". In both, the best ad is held to an ad-limit below the scope cap: ad-limit_05 is $30 against a $75 scope, and ad-limit_06 is $25 against a $105 scope. The next-best ad that passes the limit fills the remaining scope room. Rule v2 explains both cases.

### C5. Rules applied to the 500 scored requests
| Measure | Count |
|---|---|
| (ad, scope) candidates | 1574 (1107 eligible campaign candidates) |
| Eligible candidates with a pending secondary | 12 |
| Eligible candidates with a pending primary | 31 |
| Eligible candidates with a capacity limit | 17 |
| Requests with no eligible candidate | **0** |
| Requests with an eligible scope whose max_spend is NULL | **73** (0 in the samples) |
| Requests where baseline v2 funds nothing | 17 |
| … because the objective is net_value but outcome_value_usd is blank (the value is only in the question text, e.g. case_36, case_44) | 16 |
| … because no candidate passes once the question adds a second gate (case_429: "spend only if both safety checks pass") | 1 |

The 17-request figure assumes that a NULL scope cap means "no scope cap". If NULL is read as $0 instead, the baseline funds nothing in 31 requests.

---

## D. Creatives and briefs

### D1. Video segments
- 594 segment rows over 270 deliveries. 28 videos were probed.
- Segments ending after the video's length: **0** (250 ms tolerance).
- Gaps or overlaps between consecutive windows: 0.
- Deliveries with more than one segment reported_on date: 0.
- Every segment row belongs to an ad that has a video.

### D3. A/B tests
- 98 comparisons, each with exactly 2 arms. 14 arms pool more than one delivery.
- Assignment method:
  - 174 of the 210 rows say "random".
  - **The other 36 do not.** For those, the result cannot be credited to a single element.
- Comparisons reported after the requesting case's as_of: 0 (96 scored pairs, 2 sample pairs).
- **Question wording:**

| Mentions | Scored | Sample |
|---|---|---|
| test-price wording ("per arm", fee, "$ … test") | 20 | 2 |
| "test" or "experiment" | 200 | 10 |
| video, opening or timestamp | 86 | 3 |
| incentive_cost_usd | 10 | 0 |
| outcome_value_usd | 36 | 2 |

### D2. Briefs (campaign, goal, primary metric, secondary rule from the requests, budget / test allowance, deadline)
No brief states a secondary limit; the limit comes only from the request. No request budget exceeds its brief's total budget. Several campaigns use **two different secondary-metric names or limits** across requests (listed below). The request row is authoritative for each case **[assumption]**.

| Campaign | Brief | Goal (short) | Primary | Secondary rules seen in requests | Budget / test | Deadline |
|---|---|---|---|---|---|---|
| 01 | ikea | kit requests NYC/Chicago | cost per eligible kit request | kit_eligibility_rejection ≤12; kit_request_rejection ≤8 | 600 / 300 | 72h |
| 02 | target | Apple gifts | net fulfilled units | late_gift_fulfillment ≤6 | 650 / 320 | 72h or fulfillment window |
| 03 | starbucks | first app order | cost per first fulfilled order | uninstall ≤10; ≤14 | 580 / 280 | 48h |
| 04 | cadbury | free gift claims | cost per confirmed claim | approved_poster_share ≥85/≥88; gift_claim_rejection ≤11; rejected_area ≤8 | 640 / 320 | 48h, before 20 Dec |
| 05 | postman | guide downloads | cost per confirmed download | failed_guide_delivery ≤8; guide_delivery_failure ≤7; intended_audience_share ≥80/≥84 | 560 / 280 | 72h |
| 06 | att | 4-line switch | cost per 4-line household | number_transfer_failure ≤10; port_completion_failure ≤14 | 700 / 350 | 4 days |
| 07 | dailyobjects | case orders | cost per retained order | compatible_case_return ≤9; eligible_case_return ≤10 | 460 / 230 | 48h |
| 08 | apple | trade-in estimates | cost per estimate | invalid_estimate ≤8; disqualification ≤12 | 780 / 390 | 4 days |
| 09 | samsung | Fold8 switchers | cost per retained order | eligible_fold8_return ≤10; switcher_return ≤8 | 620 / 310 | 3 days |
| 10 | nvidia | AI factory guide | cost per download | delivery_success ≥92; failed_guide_delivery ≤8 | 800 / 400 | 3 days |
| 11 | barnes-and-noble | playsets | net contribution | late_gift_delivery ≤8; playset_return ≤13 | 440 / 220 | 3 days |
| 12 | ramp | demos | cost per attended demo | no_show ≤15/≤20; target_company_share ≥75/≥80 | 770 / 380 | 4 days |
| 13 | fanout | cross-posts | cost per cross-post | two_channel_failure ≤12; success ≥89 | 560 / 280 | 3 days |
| 14 | draftkings | first app open | cost per open | first_session_rejection ≤5; install_rejection ≤5 | 600 / 300 | 2 days |
| 15 | red-bull | multipack | cost per order | multipack_stock_cancel ≤10; stock_cancel ≤8 | 720 / 360 | 3 days |
| 16 | amul | in-store purchase | cost per purchase | invalid_code ≤10; code_rejection ≤12 | 450 / 220 | 2 days |
| 17 | renault | test drives | cost per attended drive | dealer_no_show ≤18 | 810 / 420 | 4 days |
| 18 | amazon | first grocery order | cost per order | substitution ≤10; ≤7 | 640 / 320 | 4 days |
| 19 | flipkart | first app order | cost per order | first_delivery_failure ≤11; first_order_delivery_failure ≤10 | 670 / 330 | 3 days |
| 20 | nike | Air Monarch | cost per retained order | air_monarch_return ≤10; eligible_…_return ≤10 | 540 / 270 | 3 days |
| 21 | puma | first app order | cost per order | uninstall ≤10; ≤8 | 740 / 370 | 4 days |
| 22 | chagee | drink orders | cost per order | pickup_cancellation ≤8; ≤9 | 480 / 240 | 2 days |
| 23 | stripe | test checkouts | cost per checkout | assigned_link_share ≥94/≥95; live_mode_misrouting ≤2; misrouting ≤4 | 620 / 310 | 3 days |
| 24 | lovable | published projects | cost per project | post_publish_failure ≤10; verification ≥94 | 600 / 300 | 3 days |
| 25 | jbl | Soundgear Clips | cost per retained order | eligible_return ≤10; return ≤12 | 570 / 280 | 3 days |
| 26 | bose | Coastal Collection | net contribution | coastal_return ≤7; ≤8 | 690 / 340 | 3 days |
| 27 | hersheys | Creme Bars | cost per retained order | featured_bar_substitution ≤10; ≤9 | 620 / 310 | 4 days |
| 28 | linkedin | sandbox campaigns | cost per publish | sandbox_failure ≤10; verification ≥90 | 510 / 250 | 3 days |
| 29 | cursor | agent-change review | cost per review | exercise_test_failure ≤12; starter_review_failure ≤16 | 660 / 330 | 3 days |
| 30 | github | verified workflows | cost per workflow | correct_org_share ≥82; verification_failure ≤12/≤6 | 530 / 260 | 3 days |

**Objectives per campaign (D2b, scored + sample):**
- campaign_11 and campaign_26 use net_value in all 21 of their requests, which matches their "net contribution" briefs.
- campaign_02 uses max_confirmed_outcomes in 19 requests and net_value in 2.
- Requests that differ from their brief's cost-per primary:
  - campaign_03 (4), campaign_06, 09, 17 and 28 (2 each) use max_confirmed_outcomes.
  - campaign_07, 18, 20, 22 and 27 (2 each) use net_value.
- The request's `objective` governs each case **[assumption]**.

---

## Known-conflict findings (summary)
1. **case_636 / case_637:** these are not the same scope. case_636 uses scope_327 with ad-limit_69 ($90). case_637 uses scope_328 with ad-limit_70 ($120). Both limits are effective and reported on 2026-11-22, which equals both as_of dates. Both worked answers are correct, and each matches its own scope. The ids do not collide with scored ids (scored ids are 36 to 643, and 636/637 are absent from the scored file).
2. **The brief's statement on case_02 is wrong.** The 30 Chicago requests are outcome-report_40, delivery_20, ad_03, in **scope_35**, which is ineligible. **scope_40 is eligible** (max_spend 77) and is funded with ad_04 in the worked answer.
3. Only 8 SQLite files exist, and the problem statement names 8.
4. The two "- Copy.csv" files are local duplicates that are not in the upstream clone.
