"""Build the BENCHMARK_REPORT.md tables from the solution.json files.

Usage, from the repository root: python3 benchmark/make_tables.py
Pass/Fail comes from the moulinette (Docker needed). Verdicts are cached in
benchmark/verdicts.json: delete it to validate everything again.
"""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = ROOT / "benchmark"
VERDICTS = BENCHMARK / "verdicts.json"
TOOL_CALL = re.compile(r"read_file|edit_file|search_code|run_tests")


def validate(solution: Path, task_id: str) -> str:
    """Ask the moulinette whether a solution passes."""

    result = subprocess.run(
        [
            "uv",
            "run",
            "moulinette_eval",
            "validate",
            "swebench",
            str(BENCHMARK / "tasks" / f"{task_id}.json"),
            str(solution),
        ],
        cwd=ROOT / "moulinette",
        capture_output=True,
        text=True,
    )
    out = result.stdout
    passed = "Overall:" in out and "PASSED" in out.split("Overall:")[-1]
    return "Pass" if passed else "Fail"


def load_runs() -> list[dict]:
    """Read every solution.json under benchmark/ together with its verdict."""

    verdicts = json.loads(VERDICTS.read_text()) if VERDICTS.exists() else {}
    runs = []
    for path in sorted(BENCHMARK.rglob("solution.json")):
        parts = path.relative_to(BENCHMARK).parts
        key = "/".join(parts)
        data = json.loads(path.read_text())
        if key not in verdicts:
            verdicts[key] = validate(path, data["task_id"])
        data["verdict"] = verdicts[key]
        data["parts"] = parts
        runs.append(data)
    VERDICTS.write_text(json.dumps(verdicts, indent=2))
    return runs


def mean(values: list[float]) -> float:
    return sum(values) / max(len(values), 1)


def table(header: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return "\n".join(lines)


def results_table(runs: list[dict]) -> str:
    rows = [
        [
            run["parts"][0],
            run["task_id"],
            run["verdict"],
            run["iterations"],
            run["total_input_tokens"],
            run["total_output_tokens"],
            round(run["total_time_seconds"]),
        ]
        for run in runs
    ]
    header = [
        "Model",
        "Task",
        "Result",
        "Iterations",
        "Input tokens",
        "Output tokens",
        "Time (s)",
    ]
    return table(header, rows)


def reliability_table(runs: list[dict]) -> str:
    rows = []
    for model in sorted({run["parts"][0] for run in runs}):
        own = [run for run in runs if run["parts"][0] == model]
        steps = [step for run in own for step in run["steps"]]
        requests = sum(run["total_requests"] for run in own)
        failed = requests - sum(run["iterations"] for run in own)
        down = sum(
            str(run["error"]).startswith("LLM call failed") for run in own
        )
        rows.append(
            [
                model,
                next((step["api_url"] for step in steps), "?"),
                len(own),
                round(mean([step["request_time_ms"] for step in steps])),
                requests,
                failed,
                f"{100 * failed / max(requests, 1):.0f}%",
                f"{100 * (len(own) - down) / len(own):.0f}%",
            ]
        )
    header = [
        "Model",
        "Provider",
        "Runs",
        "Avg request (ms)",
        "Requests",
        "Retries",
        "Retry rate",
        "Availability",
    ]
    return table(header, rows)


def ablation_table(runs: list[dict]) -> str:
    rows = []
    for variant in ("before", "after"):
        own = [run for run in runs if run["parts"][1].startswith(variant)]
        passed = sum(run["verdict"] == "Pass" for run in own)
        no_code = [
            sum(step["sandbox_input"] == "" for step in run["steps"])
            for run in own
        ]
        tool_steps = [
            sum(
                bool(TOOL_CALL.search(step["sandbox_input"]))
                for step in run["steps"]
            )
            for run in own
        ]
        rows.append(
            [
                variant,
                f"{passed}/{len(own)}",
                f"{mean([run['iterations'] for run in own]):.1f}",
                round(mean([run["total_input_tokens"] for run in own])),
                round(mean([run["total_output_tokens"] for run in own])),
                f"{mean(no_code):.1f}",
                f"{mean(tool_steps):.1f}",
            ]
        )
    header = [
        "Prompt",
        "Passed",
        "Avg iterations",
        "Avg input tokens",
        "Avg output tokens",
        "Avg steps without code",
        "Avg steps with tool calls",
    ]
    return table(header, rows)


def main() -> None:
    runs = load_runs()
    main_runs = [run for run in runs if run["parts"][0] != "ablation"]
    ablation_runs = [run for run in runs if run["parts"][0] == "ablation"]
    print("## Results\n")
    print(results_table(main_runs))
    print("\n## Provider reliability\n")
    print(reliability_table(main_runs))
    print("\n## Ablation (same model, same task)\n")
    print(ablation_table(ablation_runs))


if __name__ == "__main__":
    main()
