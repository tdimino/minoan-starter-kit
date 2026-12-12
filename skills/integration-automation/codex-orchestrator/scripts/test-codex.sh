#!/bin/bash
# Test suite for Codex Orchestrator skill
# Usage: test-codex.sh [--quick]

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_DIR="$SCRIPT_DIR/.."

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

TESTS_PASSED=0
TESTS_FAILED=0
QUICK_MODE=false

# Parse arguments
if [ "$1" == "--quick" ]; then
    QUICK_MODE=true
fi

test_pass() {
    echo -e "${GREEN}✓ PASS${NC}: $1"
    TESTS_PASSED=$((TESTS_PASSED + 1))
}

test_fail() {
    echo -e "${RED}✗ FAIL${NC}: $1"
    TESTS_FAILED=$((TESTS_FAILED + 1))
}

echo -e "${BLUE}=== Codex Orchestrator Test Suite ===${NC}\n"

# Test 1: Check Codex CLI installation
echo -e "${YELLOW}Test 1: Codex CLI Installation${NC}"
if command -v codex &> /dev/null; then
    test_pass "Codex CLI is installed"
else
    test_fail "Codex CLI not found"
fi

# Test 2: Check all agent profiles exist
echo -e "\n${YELLOW}Test 2: Agent Profiles${NC}"
for profile in reviewer debugger architect security refactor docs planner syseng builder researcher adjudicator chat goal; do
    if [ -f "$SKILL_DIR/agents/$profile.md" ]; then
        test_pass "Profile '$profile' exists"
    else
        test_fail "Profile '$profile' missing"
    fi
done

# Test 3: Check scripts are executable
echo -e "\n${YELLOW}Test 3: Script Permissions${NC}"
for script in codex-exec.sh codex-astra.sh codex-status.sh test-codex.sh codex-goal.sh; do
    if [ -x "$SKILL_DIR/scripts/$script" ]; then
        test_pass "Script '$script' is executable"
    else
        test_fail "Script '$script' is not executable"
    fi
done

# Test 4: Check Python script syntax
echo -e "\n${YELLOW}Test 4: Python Syntax${NC}"
if PYTHONPYCACHEPREFIX="${TMPDIR:-/tmp}/codex-orchestrator-pycache" python3 -m py_compile "$SKILL_DIR/scripts/codex-session.py" 2>/dev/null; then
    test_pass "codex-session.py has valid syntax"
else
    test_fail "codex-session.py has syntax errors"
fi

# Test 5: Check SKILL.md exists and has frontmatter
echo -e "\n${YELLOW}Test 5: SKILL.md Validation${NC}"
if [ -f "$SKILL_DIR/SKILL.md" ]; then
    if head -1 "$SKILL_DIR/SKILL.md" | grep -q "^---"; then
        test_pass "SKILL.md has YAML frontmatter"
    else
        test_fail "SKILL.md missing YAML frontmatter"
    fi
else
    test_fail "SKILL.md not found"
fi

# Test 6: Check references exist
echo -e "\n${YELLOW}Test 6: Reference Documentation${NC}"
for ref in codex-cli.md agents-md-format.md subagent-patterns.md goal-command.md; do
    if [ -f "$SKILL_DIR/references/$ref" ]; then
        test_pass "Reference '$ref' exists"
    else
        test_fail "Reference '$ref' missing"
    fi
done

# Test 7: Researcher profile specifics
echo -e "\n${YELLOW}Test 7: Researcher Profile${NC}"
# Verify researcher auto-config in codex-exec.sh
if grep -q 'SANDBOX="read-only"' "$SKILL_DIR/scripts/codex-exec.sh"; then
    test_pass "Researcher sets read-only sandbox"
else
    test_fail "Researcher missing read-only sandbox"
fi
if grep -q 'EPHEMERAL="--ephemeral"' "$SKILL_DIR/scripts/codex-exec.sh"; then
    test_pass "Researcher sets ephemeral flag"
else
    test_fail "Researcher missing ephemeral flag"
fi
if grep -q 'SANDBOX="read-only"' "$SKILL_DIR/scripts/codex-exec.sh"; then
    test_pass "Researcher defaults to read-only sandbox"
else
    test_fail "Researcher missing read-only sandbox default"
fi
# Verify Exa codex-agent-guide exists for web search
EXA_GUIDE="$HOME/.claude/skills/exa-search/codex-agent-guide.md"
if [ -f "$EXA_GUIDE" ]; then
    test_pass "Exa codex-agent-guide.md exists"
else
    test_fail "Exa codex-agent-guide.md missing"
fi

# Test 8: Write profiles use workspace-write sandbox (auto-approves in exec mode)
echo -e "\n${YELLOW}Test 8: Write Profile Defaults${NC}"
if grep -q 'SANDBOX="workspace-write"' "$SKILL_DIR/scripts/codex-exec.sh"; then
    test_pass "Write profiles default to workspace-write sandbox"
else
    test_fail "Write profiles missing workspace-write default"
fi
if grep -q 'dev/null' "$SKILL_DIR/scripts/codex-exec.sh"; then
    test_pass "stdin piped from /dev/null to prevent hangs"
else
    test_fail "Missing /dev/null stdin redirect"
fi

# Test 9: Process-local personas preserve project instructions
echo -e "\n${YELLOW}Test 9: Parallel Persona Isolation${NC}"

persona_test_root=$(mktemp -d "${TMPDIR:-/tmp}/codex-persona-test.XXXXXX")
persona_fake_bin="$persona_test_root/bin"
persona_work_dir="$persona_test_root/work"
builder_capture="$persona_test_root/builder-argv.txt"
reviewer_capture="$persona_test_root/reviewer-argv.txt"
mkdir -p "$persona_fake_bin" "$persona_work_dir"
printf '%s\n' '#!/bin/bash' 'printf '\''%s\n'\'' "$@" > "$PERSONA_CAPTURE_FILE"' 'sleep 0.2' > "$persona_fake_bin/codex"
chmod +x "$persona_fake_bin/codex"
printf '%s\n' '# Project instructions' '- preserve-me' > "$persona_work_dir/AGENTS.md"

(
    cd "$persona_work_dir"
    PATH="$persona_fake_bin:$PATH" PERSONA_CAPTURE_FILE="$builder_capture" CODEX_ORCHESTRATOR_SKIP_UPDATE=1 \
        "$SKILL_DIR/scripts/codex-exec.sh" builder "builder task" >/dev/null 2>&1
) &
builder_pid=$!
(
    cd "$persona_work_dir"
    PATH="$persona_fake_bin:$PATH" PERSONA_CAPTURE_FILE="$reviewer_capture" CODEX_ORCHESTRATOR_SKIP_UPDATE=1 \
        "$SKILL_DIR/scripts/codex-exec.sh" reviewer "reviewer task" >/dev/null 2>&1
) &
reviewer_pid=$!

if wait "$builder_pid" && wait "$reviewer_pid" \
    && grep -Fxq '# Project instructions' "$persona_work_dir/AGENTS.md" \
    && grep -Fxq -- '- preserve-me' "$persona_work_dir/AGENTS.md" \
    && grep -q 'developer_instructions=.*Builder' "$builder_capture" \
    && grep -q 'developer_instructions=.*Reviewer' "$reviewer_capture"; then
    test_pass "Concurrent profiles remain isolated and preserve project AGENTS.md"
else
    test_fail "Concurrent profile injection changed AGENTS.md or mixed personas"
fi

# Exercise the util-linux `script -c` path under POSIX sh. Builder instructions
# contain both newlines and an apostrophe ("what's left"), which caught the
# previous Bash-only printf %q serialization.
printf '%s\n' '#!/bin/sh' '[ "$1" = "-qfc" ] || exit 2' '/bin/sh -c "$2"' > "$persona_fake_bin/script"
chmod +x "$persona_fake_bin/script"
linux_capture="$persona_test_root/linux-argv.txt"
if (
    cd "$persona_work_dir"
    PATH="$persona_fake_bin:$PATH" PERSONA_CAPTURE_FILE="$linux_capture" \
        CODEX_ORCHESTRATOR_PLATFORM=Linux CODEX_ORCHESTRATOR_SKIP_UPDATE=1 \
        "$SKILL_DIR/scripts/codex-exec.sh" builder "linux prompt" >/dev/null 2>&1
) && grep -q 'developer_instructions=# Builder Agent' "$linux_capture" \
    && grep -Fq "what's left" "$linux_capture" \
    && grep -Fxq 'linux prompt' "$linux_capture"; then
    test_pass "Linux PTY path preserves multiline personas and apostrophes under POSIX sh"
else
    test_fail "Linux PTY path corrupted multiline persona argv"
fi

if ! find "$persona_work_dir" -maxdepth 1 -name '*AGENTS.md*backup*' -print -quit | grep -q . \
    && ! grep -Eq 'codex-backup|AGENTS_TARGET|existing_agents\.unlink' \
        "$SKILL_DIR/scripts/codex-exec.sh" "$SKILL_DIR/scripts/codex-session.py" "$SKILL_DIR/scripts/codex-goal.sh"; then
    test_pass "Launchers do not create, rename, or remove project instruction files"
else
    test_fail "A launcher still contains AGENTS.md mutation or backup logic"
fi

rm -rf "$persona_test_root"

# Test 10: PTY Wrapper
echo -e "\n${YELLOW}Test 10: PTY Wrapper${NC}"
if grep -q '_with_pty' "$SKILL_DIR/scripts/codex-exec.sh"; then
    test_pass "codex-exec.sh has PTY wrapper function"
else
    test_fail "codex-exec.sh missing PTY wrapper function"
fi
if grep -q 'script.*-q' "$SKILL_DIR/scripts/codex-exec.sh"; then
    test_pass "codex-exec.sh uses script(1) for PTY re-attachment"
else
    test_fail "codex-exec.sh missing script(1) PTY wrapper"
fi
if grep -q '_with_pty' "$SKILL_DIR/scripts/codex-goal.sh"; then
    test_pass "codex-goal.sh has PTY wrapper function"
else
    test_fail "codex-goal.sh missing PTY wrapper function"
fi
if grep -q 'developer_instructions=' "$SKILL_DIR/scripts/codex-session.py" \
    && grep -q 'developer_instructions=' "$SKILL_DIR/scripts/codex-goal.sh"; then
    test_pass "Session and goal launchers use process-local developer instructions"
else
    test_fail "Session or goal launcher is missing process-local persona injection"
fi

# Test 11: GPT-6.3 Astra permutations
echo -e "\n${YELLOW}Test 11: GPT-6.3 Astra Permutations${NC}"
if bash -n "$SKILL_DIR/scripts/codex-astra.sh" && bash -n "$SKILL_DIR/scripts/codex-exec.sh"; then
    test_pass "Astra launch scripts have valid shell syntax"
else
    test_fail "Astra launch scripts have shell syntax errors"
fi
if grep -q '^ASTRA_MODEL="gpt-6.3-astra"' "$SKILL_DIR/scripts/codex-astra.sh"; then
    test_pass "Astra launcher defaults to the GPT-6.3 Astra model ID"
else
    test_fail "Astra launcher does not default to the GPT-6.3 Astra model ID"
fi
astra_permutations=$("$SKILL_DIR/scripts/codex-astra.sh" list | grep -Ec '^(low|medium|high|xhigh|max|ultra|persistent)[[:space:]]+(default|priority)[[:space:]]*$' || true)
if [ "$astra_permutations" -eq 14 ]; then
    test_pass "Astra launcher exposes all 14 effort/tier permutations"
else
    test_fail "Astra launcher exposed $astra_permutations permutations instead of 14"
fi

# Stub Codex so every Astra case, accepted or rejected, is checked at the argv
# boundary without network access, the auto-updater or model usage. A rejection
# test that only looked at the exit code would launch the real codex the day
# the validation broke.
astra_test_root=$(mktemp -d "${TMPDIR:-/tmp}/codex-astra-test.XXXXXX")
astra_fake_bin="$astra_test_root/bin"
astra_work_dir="$astra_test_root/work"
astra_capture="$astra_test_root/argv.txt"
astra_output="$astra_test_root/output.txt"
mkdir -p "$astra_fake_bin" "$astra_work_dir"
printf '%s\n' '#!/bin/bash' 'printf '\''%s\n'\'' "$@" > "$ASTRA_CAPTURE_FILE"' > "$astra_fake_bin/codex"
chmod +x "$astra_fake_bin/codex"

# rejects <script> <expected error text> <args...>: the script must exit
# non-zero, print the expected text, and never reach the codex stub.
rejects() {
    local script="$1" expected="$2"
    shift 2
    rm -f "$astra_capture"
    if (
        cd "$astra_work_dir"
        PATH="$astra_fake_bin:$PATH" ASTRA_CAPTURE_FILE="$astra_capture" CODEX_ORCHESTRATOR_SKIP_UPDATE=1 \
            "$SKILL_DIR/scripts/$script" "$@" >"$astra_output" 2>&1
    ); then
        return 1
    fi
    # codex-exec.sh prints its errors on stdout, codex-astra.sh on stderr.
    [ ! -e "$astra_capture" ] && grep -Fq -- "$expected" "$astra_output"
}

if rejects codex-astra.sh "gpt-6.2-astra reasoning must be one of" builder "test" --reasoning persistent --astra-version 6.2 \
    && rejects codex-astra.sh "gpt-6.2-astra reasoning must be one of" builder "test" --astra-version 6.2 --reasoning persistent \
    && rejects codex-astra.sh "gpt-6-astra reasoning must be one of" builder "test" --astra-version 6 --reasoning persistent; then
    test_pass "Astra launcher itself rejects persistent on GPT-6.2 and GPT-6 Astra, in either flag order"
else
    test_fail "Astra launcher let persistent through on an Astra older than 6.3"
fi
if rejects codex-astra.sh "--astra-version must be one of" builder "test" --astra-version 7 \
    && rejects codex-astra.sh "use a space" builder "test" --astra-version=6.2; then
    test_pass "Astra launcher rejects unknown versions and the --flag=value form before launch"
else
    test_fail "Astra launcher accepted an unknown Astra version or a --flag=value form"
fi
if rejects codex-astra.sh "reasoning must be one of" reviewer "test" --reasoning minimal \
    && rejects codex-astra.sh "reasoning must be one of" reviewer "test" --reasoning "max ultra" \
    && rejects codex-astra.sh "reasoning must be one of" reviewer "test" --reasoning ""; then
    test_pass "Astra launcher rejects unsupported, multi-word and empty reasoning efforts before launch"
else
    test_fail "Astra launcher accepted an unsupported, multi-word or empty reasoning effort"
fi
if rejects codex-astra.sh "service tier must be one of" reviewer "test" --service-tier flex; then
    test_pass "Astra launcher rejects unsupported service tiers before launch"
else
    test_fail "Astra launcher accepted an unsupported service tier"
fi
if rejects codex-exec.sh "persistent needs gpt-6.3-astra" builder "test" --model gpt-6-astra --reasoning persistent \
    && rejects codex-exec.sh "persistent needs gpt-6.3-astra" builder "test" --reasoning persistent \
    && rejects codex-exec.sh "persistent needs gpt-6.3-astra" chat "test" --api --reasoning persistent; then
    test_pass "codex-exec.sh rejects persistent on every model but gpt-6.3-astra, API mode included"
else
    test_fail "codex-exec.sh let persistent through on a model other than gpt-6.3-astra"
fi

capture_astra() {
    (
        cd "$astra_work_dir"
        PATH="$astra_fake_bin:$PATH" \
        ASTRA_CAPTURE_FILE="$astra_capture" \
        CODEX_ORCHESTRATOR_SKIP_UPDATE=1 \
            "$SKILL_DIR/scripts/codex-astra.sh" "$@" >/dev/null 2>&1
    )
}

if capture_astra builder "default prompt with spaces" \
    && grep -Fxq 'gpt-6.3-astra' "$astra_capture" \
    && grep -Fxq 'model_reasoning_effort="medium"' "$astra_capture" \
    && grep -Fxq 'service_tier="default"' "$astra_capture" \
    && grep -Fxq 'default prompt with spaces' "$astra_capture"; then
    test_pass "Astra defaults reach Codex as model + medium + default with prompt quoting intact"
else
    test_fail "Astra default argv forwarding is incorrect"
fi

astra_matrix_ok=true
for effort in low medium high xhigh max ultra persistent; do
    for tier in default priority; do
        expected_cli_tier="$tier"
        if [ "$tier" = "priority" ]; then
            expected_cli_tier="fast"
        fi
        if ! capture_astra architect "matrix-$effort-$tier" --reasoning "$effort" --service-tier "$tier" \
            || ! grep -Fxq 'gpt-6.3-astra' "$astra_capture" \
            || ! grep -Fxq "model_reasoning_effort=\"$effort\"" "$astra_capture" \
            || ! grep -Fxq "service_tier=\"$expected_cli_tier\"" "$astra_capture" \
            || ! grep -Fxq "matrix-$effort-$tier" "$astra_capture"; then
            astra_matrix_ok=false
            break 2
        fi
    done
done
if [ "$astra_matrix_ok" = true ]; then
    test_pass "All 14 Astra permutations forward exact Codex argv (priority maps to fast)"
else
    test_fail "Astra argv forwarding failed for $effort/$tier"
fi

if capture_astra reviewer "older astra" --astra-version 6.2 --reasoning ultra \
    && grep -Fxq 'gpt-6.2-astra' "$astra_capture" \
    && capture_astra reviewer "oldest astra" --astra-version 6 \
    && grep -Fxq 'gpt-6-astra' "$astra_capture"; then
    test_pass "--astra-version selects gpt-6.2-astra and gpt-6-astra"
else
    test_fail "--astra-version did not forward the earlier Astra model IDs"
fi

if (
    cd "$astra_work_dir"
    PATH="$astra_fake_bin:$PATH" ASTRA_CAPTURE_FILE="$astra_capture" CODEX_ORCHESTRATOR_SKIP_UPDATE=1 \
        "$SKILL_DIR/scripts/codex-exec.sh" reviewer "direct shortcut" --astra --reasoning high --service-tier priority >/dev/null 2>&1
) && grep -Fxq 'gpt-6.3-astra' "$astra_capture" \
    && grep -Fxq 'model_reasoning_effort="high"' "$astra_capture" \
    && grep -Fxq 'service_tier="fast"' "$astra_capture"; then
    test_pass "Generic --astra shortcut forwards model, reasoning, and priority mapping"
else
    test_fail "Generic --astra shortcut argv forwarding is incorrect"
fi

if CODEX_ORCHESTRATOR_SKIP_UPDATE=1 "$SKILL_DIR/scripts/codex-exec.sh" reviewer "test" --api --service-tier priority >/dev/null 2>&1; then
    test_fail "codex-exec.sh accepted --service-tier with --api"
else
    test_pass "codex-exec.sh rejects --service-tier in API mode"
fi
if CODEX_ORCHESTRATOR_SKIP_UPDATE=1 "$SKILL_DIR/scripts/codex-exec.sh" reviewer "test" --astra --api >/dev/null 2>&1; then
    test_fail "codex-exec.sh accepted --astra with --api"
else
    test_pass "codex-exec.sh keeps Astra on the Codex subagent path"
fi
if CODEX_ORCHESTRATOR_SKIP_UPDATE=1 "$SKILL_DIR/scripts/codex-exec.sh" reviewer "test" --reasoning >/dev/null 2>&1; then
    test_fail "codex-exec.sh accepted --reasoning without a value"
else
    test_pass "codex-exec.sh rejects missing --reasoning values cleanly"
fi

rm -rf "$astra_test_root"

# Test 12: Quick API test (optional, skipped in quick mode)
if [ "$QUICK_MODE" = false ]; then
    echo -e "\n${YELLOW}Test 12: API Connectivity${NC}"
    if [ -n "$OPENAI_API_KEY" ]; then
        if timeout 15 codex exec --model gpt-5-mini "print('hello')" &> /dev/null; then
            test_pass "Codex API connection works"
        else
            test_fail "Codex API connection failed"
        fi
    else
        echo -e "${YELLOW}⚠ SKIP${NC}: OPENAI_API_KEY not set"
    fi
else
    echo -e "\n${YELLOW}Test 12: API Connectivity${NC}"
    echo -e "${YELLOW}⚠ SKIP${NC}: Quick mode enabled"
fi

# Test 13: Argv ordering at the Codex boundary
# `codex exec -i/--image <FILE>...` is variadic (clap num_args = 1..). If the
# launcher places it directly before the prompt, the prompt is consumed as a
# second image path and Codex exits 1 with "No prompt provided via stdin."
# (observed 2026-09-19 on Codex CLI 0.155.1). These checks pin the shape
# `<opts> [resume --last] [-i FILE] -- <prompt>` using a stub codex.
echo -e "\n${YELLOW}Test 13: Argv Ordering${NC}"
argv_test_root=$(mktemp -d "${TMPDIR:-/tmp}/codex-argv-test.XXXXXX")
argv_fake_bin="$argv_test_root/bin"
argv_work_dir="$argv_test_root/work"
argv_capture="$argv_test_root/argv.txt"
argv_image="$argv_test_root/frame.png"
mkdir -p "$argv_fake_bin" "$argv_work_dir"
printf '%s\n' '#!/bin/bash' 'printf '\''%s\n'\'' "$@" > "$ARGV_CAPTURE_FILE"' > "$argv_fake_bin/codex"
chmod +x "$argv_fake_bin/codex"
: > "$argv_image"

capture_argv() {
    rm -f "$argv_capture"
    (
        cd "$argv_work_dir"
        PATH="$argv_fake_bin:$PATH" \
        ARGV_CAPTURE_FILE="$argv_capture" \
        CODEX_ORCHESTRATOR_SKIP_UPDATE=1 \
            "$SKILL_DIR/scripts/codex-exec.sh" "$@" >/dev/null 2>&1
    )
}

# Line number of the first exact match, or empty.
argv_line_of() {
    grep -Fxn -- "$1" "$argv_capture" | head -1 | cut -d: -f1
}

if capture_argv reviewer "vision prompt" --image "$argv_image" \
    && [ "$(tail -n 1 "$argv_capture")" = "vision prompt" ] \
    && [ "$(tail -n 2 "$argv_capture" | head -n 1)" = "--" ] \
    && [ "$(sed -n "$(( $(argv_line_of '-i') + 1 ))p" "$argv_capture")" = "$argv_image" ] \
    && [ "$(argv_line_of '-i')" -lt "$(argv_line_of '--')" ]; then
    test_pass "--image is followed only by its path and the prompt sits after --"
else
    test_fail "--image ordering would let Codex consume the prompt as an image path"
fi

if capture_argv builder "continue" --resume --image "$argv_image" \
    && [ "$(argv_line_of 'resume')" -lt "$(argv_line_of '-i')" ] \
    && [ "$(sed -n "$(( $(argv_line_of 'resume') + 1 ))p" "$argv_capture")" = "--last" ] \
    && [ "$(tail -n 2 "$argv_capture" | head -n 1)" = "--" ] \
    && [ "$(tail -n 1 "$argv_capture")" = "continue" ]; then
    test_pass "Resume places --image after the resume subcommand and the prompt after --"
else
    test_fail "Resume argv ordering is incorrect (image before subcommand or prompt unterminated)"
fi

if capture_argv reviewer "-starts-with-dash" \
    && [ "$(tail -n 2 "$argv_capture" | head -n 1)" = "--" ] \
    && [ "$(tail -n 1 "$argv_capture")" = "-starts-with-dash" ] \
    && ! grep -Fxq -- '-i' "$argv_capture"; then
    test_pass "Prompts are always terminated by -- and no image flag is emitted without --image"
else
    test_fail "Prompt without --image is not terminated by -- or a stray -i was emitted"
fi

if capture_argv reviewer "missing image" --image "$argv_test_root/absent.png"; then
    test_fail "codex-exec.sh launched Codex with a nonexistent --image path"
elif [ ! -f "$argv_capture" ]; then
    test_pass "codex-exec.sh rejects a missing --image path before launching Codex"
else
    test_fail "codex-exec.sh invoked Codex despite a missing --image path"
fi

rm -rf "$argv_test_root"

# Summary
echo -e "\n${BLUE}=== Test Summary ===${NC}"
echo -e "Passed: ${GREEN}$TESTS_PASSED${NC}"
echo -e "Failed: ${RED}$TESTS_FAILED${NC}"

if [ $TESTS_FAILED -gt 0 ]; then
    echo -e "\n${RED}Some tests failed!${NC}"
    exit 1
else
    echo -e "\n${GREEN}All tests passed!${NC}"
    exit 0
fi
