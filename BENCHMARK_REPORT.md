# Benchmark report

This report compares five models from two free-tier providers on three
SWE-bench Verified tasks, and measures the effect of one change to the agent's
system prompt. Every number comes from the `solution.json` files committed
under `benchmark/` (and from the moulinette `validate` logs next to them).
The tables can be regenerated with `python3 benchmark/make_tables.py`.

## 1. Setup

### Models and providers

| Folder | Model | Provider | Base URL |
|---|---|---|---|
| `gpt-oss-120b` | `openai/gpt-oss-120b` | Groq | `https://api.groq.com/openai/v1` |
| `gpt-oss-20b` | `openai/gpt-oss-20b` | Groq | `https://api.groq.com/openai/v1` |
| `qwen3.8-27b` | `qwen/qwen3.8-27b` | Groq | `https://api.groq.com/openai/v1` |
| `nemotron-3-ultra` | `nvidia/nemotron-3-ultra-550b-a55b:free` | OpenRouter | `https://openrouter.ai/api/v1` |
| `ernie-5.5-flash` | `baidu/ernie-5.5-flash-preview:free` | OpenRouter | `https://openrouter.ai/api/v1` |

Only free tiers were used. Models were chosen from the models that were
actually available for free on 2026-12-06: each one was first tested with a
single request (including the `reasoning_effort` parameter the agent sends).
`qwen/qwen3-coder:free` and `openai/gpt-oss-20b:free` were dropped because
OpenRouter no longer served them for free, and `google/gemma-4-31b-it:free`
because its upstream pool returned HTTP 429 on every test.

### Tasks

| Task | Repository | Why |
|---|---|---|
| `sympy__sympy-14711` | sympy | Suggested by the subject; `sum([N.x, 0 * N.x])` raises a `TypeError` in `physics/vector` |
| `sympy__sympy-13480` | sympy | Suggested by the subject; `.subs` on `coth(log(tan(x)))` fails for some integer values |
| `pydata__xarray-4629` | xarray | Suggested by the subject; `merge(combine_attrs='override')` references the first object's attrs instead of copying them. A second repository, so the agent is not only tested on sympy |

These are the simplest tasks of the subject's list, chosen because free-tier
quotas make a large grid impossible (see the provider section). The same
`task.json` files (`benchmark/tasks/`) were given to every model.

### Agent configuration (identical for all models)

- Thought → Code → Observation loop, `max_iterations = 30`
- `stop = ["<end_code>"]`, `reasoning_effort = "low"`
- Up to 3 retries per LLM call; on HTTP 429 the agent waits for the
  `retry-after` header (5 s if absent) and moves to the next API key (only one
  key per provider was configured, so there was no other key to rotate to)
- Feedback to the model truncated at 1000 characters
- SWE-bench limits applied by the moulinette: 30 iterations, 300 000 input
  tokens, 10 000 output tokens, 900 s

### How results were produced

Each cell is **one run** (`benchmark/run_benchmark.sh`). Pass/Fail is the
moulinette's verdict (`Overall: PASSED` in `validate.log`). Iterations, tokens
and time come from the `solution.json` (`total_time_seconds` is the agent's
wall-clock time, without the Docker start-up). Runs are not deterministic, so
a single run per cell shows what is possible, not a probability.

## 2. Results

| Model | Task | Result | Iterations | Input tokens | Output tokens | Time (s) |
|---|---|---|---|---|---|---|
| gpt-oss-120b | sympy__sympy-14711 | Pass | 10 | 17 778 | 1 056 | 119 |
| gpt-oss-120b | sympy__sympy-13480 | Pass | 4 | 4 503 | 291 | 41 |
| gpt-oss-120b | pydata__xarray-4629 | Pass | 8 | 17 204 | 1 069 | 43 |
| qwen3.8-27b | sympy__sympy-14711 | Pass | 12 | 22 399 | 1 865 | 122 |
| qwen3.8-27b | sympy__sympy-13480 | Pass | 4 | 4 605 | 259 | 25 |
| qwen3.8-27b | pydata__xarray-4629 | Pass | 5 | 9 276 | 303 | 37 |
| gpt-oss-20b | sympy__sympy-14711 | Fail | 0 | 0 | 0 | 4 |
| gpt-oss-20b | sympy__sympy-13480 | Fail | 0 | 0 | 0 | 3 |
| gpt-oss-20b | pydata__xarray-4629 | Fail | 0 | 0 | 0 | 4 |
| nemotron-3-ultra | sympy__sympy-14711 | Fail | 30 | 133 862 | 5 513 | 217 |
| nemotron-3-ultra | sympy__sympy-13480 | Fail | 22 | 58 004 | 1 584 | 121 |
| nemotron-3-ultra | pydata__xarray-4629 | Fail | 0 | 0 | 0 | 22 |
| ernie-5.5-flash | sympy__sympy-14711 | Fail | 0 | 0 | 0 | 22 |
| ernie-5.5-flash | sympy__sympy-13480 | Fail | 0 | 0 | 0 | 22 |
| ernie-5.5-flash | pydata__xarray-4629 | Fail | 0 | 0 | 0 | 23 |

Pass rate: **gpt-oss-120b 3/3, qwen3.8-27b 3/3**, gpt-oss-20b 0/3,
nemotron-3-ultra 0/3, ernie-5.5-flash 0/3.

The failures do not all mean the same thing:

- **gpt-oss-20b**: every request was answered with HTTP 400 (4 attempts at the
  first iteration, 0 steps). The response body is not logged by the agent, so
  the root cause was not diagnosed. The model itself was not evaluated.
- **ernie-5.5-flash**: HTTP 429 on the first request of each run (0 steps).
  The model was not evaluated. These runs came right after the nemotron runs
  on the same OpenRouter account, which is consistent with OpenRouter's daily
  limit for free models (50 requests per day without purchased credits, as
  documented by OpenRouter); the exact limit was not measured.
- **nemotron-3-ultra**: the only failing model that actually worked on the
  task. On `sympy-14711` it used all 30 iterations without producing a patch
  (29 of 30 steps called a tool, 133 862 input tokens). On `sympy-13480` it
  made 22 steps and then hit HTTP 429. On `xarray-4629` the first request
  already got HTTP 429.

## 3. Provider reliability

"Retries" counts failed requests (`total_requests - iterations`), including the
requests that ended a run. "Availability" is the share of runs that did not end
with `LLM call failed` (a provider error after all retries).

| Model | Provider | Runs | Avg request time (ms) | Requests | Retries | Retry rate | Availability |
|---|---|---|---|---|---|---|---|
| gpt-oss-120b | Groq | 3 | 996 | 33 | 11 | 33% | 100% |
| qwen3.8-27b | Groq | 3 | 1 842 | 26 | 5 | 19% | 100% |
| gpt-oss-20b | Groq | 3 | n/a | 12 | 12 | 100% | 0% |
| nemotron-3-ultra | OpenRouter | 3 | 4 584 | 60 | 8 | 13% | 33% |
| ernie-5.5-flash | OpenRouter | 3 | n/a | 12 | 12 | 100% | 0% |

(Average request times are computed over the successful requests only, so they
are `n/a` when a model never answered.)

Observations:

- **Groq's free tier is limited by tokens per minute, not by requests.** The
  response headers of `gpt-oss-120b` report `x-ratelimit-limit-tokens: 8000`
  (and 1 000 requests per day). The context of a SWE-bench run grows at each
  step, so a few close requests exceed 8 000 tokens per minute. This explains
  the 33% and 19% retry rates. Waiting for `retry-after` (added after a first
  run failed on four immediate retries) absorbed the Groq 429s of all six
  successful runs. It did not absorb all of them: one run of the ablation
  (old prompt, run 2) still ended on a 429 after three retries.
- **OpenRouter free models were slower and less available**: 4.6 s per request
  for nemotron-3-ultra against 1.0 s and 1.8 s for the Groq models, and two
  OpenRouter models that could not complete a single run.
- A single OpenRouter account shares one daily quota between all its free
  models, so running two OpenRouter models back to back leaves little quota for
  the second one. Spreading the runs over several days would be needed to
  compare these models fairly.

## 4. Intermediate metrics

Measured on the six successful runs by scanning each step's `sandbox_input`
and `sandbox_output`:

- **Exploration efficiency**: step of the first read/search on a file that
  appears in the final patch, and step of the first `edit_file` on it.
- **Submission discipline**: number of steps between the first `run_tests()`
  that exits with code 0 and the `final_answer` step, minus one (0 means that
  the agent submits immediately).

| Model | Task | Patched file | First read | First edit | Tests first pass | `final_answer` | Extra steps |
|---|---|---|---|---|---|---|---|
| gpt-oss-120b | sympy-14711 | `vector.py` | 1 | 2 | 5 | 10 | 4 |
| gpt-oss-120b | sympy-13480 | `hyperbolic.py` | 1 | 2 | 3 | 4 | 0 |
| gpt-oss-120b | xarray-4629 | `merge.py` | 1 | 6 | 7 | 8 | 0 |
| qwen3.8-27b | sympy-14711 | `vector.py` | 1 | 5 | 11 | 12 | 0 |
| qwen3.8-27b | sympy-13480 | `hyperbolic.py` | 1 | 2 | 3 | 4 | 0 |
| qwen3.8-27b | xarray-4629 | `merge.py` | 1 | 2 | 4 | 5 | 0 |

- Both models start by reading the relevant file at step 1 in all six runs,
  and edit it at step 2 in four of six runs.
- qwen3.8-27b submits right after the tests pass in all three runs.
  gpt-oss-120b wastes four steps on `sympy-14711`: after a first passing
  `run_tests()` it kept exploring and made a second edit (the final patch also
  changes `__eq__`) before submitting.
- On `sympy-14711`, the hardest of the three for both models, the first edit
  came late for qwen (step 5) and the tests only passed at step 11.

## 5. Ablation: system prompt

**Change**: the SWE-bench system prompt. The old prompt told the model to use
the tools. The new prompt states that code written in the sandbox does not
modify any file, that `edit_file(...)` must be called, that the patch comes
from `get_patch()` and must never be written by hand, that every answer must
contain a Python code block, and it adds an `edit_file` example.

**Setup**: same model (`openai/gpt-oss-120b`), same task (`sympy__sympy-14711`),
same retry/backoff code; three runs for each prompt.
Files: `benchmark/ablation/before*/` and `benchmark/ablation/after*/`
(`after/` is the same run as the `gpt-oss-120b` cell of section 2).

| Prompt | Run | Outcome | Iterations | Input tokens | Output tokens | Steps without code | Steps with tool calls | Failed requests |
|---|---|---|---|---|---|---|---|---|
| Old | 1 | Fail (`max_iterations`) | 30 | 35 123 | 1 548 | 29 | 0 | 12 |
| Old | 2 | Fail (HTTP 429 at iteration 12) | 11 | 10 159 | 2 312 | 9 | 0 | 7 |
| Old | 3 | Fail (`max_iterations`) | 30 | 34 023 | 2 612 | 29 | 0 | 7 |
| New | 1 | Pass (moulinette) | 10 | 17 778 | 1 056 | 0 | 10 | 10 |
| New | 2 | `final_answer` called with a patch | 11 | 14 170 | 1 013 | 5 | 6 | 2 |
| New | 3 | `final_answer` called with a patch | 8 | 10 000 | 1 053 | 2 | 6 | 0 |

Only run 1 of the new prompt was validated by the moulinette when this report
was written; for runs 2 and 3 the agent called `final_answer(get_patch())`
after its own `run_tests()` (the evaluation script) exited with code 0.

**Result**: with the old prompt the model almost never produced a code block
(29 of 30 steps in two runs, 9 of 11 in the third) and never called a single
tool; it described the fix in prose or wrote a diff by hand, so no patch was
ever produced (0/3). With the new prompt it calls tools in 6 to 10 steps per
run and submits a patch in 3/3 runs, with fewer iterations and fewer input
tokens on average (about 14 000 against 26 000). The failure was a format and
instruction-following problem, not a reasoning one, and a prompt that states
what the sandbox does and does not do fixed it. Three runs per variant is a
small sample, but the two behaviours do not overlap.

## 6. Conclusions

**Selected for the final pipeline: `openai/gpt-oss-120b` on Groq**, with
`qwen/qwen3.8-27b` on Groq as a fallback.

- Both solved the three tasks. Over the three tasks they are close: qwen used
  slightly fewer tokens (36 280 against 39 485 input) and fewer retries
  (19% against 33%) and was more disciplined at submitting; gpt-oss-120b answered
  almost twice as fast per request (996 ms against 1 842 ms).
- The tie is broken by stability: Groq lists `gpt-oss-120b` as a production
  model and `qwen3.8-27b` as a preview model that may be discontinued at short
  notice (Groq models page, December 2026).
- Both models fit well inside the SWE-bench limits (at most 22 399 input and
  1 865 output tokens against 300 000 and 10 000; at most 122 s against 900 s).

**Disregarded**:

- `gpt-oss-20b` (as served by Groq with this agent): HTTP 400 on every request.
  It could not be evaluated, and the cause was not investigated.
- `ernie-5.5-flash-preview:free`: not evaluated (HTTP 429 on all runs), and it
  is a preview model.
- `nemotron-3-ultra-550b-a55b:free`: 0/3, but two of its three runs were cut by
  rate limiting, so this is not a fair measure of the model. On the one run it
  could finish it used 30 iterations and 133 862 input tokens without fixing the
  issue, with 5.9 s per request. It is also the slowest option for an exam
  limited to 900 s.

**Limits of this benchmark**: one run per cell; three tasks; three of the five
models were mostly blocked by provider errors (rate limits, an unexplained 400)
rather than measured; OpenRouter quotas would require several days to compare
its two models properly. The ablation compares prompts on a single task and a
single model. These results show that the pipeline works with
`gpt-oss-120b`; they do not rank the models in general.
