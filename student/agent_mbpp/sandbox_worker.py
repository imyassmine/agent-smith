import builtins
import contextlib
import functools
import io
import json
import os
import resource
import socket
import sys
import traceback

CHANNEL = sys.stdout
# sauvegardé avant que l'on redirige stdout pour capturer les prints
RESTRICTED_BUILTINS = {
    "breakpoint",
    "compile",
    "eval",
    "exec",
    "exit",
    "input",
    "quit",
}


class FinalAnswer(BaseException):
    def __init__(self, value: str) -> None:
        self.value = value


def final_answer(value: str) -> None:
    raise FinalAnswer(value)


def send(message: dict) -> None:
    CHANNEL.write(json.dumps(message) + "\n")
    CHANNEL.flush()


def receive() -> dict:
    line = sys.stdin.readline()
    if not line:  # l'agent a fermé le canal : on s'arrête
        raise SystemExit
    return json.loads(line)


def relay(name: str, params: list[str], /, *args, **kwargs):
    """Relay a call to a tool to the agent."""

    arguments = dict(zip(params, args), **kwargs)
    send({"name": name, "arguments": arguments})
    return receive()["result"]

def restricted_import(authorized: list[str], name: str, *args):
    """Import a module only if it is in the authorized list."""

    if not any(
        name == entry
        or (entry.endswith(".*") and name.startswith(entry[:-1]))
        for entry in authorized
    ):
        raise ImportError(
            f"Import of '{name}' is not allowed. "
            f"Authorized imports: {', '.join(authorized)}"
        )
    return builtins.__import__(name, *args)


def restricted_open(allowed: list[str], /, file, *args, **kwargs):
    """Open a file only if it is inside an allowed directory."""
    real = os.path.realpath(file)
    if not any(
        real == directory or real.startswith(directory + os.sep)
        for directory in allowed
    ):
        raise PermissionError(
            f"Access to '{file}' is not allowed. "
            f"Allowed directories: {', '.join(allowed)}"
        )
    return builtins.open(file, *args, **kwargs)


def refuse_network(*args, **kwargs):
    raise PermissionError("Network access is not allowed in the sandbox.")


def main() -> None:
    init = receive()
    for method in ("connect", "connect_ex", "bind", "listen", "sendto"):
        setattr(socket.socket, method, refuse_network)
    namespace = {"__name__": "__main__"}
    for name, params in init["tools"].items():
        namespace[name] = functools.partial(relay, name, params)
    namespace["final_answer"] = final_answer
    authorized = init["config"]["authorized_imports"]
    allowed = init["config"]["allowed_directories"]
    safe_builtins = {
        key: value
        for key, value in vars(builtins).items()
        if key not in RESTRICTED_BUILTINS
    }
    safe_builtins["__import__"] = functools.partial(
        restricted_import, authorized
    )
    safe_builtins["open"] = functools.partial(
        restricted_open, allowed
    )
    namespace["__builtins__"] = safe_builtins
    namespace.update(init["namespace"])
    limit = init["config"]["max_memory_mb"] * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    while True:
        code = receive()["code"]
        buffer = io.StringIO()
        answer = None
        try:
            with contextlib.redirect_stdout(buffer):
                exec(code, namespace)
        except FinalAnswer as f:
            answer = f.value
        except Exception:
            buffer.write(traceback.format_exc())
        send({"output": buffer.getvalue(), "answer": answer})


if __name__ == "__main__":
    main()
