# Remaining plan (Block 5a, 2026-12-13)

Owner of every item: kiro. Sources: `docs/checks/requirements_audit_20261213T063147Z.txt` (59 requirements: done 11, partial 19, not started 27, not verified 2), `docs/checks/format_contract_20261213T063237Z.txt`, `docs/checks/remaining_calls_20261213T063854Z.txt`. Roadmap items G1 to G10 are in `docs/roadmap.md` (P7).

## State at the end of Block 5a

- Allocations, unallocated budget, decision metrics and evidence references match the output contract: header equal to the template, 500 rows, JSON cells are arrays of objects, UTF-8 with LF, validator I1 to I11 with 0 failures on 500 plans, samples 37 of 37, shared caps 18 of 18.
- `creative_recommendations_json` and `comparisons_json` are empty in all 500 draft rows. The worked samples fill each of them in 7 of 37 rows.
- Evaluator (E1 to E9) on the 500-row draft: PASS 101, PENDING 397, WARN 2, FAIL 0. PENDING means a case waits on a stage that has not run yet (S2a, S4, S5 or S6).
- `code/main.py` stops with exit code 3 (E50). No `output.csv` exists.

## Blocks

| Block | Work | Requirements | Live calls (min to max) | Acceptance |
|---|---|---|---|---|
| 5b | E61 and E63: the code finds the sentence for each extracted value; a value is accepted if it is in the question; `case_28` "only if" regression test | P1.5 | 8 | 6 of 6 self-check, both samples match; no loosened check |
| 5c | Creative gate live run (20 requirements, 40 pairs); a pass needs a quote the code can find | R05, R10 | 40 | verdicts printed, keyword passes demoted, samples 37 of 37; D3 final |
| 5d | Planner (S5): one call per case, brief retrieval (G1), comparisons analyzed and proposed with cost and deadline fields (G2), creative recommendations (G3), peer rule (G4); may not change amounts, statuses or values; deterministic fallback after 3 failures; wire `code/main.py` (G8) | R02, R03, R06, R11 to R16, R20, R21, R25, R46, R54, R58, R59 | 37 to 40 | 37 samples planned; validator 0 failures; amounts unchanged |
| 5e | Media (S6, D15): caption each unique image once by sha256; 5 frames per video; cache by hash; checkpoint at the cap | R05, R10, R18, R19 | 84 to 588 | 84 unique files captioned; every sample creative citation resolves |
| 5f | Judge (S7b): checks support for claims only, never numbers; a model other than the planner if one is available; random order. Usage report from `usage.jsonl` with the dated pricing table (G6) | R07, R08, R27, R28, R29 | 37 to 111 | judge results on 37 samples; `usage_report.md` totals equal `usage.jsonl` |
| 5g | `evaluation.md` for 500 cases (G5); judges' README for Windows and Linux with a ten-minute path; `code/requirements.txt`; config template in `code/` (G7); every document checked against the challenge | R26, R32 to R35, R48 | 0 | 500 verdict rows; README commands run from a clean copy |
| 5h | `code.zip`, `chat_transcript.zip`, `agent-trace.zip` (G9, G10); `.env` excluded; key scan 0; packager self-test | R30, R31, R36, R41 to R43, R47, R49 to R51 | 0 | listings printed; `zipfile -t` passes |
| 5i | Final run, checkpointed per case; `output.csv` at the root only after validator 0 failures and evaluator 0 FAIL | R22, R37 to R39, R44, R45 | 1,303 to 3,909 | 500 rows, exact header, validator 0, evaluator FAIL 0 |

Total live calls still needed: 1,509 to 4,696. At the default daily cap of 200 that is 8 to 24 days; a stage that reaches the cap checkpoints and prints its resume command.

## Known unknowns

- Whether the vision model accepts 5 frames in one call is not verified (hence 28 to 420 video calls). This is checked with one call in 5e.
- The export format for the Kiro session trace (R43) is not verified. Block 5h may need one question to the user.
- Peer benchmark rule (R20) and the language check (R12) have no check yet. They are added in 5d with tests.
- The 13 oldest `usage.jsonl` lines have no `status` field. The usage report counts them as calls with status unknown.
