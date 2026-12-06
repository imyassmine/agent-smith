import os
import re
import subprocess
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("swebench-tools")
ROOT = Path(os.environ["TESTBED_PATH"]).resolve()
TIMEOUT_SECONDS = 600


def _path(filepath: str) -> Path:
    """Resolve a path relative to the repository root."""
    path = Path(filepath)
    if not path.is_absolute():
        return ROOT / path
    testbed = Path("/testbed")
    if path == testbed or testbed in path.parents:
        return ROOT / path.relative_to(testbed)
    return path


def _run(command: list[str], workdir: Path | None = None):
    return subprocess.run(
        command,
        cwd=workdir or ROOT,
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )


def _search_code(pattern: str, file_pattern: str = "*.py") -> str:
    regex = re.compile(pattern)
    matches = []
    for path in sorted(ROOT.rglob(file_pattern)):
        if not path.is_file():
            continue
        for number, line in enumerate(
            path.read_text(errors="ignore").splitlines(), 1
        ):
            if regex.search(line):
                matches.append(f"{path}:{number} {line}")
    return "\n".join(matches)


@mcp.tool()
def read_file(filepath: str, start_line: int, end_line: int) -> str:
    """Read a file with line numbers (1-indexed)."""
    lines = _path(filepath).read_text().splitlines()
    end = min(end_line, len(lines))
    return "\n".join(
        f"{number}: {lines[number - 1]}"
        for number in range(start_line, end + 1)
    )


@mcp.tool()
def edit_file(filepath: str, old_str: str, new_str: str) -> str:
    """Replace the first exact occurrence of old_str in a file."""
    path = _path(filepath)
    content = path.read_text()
    if old_str not in content:
        return f"Error: {old_str!r} not found in {path}"
    path.write_text(content.replace(old_str, new_str, 1))
    return f"Edited {path}"


@mcp.tool()
def list_files(directory: str, pattern: str = "*") -> str:
    """List files under a directory matching a glob pattern."""
    base = _path(directory)
    return "\n".join(
        str(path) for path in sorted(base.rglob(pattern)) if path.is_file()
    )


@mcp.tool()
def search_code(pattern: str, file_pattern: str = "*.py") -> str:
    """Search a regex in files matching file_pattern."""
    return _search_code(pattern, file_pattern)


@mcp.tool()
def search_function_or_class_definition_in_code(name: str) -> str:
    """Find a function or class definition by name."""
    return _search_code(rf"^\s*(async\s+)?(def|class)\s+{re.escape(name)}\b")


@mcp.tool()
def find_references(name: str, filepath: str, line: int) -> str:
    """Find all uses of a symbol, excluding its definition line."""
    definition = f"{_path(filepath)}:{line} "
    return "\n".join(
        match
        for match in _search_code(rf"\b{re.escape(name)}\b").splitlines()
        if not match.startswith(definition)
    )


@mcp.tool()
def run_tests() -> str:
    """Run the evaluation script in the repository root."""
    result = subprocess.run(
        ["bash", str(ROOT / "eval.sh")],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=TIMEOUT_SECONDS,
    )
    output = result.stdout
    start = ">>>>> Start Test Output"
    end = ">>>>> End Test Output"
    if start in output and end in output:
        output = output.split(start, 1)[1].split(end, 1)[0].strip()
    return f"{output}\nexit_code: {result.returncode}"


@mcp.tool()
def get_patch() -> str:
    """Return the unified git diff of the repository."""
    return _run(["git", "-c", "core.fileMode=false", "diff"]).stdout


@mcp.tool()
def run_command(command: str, workdir: str = "") -> str:
    """Run a shell command in a directory and return its output."""
    result = _run(["bash", "-c", command], _path(workdir) if workdir else ROOT)
    return (
        f"exit_code: {result.returncode}\n"
        f"stdout:\n{result.stdout}\n"
        f"stderr:\n{result.stderr}"
    )


if __name__ == "__main__":
    mcp.run()
