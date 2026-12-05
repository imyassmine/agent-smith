import json
import sys
from subprocess import TimeoutExpired, run

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("mbpp-tools")


@mcp.tool()
def run_tests(code: str, test_list: list[str]) -> str:
    """
    Run candidate Python code against assert statements.
    Returns a JSON string: {"success": bool, "output": str}.
    """

    script = code + "\n" + "\n".join(test_list)
    try:
        completed_process = run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except TimeoutExpired:
        return json.dumps({"success": False, "output": "Timeout after 10s"})
    return json.dumps(
        {
            "success": completed_process.returncode == 0,
            "output": completed_process.stdout + completed_process.stderr,
        }
    )


if __name__ == "__main__":
    mcp.run()  # transport stdio par défaut : le serveur reste à l'écoute
