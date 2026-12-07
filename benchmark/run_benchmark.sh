#!/bin/bash
# Run every (model, task) cell of the benchmark that has no solution.json yet.
#
# Usage, from anywhere:
#   ./benchmark/run_benchmark.sh            all providers
#   ./benchmark/run_benchmark.sh groq       only models whose URL contains groq
#   ./benchmark/run_benchmark.sh openrouter only models whose URL contains openrouter
#
# A cell that already has a solution.json is skipped: delete the file to redo it.
# Each run is killed after 900 s, like in the exam.

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FILTER="${1:-}"

TASKS="sympy__sympy-14711 sympy__sympy-13480 pydata__xarray-4629"

# folder name | model name | provider url
MODELS="
gpt-oss-120b|openai/gpt-oss-120b|https://api.groq.com/openai/v1
qwen3.8-27b|qwen/qwen3.8-27b|https://api.groq.com/openai/v1
nemotron-3-ultra|nvidia/nemotron-3-ultra-550b-a55b:free|https://openrouter.ai/api/v1
laguna-xs-2.1|poolside/laguna-xs-2.1|https://integrate.api.nvidia.com/v1
minimax-m3.1-flash|minimaxai/minimax-m3.1-flash|https://integrate.api.nvidia.com/v1
nemotron-3.5-lightning|nvidia/nemotron-3.5-lightning-30b-a3b|https://integrate.api.nvidia.com/v1
nemotron-3.5-bolt|nvidia/nemotron-3.5-bolt-e4b|https://integrate.api.nvidia.com/v1"

for TASK in $TASKS; do
    TASK_FILE="$ROOT/benchmark/tasks/$TASK.json"
    if [ ! -f "$TASK_FILE" ]; then
        (cd "$ROOT/moulinette" && uv run moulinette_eval dump swebench \
            --task-id "$TASK" --output "$TASK_FILE")
    fi
done

for ENTRY in $MODELS; do
    IFS='|' read -r SLUG MODEL URL <<< "$ENTRY"
    case "$URL" in
        *"$FILTER"*) ;;
        *) continue ;;
    esac
    for TASK in $TASKS; do
        TASK_FILE="$ROOT/benchmark/tasks/$TASK.json"
        OUT="$ROOT/benchmark/$SLUG/$TASK"
        if [ -f "$OUT/solution.json" ]; then
            echo "skip: $SLUG / $TASK (already done)"
            continue
        fi
        mkdir -p "$OUT"
        echo "=== $SLUG / $TASK ==="
        (cd "$ROOT/student" && uv run --project ../moulinette \
            moulinette_eval run-agent 900 \
            "uv run python -m agent_swebench --task-file $TASK_FILE \
--output $OUT/solution.json --model-name $MODEL --provider-url $URL")
        if [ ! -f "$OUT/solution.json" ]; then
            echo "no solution.json (timeout or crash): the cell will be retried"
            continue
        fi
        (cd "$ROOT/moulinette" && uv run moulinette_eval validate swebench \
            "$TASK_FILE" "$OUT/solution.json") | tee "$OUT/validate.log"
    done
done
