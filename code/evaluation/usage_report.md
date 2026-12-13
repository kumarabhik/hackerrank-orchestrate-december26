# Token usage and cost

## Submitted run (the run that wrote output.csv)

- Run trace folder: `traces/runs/run_20261213T115021Z` (inside code.zip); requests in the run: 500.
- Live model calls in the run: 0. Input tokens: 0. Output tokens: 0.
- Total tokens: 0; average per request: 0.0.
- Estimated cost: $0.0000; per request: $0.000000.
- Rows with template text (no LLM planner text): 489 of 500. The run was made in offline mode (`python -B code/main.py --use-saved-verdicts`): it reads the saved creative-gate verdicts and the packed cached model replies (`traces/llm_cache/`) and makes no call.
- The 11 LLM rows reuse replies of the live runs between 2026-12-13T11:35 and 2026-12-13T11:48: 20 model calls ({'openai/gpt-oss-120b': 20}), input tokens 31705, output tokens 10332, total 42037, average per request 84.1, estimated cost $0.0178 (per request $0.000036).

## All model calls made while building the solution (development)

Pricing source: the `pricing` field (USD per token) of the Groq models endpoint, saved in `docs/checks/groq_models_20261213T053027Z.txt` (Groq models list, fetched 2026-12-13T05:30:30Z (block 3 step 4). Non-secret fields only.). Failed calls (HTTP 429 and others) are counted as calls; they report 0 tokens.

| provider | model | stage | calls | failed | input tokens | output tokens | estimated cost (USD) |
|---|---|---|---|---|---|---|---|
| groq | (models list) | list_models | 3 | 0 | 0 | 0 | cost not estimated |
| groq | openai/gpt-oss-120b | creative_gate | 22 | 0 | 5715 | 4210 | 0.0049 |
| groq | openai/gpt-oss-120b | directive_extract | 26 | 0 | 17778 | 15235 | 0.0167 |
| groq | openai/gpt-oss-120b | model_check_text | 1 | 0 | 81 | 66 | 0.0001 |
| groq | openai/gpt-oss-120b | planner | 119 | 8 | 193282 | 64282 | 0.1094 |
| groq | qwen/qwen3.8-27b | media_caption | 25 | 13 | 13656 | 2027 | 0.0190 |
| groq | qwen/qwen3.8-27b | model_check_vision | 2 | 1 | 1310 | 2 | 0.0011 |

### Per model

| provider | model | calls | input tokens | output tokens | estimated cost (USD) |
|---|---|---|---|---|---|
| groq | (models list) | 3 | 0 | 0 | cost not estimated |
| groq | openai/gpt-oss-120b | 168 | 216856 | 83793 | 0.1311 |
| groq | qwen/qwen3.8-27b | 27 | 14966 | 2029 | 0.0201 |
| total | | 198 | 231822 | 85822 | 0.1511 (models with a price) |

Average per scored request over all development calls: 635.3 tokens, $0.000302.

Nondeterminism: the solver, writer, validator and evaluator are deterministic; model replies are cached by a hash of the full request, so a re-run with the same inputs reuses them and costs nothing.
