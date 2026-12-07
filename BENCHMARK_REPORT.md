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

Each cell is **one run** (`benchmark/run_benchmark.sh`). The Groq runs were made
on 2026-12-06. The OpenRouter runs were redone on 2026-12-07, after the daily
quota had reset: the first OpenRouter attempts of 2026-12-06 ended on HTTP 429
and were replaced. Pass/Fail is the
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
| nemotron-3-ultra | sympy__sympy-13480 | Pass | 13 | 27 910 | 787 | 88 |
| nemotron-3-ultra | sympy__sympy-14711 | Fail | 30 | 134 308 | 3 397 | 163 |
| nemotron-3-ultra | pydata__xarray-4629 | Fail | 13 | 41 650 | 1 868 | 99 |
| ernie-5.5-flash | sympy__sympy-14711 | Fail | 0 | 0 | 0 | 2 |
| ernie-5.5-flash | sympy__sympy-13480 | Fail | 0 | 0 | 0 | 2 |
| ernie-5.5-flash | pydata__xarray-4629 | Fail | 0 | 0 | 0 | 2 |

Pass rate: **gpt-oss-120b 3/3, qwen3.8-27b 3/3**, nemotron-3-ultra 1/3,
gpt-oss-20b 0/3 and ernie-5.5-flash 0/3.

The failures do not all mean the same thing:

- **gpt-oss-20b**: every request was answered with HTTP 400 (4 attempts at the
  first iteration, 0 steps). Replaying one request with the agent's system
  prompt showed the cause: Groq returns `tool_use_failed` ("Tool choice is
  none, but model called a tool") because the model answers with a native
  function call (`{"name": "run_tests", ...}`) instead of a Python block, and
  the request declares no tools. The agent never receives the text, so the
  model could not be evaluated with this pipeline.
- **ernie-5.5-flash**: HTTP 404 on the first request of each run (0 steps), on
  2026-12-07. The model was not evaluated: it answered a test request on
  2026-12-06 but returned 404 the next morning, which shows how quickly the
  free offer changes. The response body is not logged, so the
  exact reason is not recorded.
- **nemotron-3-ultra**: the only OpenRouter model that worked on the tasks. It
  solved `sympy-13480` (13 iterations). On `sympy-14711` it used all 30
  iterations without producing a patch (28 of 30 steps called a tool,
  134 308 input tokens). On `xarray-4629` it made 13 steps and then got HTTP
  429, so that run was cut by the provider, not by the model.

## 3. Provider reliability

"Retries" counts failed requests (`total_requests - iterations`), including the
requests that ended a run. "Availability" is the share of runs that did not end
with `LLM call failed` (a provider error after all retries).

| Model | Provider | Runs | Avg request time (ms) | Requests | Retries | Retry rate | Availability |
|---|---|---|---|---|---|---|---|
| gpt-oss-120b | Groq | 3 | 996 | 33 | 11 | 33% | 100% |
| qwen3.8-27b | Groq | 3 | 1 842 | 26 | 5 | 19% | 100% |
| gpt-oss-20b | Groq | 3 | n/a | 12 | 12 | 100% | 0% |
| nemotron-3-ultra | OpenRouter | 3 | 3 636 | 60 | 4 | 7% | 67% |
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
- **OpenRouter free models were slower and less available**: 3.6 s per request
  for nemotron-3-ultra against 1.0 s and 1.8 s for the Groq models; one run of
  three was cut by a 429, and the second OpenRouter model returned 404 on every
  run.
- OpenRouter's free models share a daily quota. The API reported
  `X-RateLimit-Limit: 50` and `X-RateLimit-Remaining: 0` after the runs of
  2026-12-07, with a reset at 2026-12-08 00:00 UTC. The nemotron runs of that
  day got 56 successful requests before the first 429, so the exact accounting
  was not investigated. Spreading the runs over several days would be needed
  to compare these models fairly.

## 4. Intermediate metrics

Measured on the seven successful runs by scanning each step's `sandbox_input`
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
| nemotron-3-ultra | sympy-13480 | `hyperbolic.py` | 1 | 2 | 6 | 13 | 6 |

- The three models read the relevant file at step 1 in all seven runs, and
  edit it at step 2 in five of seven.
- qwen3.8-27b submits right after the tests pass in all three runs.
  gpt-oss-120b wastes four steps on `sympy-14711`: after a first passing
  `run_tests()` it kept exploring and made a second edit (the final patch also
  changes `__eq__`) before submitting. nemotron-3-ultra, on its only success,
  waited six more steps after its first passing `run_tests()`.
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

**Could not be evaluated**:

- `gpt-oss-20b` (as served by Groq with this agent): HTTP 400 `tool_use_failed`
  on every request, because the model emits native tool calls that Groq
  rejects. Supporting it would require converting the rejected call into a
  Python call, which the agent does not do.
- `ernie-5.5-flash-preview:free`: not evaluated (HTTP 404 on 2026-12-07), and
  it is a preview model.

**Not selected**: `nvidia/nemotron-3-ultra-550b-a55b:free` solved 1 of 3 tasks
(`sympy-13480`), and one of its other two runs was cut by a 429. It is slower
(3.6 s per request against 1.0 s for gpt-oss-120b), it needed 13 iterations
and 27 910 input tokens on the task that the Groq models solved in 4 iterations
and about 4 500, and its free quota is small. It remains a possible second
provider, not a first choice.

**Limits of this benchmark**: one run per cell; three tasks; two of the five
models (gpt-oss-20b with HTTP 400 `tool_use_failed`, ernie-5.5-flash with HTTP 404)
could not be evaluated at all, and one run of a third was cut by a rate limit,
so only three models are really compared; OpenRouter's daily quota would
require several days to compare its models properly. The ablation compares
prompts on a single task and a single model. These results show that the pipeline works with
`gpt-oss-120b`; they do not rank the models in general.
