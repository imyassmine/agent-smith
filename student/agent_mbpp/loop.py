import os
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv
from pydantic import BaseModel

from .models import SandboxConfig, SolutionOutput, StepMetrics
from .sandbox import Sandbox

load_dotenv()

MAX_RETRIES = 3
MBPP_SERVER = (
    f"{sys.executable} {Path(__file__).parents[1] / 'mcp_tools_mbpp.py'}"
)
SIZE_LIMIT = 1000
SYSTEM_PROMPT = """You solve tasks by writing Python code.
Reply with a short thought, then one code block:
```python
# your code
```
<end_code>
Your code is executed and you receive what it printed as a feedback.
Use print() to see values. Variables persist between steps.
The variable `tests` holds the task's import lines and assert statements.
Write the code in a string `solution`, check with run_tests(solution, tests),
fix it if "success" is false, then call final_answer(solution).
Example:
```python
solution = "def add(a, b):\n\treturn a + b"
print(run_tests(solution, tests))
```
<end_code>
Then, once "success" is true:
```python
final_answer(solution)
```
<end_code>
"""


def load_api_keys(provider_url: str) -> list[str]:
    host = urlparse(provider_url).hostname
    keys = []
    for k, v in os.environ.items():
        provider, found, _ = k.partition("_API_KEY")
        if found and provider.lower() in host:
            keys.append(v)
    if not keys:
        raise ValueError(f"No API key found in the environment for {host}")
    return keys


class LLMResponse(BaseModel):
    input_tokens: int
    output_tokens: int
    request_time_ms: float
    llm_output: str


def generate(
    provider_url: str,
    api_key: str,
    model_name: str,
    messages: list[dict],
    stop_sequences: list[str],
) -> LLMResponse:
    """
    Calls LLM and returns the generated text and its metrics.
    """

    start_time = time.perf_counter()
    response = httpx.request(
        "POST",
        f"{provider_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": model_name,
            "messages": messages,
            "stop": stop_sequences,
            "reasoning_effort": "low",
        },
        timeout=30.0,
    )
    request_time_ms = (time.perf_counter() - start_time) * 1000
    response.raise_for_status()
    data = response.json()
    return LLMResponse(
        input_tokens=data["usage"]["prompt_tokens"],
        output_tokens=data["usage"]["completion_tokens"],
        request_time_ms=request_time_ms,
        llm_output=data["choices"][0]["message"]["content"],
    )


def extract_code(text: str) -> tuple[str, str]:
    """
    Return the first Python code block before <end_code>.
    """

    text = text.split("```python\n", 1)
    if len(text) < 2:
        return "", ""
    feedback = (
        "code block was malformed (closing ``` missing) but was interpreted\n"
        if "```" not in text[1]
        else ""
    )
    return text[1].split("```")[0], feedback


def run_agent(
    provider_url: str,
    model_name: str,
    task: str,
    extra_namespace: dict,
    max_iterations: int,
    task_id: str,
    benchmark: str,
) -> SolutionOutput:
    start = time.perf_counter()
    steps, requests = [], 0
    success, solution, error = False, "", "max_iterations reached"
    try:
        sb = Sandbox(extra_namespace, SandboxConfig(), MBPP_SERVER)
        system_prompt = SYSTEM_PROMPT + "\n" + sb.manual
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": task},
        ]
        keys = load_api_keys(provider_url)
        key_index = 0
        for i in range(1, max_iterations + 1):
            for retry in range(MAX_RETRIES + 1):
                requests += 1
                try:
                    llm_response = generate(
                        provider_url,
                        keys[key_index],
                        model_name,
                        messages,
                        stop_sequences=["<end_code>"],
                    )
                    last_error = None
                    break
                except httpx.HTTPError as e:
                    if (
                        isinstance(e, httpx.HTTPStatusError)
                        and e.response.status_code
                        == httpx.codes.TOO_MANY_REQUESTS
                    ):
                        key_index = (key_index + 1) % len(keys)  # clé suivante
                    last_error = e
            if last_error:
                error = f"LLM call failed after {retry} retries: {last_error}"
                break
            messages.append(
                {"role": "assistant", "content": llm_response.llm_output}
            )
            code, feedback = extract_code(llm_response.llm_output)
            answer = None
            if code == "":
                feedback = (
                    "No valid code block was found in the model’s response."
                )
            else:
                output, answer = sb.execute_safe_code(code)
                feedback += output or "No output, use print() to see values"
            if len(feedback) > SIZE_LIMIT:
                feedback = (
                    feedback[: SIZE_LIMIT // 2]
                    + "\nFeedback was truncated due to size limits\n"
                    + feedback[-SIZE_LIMIT // 2 :]
                )
            steps.append(
                StepMetrics(
                    step=i,
                    input_tokens=llm_response.input_tokens,
                    output_tokens=llm_response.output_tokens,
                    request_time_ms=llm_response.request_time_ms,
                    api_url=provider_url,
                    model_name=model_name,
                    llm_output=llm_response.llm_output,
                    sandbox_input=code,
                    sandbox_output=feedback,
                    retries=retry,
                )
            )
            if answer:
                success, solution, error = True, answer, None
                break
            messages.append(
                {"role": "user", "content": f"'feedback': {feedback}"}
            )
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
    return SolutionOutput(
        task_id=task_id,
        benchmark=benchmark,
        success=success,
        solution=solution,
        iterations=len(steps),
        total_requests=requests,
        total_input_tokens=sum(s.input_tokens for s in steps),
        total_output_tokens=sum(s.output_tokens for s in steps),
        total_time_seconds=time.perf_counter() - start,
        steps=steps,
        system_prompt=system_prompt,
        error=error,
    )
