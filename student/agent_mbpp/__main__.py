import sys
from pathlib import Path

import fire

from .loop import run_agent
from .models import MBPPTaskInput

MBPP_SERVER = (
    f"{sys.executable} {Path(__file__).parents[1] / 'mcp_tools_mbpp.py'}"
)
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


def build_task_prompt(task: MBPPTaskInput) -> str:
    parts = [
        f"Task definition: {task.task_definition}",
        f"Function definition: {task.function_definition}",
    ]
    if task.test_imports:
        parts.append("Imports needed by the tests: ")
        parts.extend(task.test_imports)
    parts.append("Tests that must pass: ")
    parts.extend(task.test_list)
    return "\n".join(parts)


def agent_mbpp(
    task_file: str,
    output: str,
    model_name: str,
    provider_url: str,
    max_iterations: int = 10,
) -> None:
    try:
        task = MBPPTaskInput.model_validate_json(Path(task_file).read_text())
    except FileNotFoundError as e:
        print(f"File not found: {e}", file=sys.stderr)
        sys.exit(1)
    solution = run_agent(
        provider_url=provider_url,
        model_name=model_name,
        task=build_task_prompt(task),
        task_id=str(task.task_id),
        benchmark="mbpp",
        max_iterations=max_iterations,
        extra_namespace={"tests": task.test_imports + task.test_list},
        server=MBPP_SERVER,
        system_prompt=SYSTEM_PROMPT,
    )
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(solution.model_dump_json(indent=2))


def main() -> None:
    """Run the Fire CLI."""

    fire.Fire(agent_mbpp)


if __name__ == "__main__":
    main()
