*This activity has been created as part of the 42 curriculum by yassabda.*

# Agent Smith

A code agent that solves programming tasks on its own: it reasons, writes
Python, runs it in a sandbox, reads the result and iterates until it can
submit an answer. It is evaluated on two benchmarks, **MBPP** (small Python
problems) and **SWE-bench Verified** (real bugs in real repositories).

## Description

Instead of asking the model for JSON tool calls, the agent lets it write
**executable Python code** that calls the tools as ordinary functions:

```python
print(search_code("validate_email"))
print(read_file("/testbed/models.py", 1, 40))
```

The agent follows a **Thought → Code → Observation** loop: the model answers
with a short thought and one code block, the code runs in a restricted
sandbox, and what it printed is sent back as the next observation. Variables
persist between steps, so the model can use loops, conditions and
intermediate results. The task ends when the code calls `final_answer(...)`
(the Python solution for MBPP, a git patch for SWE-bench).

The project contains:

- an **agent loop** written from scratch (no agent framework), with
  multi-provider LLM calls, retries, key handling and usage tracking;
- a **sandbox** built only on the Python standard library: import allowlist,
  directory allowlist, no network, execution timeout, memory limit,
  restricted builtins;
- a generic **MCP client**: the sandbox discovers the tools of any MCP server
  and exposes them as Python functions;
- two **MCP servers** written for the project: `run_tests` for MBPP and nine
  tools for SWE-bench (files, code search, tests, patch, shell);
- a **benchmark** of five free models on three SWE-bench tasks, with an
  ablation study on the system prompt (see [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md)).

## Instructions

### Requirements

- Python 3.10 and [uv](https://docs.astral.sh/uv/)
- Docker (SWE-bench runs inside the task's container)
- Free API keys for the LLM providers you want to use (for example Groq and
  OpenRouter)

### Installation

```bash
uv sync
cp .env.example .env     # then fill in your keys
cd moulinette && uv sync && cd ..
```

`.env` holds one key per provider, named `<PROVIDER>_API_KEY`:

```
GROQ_API_KEY=...
OPENROUTER_API_KEY=...
```

The agent chooses the key from the provider URL: a variable is used when its
prefix (`GROQ`, `OPENROUTER`, ...) appears in the host name of
`--provider-url`. Keys are never written in the code.

### Interactive sandbox

```bash
cd student
uv run sandbox                                   # plain REPL
uv run sandbox sandbox_template.json             # custom configuration
uv run sandbox --mcp-stdio "python mcp_tools_mbpp.py" sandbox_template.json
uv run sandbox --mcp-server <URL>                # MCP server over HTTP
```

Type Python at the `>>>` prompt; `exit` or Ctrl+D quits. The MCP tools and
`final_answer` are available in the namespace.

### MBPP agent

```bash
cd moulinette
uv run moulinette_eval dump mbpp --output ../cache/mbpp_task.json
cd ../student
uv run python -m agent_mbpp --task-file ../cache/mbpp_task.json \
  --output ../cache/mbpp_solution.json \
  --model-name "openai/gpt-oss-120b" \
  --provider-url "https://api.groq.com/openai/v1"
cd ../moulinette
uv run moulinette_eval validate mbpp ../cache/mbpp_task.json ../cache/mbpp_solution.json
```

### SWE-bench agent

```bash
cd moulinette
uv run moulinette_eval dump swebench --task-id sympy__sympy-14711 \
  --output ../cache/swebench_task.json
cd ../student
uv run python -m agent_swebench --task-file ../cache/swebench_task.json \
  --output ../cache/swebench_solution.json \
  --model-name "openai/gpt-oss-120b" \
  --provider-url "https://api.groq.com/openai/v1"
cd ../moulinette
uv run moulinette_eval validate swebench ../cache/swebench_task.json ../cache/swebench_solution.json
```

`--max_iterations` (default 10 for MBPP, 30 for SWE-bench) is a parameter of
both agents. The result is a `solution.json` that follows the
`SolutionOutput` model (task, success, solution, iterations, tokens, time,
system prompt and one `StepMetrics` entry per step).

### Benchmark scripts

```bash
./benchmark/run_benchmark.sh groq        # run the missing (model, task) cells
python3 benchmark/make_tables.py         # build the tables of the report
```

## Project structure

```
student/
├── agent_mbpp/
│   ├── __main__.py        MBPP CLI and system prompt
│   ├── loop.py            agent loop, LLM calls, retries, code extraction
│   ├── sandbox.py         sandbox manager and interactive REPL (`uv run sandbox`)
│   ├── sandbox_worker.py  the isolated process that runs the model's code
│   ├── mcp_client.py      generic MCP client (stdio and HTTP), manual builder
│   └── models.py          Pydantic models (config, tasks, outputs)
├── agent_swebench/
│   └── __main__.py        SWE-bench CLI, Docker lifecycle, system prompt
├── mcp_tools_mbpp.py      MCP server for MBPP
├── mcp_tools_swebench.py  MCP server for SWE-bench
└── sandbox_template.json  sandbox configuration
benchmark/                 tasks, solution.json of every run, scripts
BENCHMARK_REPORT.md        benchmark and ablation report
```

## System architecture

```mermaid
flowchart LR
    CLI["agent CLI<br/>(MBPP / SWE-bench)"] --> Loop["Agent loop<br/>loop.py"]
    Loop -- "chat/completions (HTTP)" --> LLM["LLM provider<br/>Groq, OpenRouter, ..."]
    Loop -- "code" --> Manager["Sandbox manager<br/>sandbox.py"]
    Manager -- "JSON lines<br/>stdin / stdout" --> Worker["Sandbox worker<br/>(separate process)"]
    Worker -- "tool call" --> Manager
    Manager --> Client["MCP client<br/>mcp_client.py"]
    Client -- "stdio or HTTP" --> Server["MCP server<br/>mcp_tools_*.py"]
```

- The **agent loop** only talks to the LLM and to the sandbox **manager**.
- The model's code never runs in the agent's process: the manager sends it to
  a **worker process** started with an empty environment (so it cannot read
  the API keys) and waits for its output.
- When the model calls a tool, the worker does not execute anything itself:
  it sends a request to the manager, which forwards it to the **MCP client**
  and returns the result. Tools therefore run **outside** the sandbox
  restrictions, as the subject requires.
- For SWE-bench the sandbox runs on the host and the MCP server runs **inside
  the task's Docker container**, reached with `docker exec -i`.
  `agent_swebench` starts the container, copies the MCP server and the
  evaluation script into it, and removes the container when the run ends.

## Agent loop

`run_agent` in `loop.py`, for up to `max_iterations` iterations:

1. Send the conversation (system prompt + task + previous steps) to
   `{provider_url}/chat/completions`, with `stop=["<end_code>"]` so that the
   model stops after its code block instead of inventing the observation, and
   `reasoning_effort="low"` to keep reasoning tokens inside the token limits.
2. Extract the first ` ```python ` block of the answer (`extract_code`).
3. Run it in the sandbox and build the feedback.
4. Record a `StepMetrics` (tokens, request time, retries, raw LLM output,
   code sent to the sandbox, sandbox output) and send the feedback back as
   the next user message.
5. Stop as soon as the code called `final_answer`.

The model is never left guessing about what happened. The feedback explains:

| Situation | Message sent to the model |
|---|---|
| No code block in the answer | `No valid code block was found in the model's response.` |
| Closing fence missing | `` code block was malformed (closing ``` missing) but was interpreted `` |
| Code printed nothing | `No output, use print() to see values` |
| Timeout | `Timeout. The sandbox was restarted: the variables are lost.` |
| Feedback over 1000 characters | first and last 500 characters, with `Feedback was truncated due to size limits` |
| Exception in the code | the traceback |

**LLM calls**: each call is retried up to 3 times. On HTTP 429 the agent waits
for the `retry-after` header of the response (5 s when absent) and moves to
the next key of the provider. When the call still fails, the run ends with
`success=false` and the error in `solution.json` instead of crashing.

**System prompt**: the SWE-bench prompt states the response format, that code
alone never modifies a file (`edit_file` must be called), that the patch comes
from `get_patch()`, a workflow and one example per tool kind. The sandbox
manual (generated from the MCP server) is appended to it. The full prompt is
stored in every `solution.json`. Its effect is measured in the ablation of the
benchmark report.

## Sandbox design

The model's code runs in a **separate process** (`sandbox_worker.py`), started
by the manager. This choice makes the timeout simple and robust (the process
can be killed) and keeps the agent's memory and secrets out of reach.

| Constraint | Implementation |
|---|---|
| Imports | `__import__` is replaced: only modules in `authorized_imports` are allowed; `module.*` also allows submodules |
| Filesystem | `open` is replaced: the real path (`realpath`, so `..` and symlinks are resolved) must be inside `allowed_directories` |
| Network | the `connect`, `connect_ex`, `bind`, `listen` and `sendto` methods of `socket.socket` raise `PermissionError` |
| Timeout | the manager waits at most `max_execution_time_seconds` for the answer, then kills the worker and starts a new one (variables are lost, and the model is told) |
| Memory | `resource.setrlimit(RLIMIT_AS)` with `max_memory_mb` |
| Builtins | `eval`, `exec`, `compile`, `input`, `breakpoint`, `exit` and `quit` are removed |
| Secrets | the worker process starts with an empty environment |

All limits are in the Pydantic model `SandboxConfig`, loaded from a JSON file
(`student/sandbox_template.json`: 30 s, 512 MB, `/testbed` and `/tmp/agent`).

`final_answer` is injected by the sandbox and is not an MCP tool. It raises an
exception derived from `BaseException`, so it cannot be swallowed by an
`except Exception` in the model's code. `KeyboardInterrupt` and `SystemExit`
are not caught either.

The MCP tools are exposed as Python functions: for each tool of the connected
server the worker builds a function that sends the call to the manager. If
the server has resources or prompts, `read_resource(uri)` and
`get_prompt(name, arguments)` are added. The **manual** given to the model is
generated from the server's tool schemas (name, parameters with their types,
description), so connecting another server changes the manual automatically.

This sandbox only uses the standard library, as required. It restricts a
cooperative LLM, but it is not a security boundary against a determined
attacker.

## Tool implementation

**MBPP** (`mcp_tools_mbpp.py`): `run_tests(code, test_list)` runs the
candidate followed by the assertions in a new Python process (10 s timeout)
and returns `{"success": bool, "output": str}`.

**SWE-bench** (`mcp_tools_swebench.py`): the server finds the repository with
the `TESTBED_PATH` environment variable and maps `/testbed/...` paths to it.

| Tool | Behaviour |
|---|---|
| `read_file(filepath, start_line, end_line)` | lines in the `N: content` format |
| `edit_file(filepath, old_str, new_str)` | replaces the first exact occurrence; returns an error text if `old_str` is not found |
| `list_files(directory, pattern)` | files matching a glob, recursively |
| `search_code(pattern, file_pattern)` | regex search, output `/path/file.py:LINE content` |
| `search_function_or_class_definition_in_code(name)` | finds `def name` / `class name` |
| `find_references(name, filepath, line)` | whole-word uses of a symbol, without its definition line |
| `run_tests()` | runs the task's `eval.sh`, returns the text between the test markers and the exit code |
| `get_patch()` | `git -c core.fileMode=false diff` |
| `run_command(command, workdir)` | `bash -c`, returns exit code, stdout and stderr |

The tools work without the agent loop (they are plain MCP tools). The shell
commands (`run_tests`, `run_command`, `git`) have a 600 s timeout. The SWE-bench agent starts the task's image,
installs the `mcp` package in the container's Python if needed, and removes
the container in a `finally` block.

## Benchmark results and analysis

Five free models (two on Groq, one on OpenRouter, two on NVIDIA) on three
SWE-bench tasks,
one run per cell. Full tables, provider reliability, intermediate metrics and
the ablation are in [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md).

| Model | Provider | Solved (of 3) |
|---|---|---|
| `openai/gpt-oss-120b` | Groq | 3 |
| `qwen/qwen3.8-27b` | Groq | 3 |
| `nvidia/nemotron-3.5-lightning-30b-a3b` | NVIDIA | 2 |
| `nvidia/nemotron-3.5-bolt-e4b` | NVIDIA | 2 |
| `nvidia/nemotron-3-ultra-550b-a55b:free` | OpenRouter | 1 (one other run cut by HTTP 429) |

Four other models were tried and could not be run by the agent
(`gpt-oss-20b`, `ernie-5.5-flash`, `laguna-xs-2.1`, `minimax-m3.1-flash`);
the report explains why.

- The two models that solve all three tasks use at most 22 399 input tokens, 1 865 output tokens
  and 122 s per task, far below the limits (300 000, 10 000, 900 s).
- Groq's free tier is limited to 8 000 tokens per minute, which made 19% to
  33% of the requests of the successful runs hit a 429; waiting for
  `retry-after` absorbed them.
- **Ablation**: with the first system prompt the model answered in prose and
  never called a tool (0/3 runs produced a patch); the prompt that states what
  the sandbox does and does not do made it call tools in every run and submit
  a patch in 3/3 runs.
- Final choice: `openai/gpt-oss-120b` on Groq, with `qwen/qwen3.8-27b` as a
  fallback.

## Known limitations

- Code is extracted only from ` ```python ` blocks. XML, Hermes-style JSON and
  ReAct tool-call formats are not converted.
- `edit_file` does not check the syntax or the style of the file after an edit.
- A model that answers with a native function call instead of a Python block
  is not supported: on Groq, `gpt-oss-20b` is rejected with HTTP 400
  (`tool_use_failed`) and the rejected call is not converted into Python.
- Each tool call opens a new MCP session (a new server process), which is
  simple but adds latency.
- The provider is chosen by URL and there is no automatic fallback to another
  provider. The key handling reads one key per provider.
- If a SWE-bench run is killed by the 900 s timeout (`SIGTERM`), the Docker
  container is not removed by the agent.
- The benchmark covers SWE-bench; MBPP uses the same loop and sandbox but has
  no benchmark of its own in this repository.
- Free tiers change quickly: the models and limits described here are those of
  6 December 2026.

## Resources

**Papers and documentation**

- Austin et al., *Program Synthesis with Large Language Models* (MBPP), 2021 -
  <https://arxiv.org/abs/2108.07732>
- Jimenez et al., *SWE-bench: Can Language Models Resolve Real-World GitHub
  Issues?*, 2023 - <https://arxiv.org/abs/2310.06770>
- Yao et al., *ReAct: Synergizing Reasoning and Acting in Language Models*,
  2022 - <https://arxiv.org/abs/2210.03629>
- Wang et al., *Executable Code Actions Elicit Better LLM Agents* (CodeAct),
  2024 - <https://arxiv.org/abs/2402.01030>
- Model Context Protocol - <https://modelcontextprotocol.io> and the Python SDK
  <https://github.com/modelcontextprotocol/python-sdk>
- uv - <https://docs.astral.sh/uv/>
- Pydantic - <https://docs.pydantic.dev>
- Docker SDK for Python - <https://docker-py.readthedocs.io>
- Groq API - <https://console.groq.com/docs> and OpenRouter API -
  <https://openrouter.ai/docs>

**How AI was used**

Claude (Anthropic) was used as a tutor and assistant:

- *Learning and design*: explanations of code agents, MCP, and the options for
  isolating the sandbox (same process or separate process); discussion of
  design choices.
- *Debugging and analysis*: reading failed runs (`solution.json` traces, rate
  limit headers) to find the cause of failures.
- *Prompt and retry handling*: suggestions for the SWE-bench system prompt and
  for the handling of HTTP 429, which were applied and then measured (see the
  ablation in the benchmark report).
- *Benchmark tooling and documentation*: `benchmark/run_benchmark.sh` and
  `benchmark/make_tables.py` were drafted with Claude, and this README and
  `BENCHMARK_REPORT.md` were drafted with Claude from the repository files and
  the real benchmark data.

The sandbox, the agent loop, the MCP client and the MCP tools were developed
by the author, with Claude used for explanations and review. Every result in
the benchmark report comes from a real execution (the `solution.json` files
are in the repository).
