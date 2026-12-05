import json
import select
import subprocess
import sys
import time
from pathlib import Path

import fire

from .mcp_client import build_manual, call, list_all
from .models import SandboxConfig

WORKER = Path(__file__).parent / "sandbox_worker.py"
TIMEOUT_MESSAGE = "Timeout. The sandbox was restarted: the variables are lost."


class Sandbox:
    def __init__(
        self,
        extra_namespace: dict,
        config: SandboxConfig,
        server: str | None,
    ) -> None:
        self._server = server
        tools, resources, prompts = (
            list_all(server) if server else ([], [], [])
        )
        self.manual = build_manual(tools, resources, prompts)
        functions = {t.name: list(t.inputSchema["properties"]) for t in tools}
        if resources:
            functions["read_resource"] = ["uri"]
        if prompts:
            functions["get_prompt"] = ["name", "arguments"]
        self._init_message = {
            "tools": functions,
            "namespace": extra_namespace,
            "config": config.model_dump(),
        }
        self._timeout = config.max_execution_time_seconds
        self._start()

    def _start(self) -> None:
        self._worker = subprocess.Popen(
            [sys.executable, str(WORKER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            env={},  # le worker n'hérite pas des clés API de l'agent
        )
        self._send(self._init_message)

    def _send(self, message: dict) -> None:
        self._worker.stdin.write(json.dumps(message) + "\n")
        self._worker.stdin.flush()
        # force l'envoi (Python peut garder le texte dans un buffer)

    def execute_safe_code(self, code: str) -> tuple[str, str | None]:
        self._send({"code": code})
        remaining = self._timeout
        while True:
            started = time.perf_counter()
            ready, _, _ = select.select(
                [self._worker.stdout], [], [], max(remaining, 0)
            )  # évite de passer un temps négatif à select.select()
            if not ready:
                self._worker.kill()
                self._worker.wait()
                self._start()
                return TIMEOUT_MESSAGE, None
            message = json.loads(self._worker.stdout.readline())
            remaining -= time.perf_counter() - started
            if "output" in message:
                return message["output"], message["answer"]
            else:
                self._send(
                    {
                        "result": call(
                            self._server,
                            message["name"],
                            message["arguments"],
                        )
                    }
                )


def sandbox(
    template: str | None = None,
    mcp_stdio: str | None = None,
    mcp_server: str | None = None,
) -> None:
    """Interactive sandbox: run the code you type."""
    config = SandboxConfig()
    if template:
        config = SandboxConfig.model_validate_json(Path(template).read_text())
    sb = Sandbox({}, config, mcp_stdio or mcp_server)
    while True:
        try:
            code = input(">>> ")
        except EOFError:
            break
        if code.strip() == "exit":
            break
        output, answer = sb.execute_safe_code(code)
        print(output, end="")
        if answer is not None:
            print(f"final_answer: {answer}")


def main() -> None:
    """Run the Fire CLI."""

    fire.Fire(sandbox)


if __name__ == "__main__":
    main()
