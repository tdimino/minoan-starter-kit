#!/bin/bash
# Launch GPT-6.3 Astra (or an earlier Astra) through any codex-orchestrator persona.
# Usage: codex-astra.sh <profile> "<prompt>" [options]
#        codex-astra.sh list

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ASTRA_MODEL="gpt-6.3-astra"
ASTRA_VERSION="6.3"
DEFAULT_REASONING="medium"
DEFAULT_SERVICE_TIER="default"
# `persistent` exists on GPT-6.3 Astra only; 6.2 and 6 stop at ultra.
BASE_EFFORTS="low medium high xhigh max ultra"

show_usage() {
    echo "Usage: codex-astra.sh <profile> \"<prompt>\" [options]"
    echo "       codex-astra.sh list"
    echo ""
    echo "Astra options:"
    echo "  --astra-version <v>   6.3 (default), 6.2, 6"
    echo "  --reasoning <level>   low, medium, high, xhigh, max, ultra, persistent (default: medium)"
    echo "                        persistent is GPT-6.3 Astra only and can run for hours"
    echo "  --service-tier <tier> default, priority (default: default)"
    echo ""
    echo "All remaining options are forwarded to codex-exec.sh."
    echo ""
    echo "Examples:"
    echo "  codex-astra.sh reviewer \"Review the transaction boundary\" --reasoning high"
    echo "  codex-astra.sh architect \"Design the migration\" --reasoning max --service-tier priority"
    echo "  codex-astra.sh builder \"Implement the approved plan\" --reasoning ultra"
    echo "  codex-astra.sh builder \"Port the app; done when the suite passes\" --reasoning persistent"
    echo "  codex-astra.sh reviewer \"Compare with the earlier model\" --astra-version 6.2"
}

list_permutations() {
    echo "GPT-6.3 Astra permutations (available with every orchestrator profile):"
    echo ""
    printf '%-10s %-10s\n' "REASONING" "TIER"
    for reasoning in $BASE_EFFORTS persistent; do
        for tier in default priority; do
            printf '%-10s %-10s\n' "$reasoning" "$tier"
        done
    done
    echo ""
    echo "GPT-6.2 Astra and GPT-6 Astra (--astra-version 6.2 | 6): the same without persistent."
}

if [ "${1:-}" = "list" ]; then
    list_permutations
    exit 0
fi

if [ $# -lt 2 ]; then
    show_usage
    exit 1
fi

PROFILE="$1"
PROMPT="$2"
shift 2

REASONING=""
HAS_REASONING=""
HAS_SERVICE_TIER=""
FORWARD_ARGS=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --astra-version=*|--reasoning=*|--service-tier=*)
            # Forwarded as-is, codex-exec.sh would ignore it and run the defaults.
            echo "Error: use a space, not '=', between ${1%%=*} and its value" >&2
            exit 1
            ;;
        --astra-version)
            if [[ $# -lt 2 || "$2" == --* ]]; then
                echo "Error: --astra-version requires a value" >&2
                exit 1
            fi
            case "$2" in
                6.3) ASTRA_MODEL="gpt-6.3-astra" ;;
                6.2) ASTRA_MODEL="gpt-6.2-astra" ;;
                6|6.0) ASTRA_MODEL="gpt-6-astra" ;;
                *)
                    echo "Error: --astra-version must be one of: 6.3, 6.2, 6" >&2
                    exit 1
                    ;;
            esac
            ASTRA_VERSION="$2"
            shift 2
            ;;
        --reasoning)
            if [[ $# -lt 2 || "$2" == --* ]]; then
                echo "Error: --reasoning requires a value" >&2
                exit 1
            fi
            REASONING="$2"
            HAS_REASONING="true"
            shift 2
            ;;
        --service-tier)
            if [[ $# -lt 2 || "$2" == --* ]]; then
                echo "Error: --service-tier requires a value" >&2
                exit 1
            fi
            case "$2" in
                default|priority) ;;
                *)
                    echo "Error: Astra service tier must be one of: default, priority" >&2
                    exit 1
                    ;;
            esac
            HAS_SERVICE_TIER="true"
            FORWARD_ARGS+=("$1" "$2")
            shift 2
            ;;
        --model|--astra)
            echo "Error: codex-astra.sh sets the model itself; choose an Astra with --astra-version, not $1" >&2
            exit 1
            ;;
        --api)
            echo "Error: codex-astra.sh launches Codex CLI subagents; direct API mode is not supported" >&2
            exit 1
            ;;
        *)
            FORWARD_ARGS+=("$1")
            shift
            ;;
    esac
done

# Validate after the loop: --reasoning may come before --astra-version.
if [ -z "$HAS_REASONING" ]; then
    REASONING="$DEFAULT_REASONING"
fi
ALLOWED_EFFORTS="$BASE_EFFORTS"
if [ "$ASTRA_MODEL" = "gpt-6.3-astra" ]; then
    ALLOWED_EFFORTS="$BASE_EFFORTS persistent"
fi
# Whole-word comparison: a substring test would accept "max ultra" or "".
REASONING_OK=""
for effort in $ALLOWED_EFFORTS; do
    if [ "$REASONING" = "$effort" ]; then
        REASONING_OK="true"
        break
    fi
done
if [ -z "$REASONING_OK" ]; then
    echo "Error: $ASTRA_MODEL reasoning must be one of: ${ALLOWED_EFFORTS// /, }" >&2
    exit 1
fi
FORWARD_ARGS+=(--reasoning "$REASONING")
if [ -z "$HAS_SERVICE_TIER" ]; then
    FORWARD_ARGS+=(--service-tier "$DEFAULT_SERVICE_TIER")
fi

exec "$SCRIPT_DIR/codex-exec.sh" \
    "$PROFILE" \
    "$PROMPT" \
    --model "$ASTRA_MODEL" \
    "${FORWARD_ARGS[@]}"
