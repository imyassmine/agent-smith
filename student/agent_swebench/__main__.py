import base64
import shlex
from pathlib import Path

import docker
import fire
from agent_mbpp.loop import run_agent
from agent_mbpp.models import SWEBenchTaskInput

MCP_TOOLS = Path(__file__).parents[1] / "mcp_tools_swebench.py"
MCP_PYTHON = "/opt/miniconda3/bin/python"
MCP_TOOLS_PATH = "/tmp/agent/mcp_tools_swebench.py"
EVAL_SCRIPT_PATH = "/testbed/eval.sh"
SYSTEM_PROMPT = """You fix issues in a repository located at /testbed.
Reply with a short thought, then one python code block, ending with
<end_code>:
```python
# your code
```
<end_code>
Your code runs in a sandbox and can only call the tools described below.
Writing a function or a diff in your code does NOT change any file.
To modify a file you must call edit_file(filepath, old_str, new_str).
Never write a diff or a patch yourself: the patch comes from get_patch().
Use print() to see the output of a tool. Variables persist between steps.
Imports and subprocesses are blocked: use only the listed tools.
Read small line ranges (about 40 lines) so feedback is not truncated.
read_file prints "N: " before each line: do not put these in old_str.
Always answer with a python code block, never with prose only.
Workflow: explore with search_code and read_file, edit with edit_file,
check with run_tests(), then call final_answer(get_patch()).
Example:
```python
print(read_file("/testbed/path/to/file.py", 1, 40))
```
<end_code>
Then edit:
```python
print(edit_file("/testbed/path/to/file.py", "old text", "new text"))
```
<end_code>
Once run_tests() passes:
```python
final_answer(get_patch())
```
<end_code>
"""


def build_task_prompt(task: SWEBenchTaskInput) -> str:
    parts = [f"Repository: {task.repo}", task.problem_statement]
    if task.hints_text:
        parts.append(f"Hints:\n{task.hints_text}")
    return "\n\n".join(parts)


def _start_container(image: str) -> docker.models.containers.Container:
    client = docker.from_env()
    try:
        client.images.get(image)
    except docker.errors.ImageNotFound:
        client.images.pull(image)
    return client.containers.run(
        image, command="tail -f /dev/null", detach=True
    )


def _write(container, path: str, content: str) -> None:
    encoded = base64.b64encode(content.encode()).decode()
    parent = shlex.quote(str(Path(path).parent))
    command = (
        f"mkdir -p {parent} && "
        f"printf %s {encoded} | base64 -d > {shlex.quote(path)}"
    )
    container.exec_run(["bash", "-c", command])


def _install_mcp(container) -> None:
    if container.exec_run([MCP_PYTHON, "-c", "import mcp"]).exit_code:
        container.exec_run(
            [MCP_PYTHON, "-m", "pip", "install", "--quiet", "mcp<2"]
        )


def agent_swebench(
    task_file: str,
    output: str,
    model_name: str,
    provider_url: str,
    max_iterations: int = 30,
) -> None:
    task = SWEBenchTaskInput.model_validate_json(Path(task_file).read_text())
    container = _start_container(task.docker_image)
    try:
        _write(container, MCP_TOOLS_PATH, MCP_TOOLS.read_text())
        _write(container, EVAL_SCRIPT_PATH, task.eval_script)
        _install_mcp(container)
        server = (
            f"docker exec -i -e TESTBED_PATH=/testbed {container.id} "
            f"{MCP_PYTHON} {MCP_TOOLS_PATH}"
        )
        solution = run_agent(
            provider_url=provider_url,
            model_name=model_name,
            task=build_task_prompt(task),
            extra_namespace={},
            max_iterations=max_iterations,
            task_id=task.instance_id,
            benchmark="swebench",
            server=server,
            system_prompt=SYSTEM_PROMPT,
        )
    finally:
        container.remove(force=True)
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(solution.model_dump_json(indent=2))


def main() -> None:
    """Run the Fire CLI."""
    fire.Fire(agent_swebench)


if __name__ == "__main__":
    main()
