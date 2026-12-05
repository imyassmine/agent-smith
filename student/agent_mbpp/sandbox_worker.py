import contextlib, io, json, sys, traceback, functools

CHANNEL = sys.stdout
# sauvegardé avant que l'on redirige stdout pour capturer les prints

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
    """Transmet l'appel de l'outil à l'agent, qui parle au serveur MCP."""
    arguments = dict(zip(params, args), **kwargs)
    send({"type": "tool_call", "name": name, "arguments": arguments})
    return receive()["result"]


def main() -> None:
    init = receive()
    namespace = {"__name__": "__main__"}
    for name, params in init["tools"].items():
        namespace[name] = functools.partial(relay, name, params)
    namespace["final_answer"] = final_answer
    namespace.update(init["namespace"])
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
