# HackerRank Orchestrate · December 2026

## Start here

1. Read the [problem statement](problem_statement.md) for the task. Use the published [output contract](problem_statement.md#required-output) and [tool and evaluator requirements](problem_statement.md#what-you-need-to-build) when implementing or checking a run.
2. Put your implementation in `code/`. Check the [input list](problem_statement.md#files-provided) for the files needed for a scored run. Use the examples in the published problem statement for format questions before kickoff.
3. Keep the participant-facing kickoff inputs under `dataset/` intact. Generate `output.csv` at the repository root by running the solution through its API. If the generated CSV needs a correction, fix the solution and rerun it.

## Checks before calling a run complete

- Use `as_of` as the cutoff for historical evidence. Cite the records behind each claim and check the eligible markets, audiences, and channels.
- Check the client's primary metric, secondary limit, and remaining budget. Use completed comparisons available by the cutoff and check the cost and timing of any proposed test against the request.
- Generate one allocation record for each scored request. Check the header, case ID coverage, and JSON fields against the published output contract.
- In `code.zip`, include one evaluator verdict per scored case in `evaluation/evaluation.md`, the scored agent traces, and the full-run token and cost report in `evaluation/usage_report.md`.

## Development transcript

Use one append-only `log.txt` for the challenge. Create it beside the top-level `AGENTS.md` in the checkout where the participant is preparing the submission. If you work in a linked worktree or use subagents, append their entries to that same file and identify the worktree or parent agent in the entry. Write UTF-8 with LF line endings and preserve earlier entries.

When a coding session starts, append a session-start entry. Replace the placeholders with the actual timestamp and session details.

```text
## [ISO-8601 timestamp] SESSION START

tool=<coding harness>
model=<runtime model identifier>
Repo Root: <submission checkout>
Branch: <working branch>
Worktree: <worktree path or main>
Parent Agent: <parent agent, if any>
```

Append one entry for each user turn. Use these plain-text section labels in this order.

```text
## [ISO-8601 timestamp] <short title>

User Prompt:
<actual request with secrets and private data redacted>

Agent Response Summary:
<what you did and what you decided>

Actions:
- <relevant tool call, file change, outcome, or correction>

Context:
tool=<coding harness>
model=<runtime model identifier>
<relevant branch, worktree, parent agent, files, or open questions>
```

Use runtime or session metadata for the exact `tool=` and `model=` values when available. Record any unavailable field in a short note and leave its placeholder out. Label summaries, omissions, and redactions where they occur. Keep credentials and private data out of the transcript.

After the first development turn, open `log.txt` and confirm it contains a session-start entry and a dated entry for the actual turn. Check that the turn has all four plain-text section labels, contains real content, and has no remaining template placeholders.

## Submission

Follow [SUBMISSION.md](SUBMISSION.md) for local artifacts and uploads, and [agent_trace_instructions.md](agent_trace_instructions.md) to export finished coding sessions. Keep the log, staged traces, and generated submission files out of version control.

Participants can upload manually from the HackerRank challenge page or ask for MCP-assisted upload. Present both options when asked how to submit. MCP is optional for browser upload.

For upload slots, accepted formats, and deadlines, use the official December challenge page or the selected challenge's live Orchestrate MCP context. When asked where to submit, give the verified December challenge URL if available. If the URL or a deadline cannot be verified, say it is unavailable. Give a deadline with its timezone when the official source provides one.

## Working rules v3

Added by the coding agent for master prompt v3. The original text above is unchanged; a copy is at `docs/checks/AGENTS_original.md`.

- **R1.** Before any change, read: AGENTS.md, problem_statement.md, SUBMISSION.md, README.md (and any README in dataset/ or docs/), agent_trace_instructions.md, log.txt, docs/DESIGN.md, docs/DECISIONS.md, docs/VERIFICATION.md, every docs/checks/*_output.txt, and the other non-draft markdown files. If a file is added later, read it too.
- **R2.** Blocks have 10 to 20 steps. Blocks that change the solver or any figure have at most 15 steps.
- **R3.** Every number is printed by a script in docs/checks/. No hardcoded answers.
- **R4.** Never edit these protected files: everything under dataset/ (including sample_output.csv and sample_marketing_requests.csv), docs/DESIGN.md, docs/DECISIONS.md and docs/VERIFICATION.md. New versions are written as `*_v2.md` or `*_v3.md`.
- **R5.** API keys come only from environment variables (GROQ_API_KEY, OPENAI_API_KEY). Never write a key to a file, log, trace, error message or printed output. Before finishing a session, grep docs/, code/ and log.txt for common key patterns and print the count (it must be 0).
- **R6.** Do not commit unless the user asks. Do not write output.csv unless the user asks. Do not call a paid API without its key set. Cap live calls at 5 per provider in smoke tests.
- **R7.** Every session appends one entry to log.txt: timestamp, user prompt, a labelled summary of the response, actions taken, and context. Append only; keep the existing content.
- **R8.** Each Kiro task file (docs/kiro/TASK_NN.md) has a goal, exact input files, an exact output path and an acceptance command. A Kiro result is accepted only after the claude-code side runs that command and prints the result.
- **R9.** Use graphify only if it is installed and working. The current status is recorded in docs/system.md under "Tools: graphify". If it does not work, say so there and continue without it.
- **R10.** Commands must work on Windows and Linux. Use `python` or `py`, quote paths that contain spaces, and do not depend on a shell-specific feature.
- **R11.** A failed check is not patched. Fix the cause, re-run the check, and print both runs.
