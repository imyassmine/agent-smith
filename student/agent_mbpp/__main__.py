import sys
from pathlib import Path

import fire

from .loop import run_agent
from .models import MBPPTaskInput


def build_task_prompt(task: MBPPTaskInput) -> str:
    parts = [
        f"Task definition: {task.task_definition}",
        f"Function definition: {task.function_definition}",
    ]
    parts.append("Imports needed by the tests: ")
    parts.extend(task.test_imports)
    parts.append("Tests that must pass: ")
    parts.extend(task.test_list)
    parts.append(
        "Check your solution with run_tests(solution, tests) "
        "before calling final_answer."
    )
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
    )
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(solution.model_dump_json(indent=2))


def main() -> None:
    """Run the Fire CLI."""
    fire.Fire(agent_mbpp)


if __name__ == "__main__":
    main()
