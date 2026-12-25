# Codex Agent Mode (`codex` & `codex-batch`) — Running SubQ Savant 1.5 Inside Codex CLI

The `codex` and `codex-batch` subcommands (`scripts/codex_runner.py`, `scripts/codex_batch.py`, `scripts/savant_exec.py`) execute any `subq-orchestrator` persona inside local **Codex CLI** (`codex exec`) backed by **SubQ Savant 1.5**, giving Savant sandboxed shell execution, on-demand file reading/editing, and optional `--worktree` isolation while enforcing live budget caps, stopped-run ledger accounting, session recovery, bounded tool outputs, and schema/coverage validation.

## 1. How It Works Without Touching `~/.codex/config.toml`

Every `savant_exec.py codex` / `codex-batch` invocation runs isolated from the personal OpenAI Codex config:

1. **Cached 4M model catalog**: Calls `codex debug models --bundled` once per Codex CLI version and writes a private (`0o600`) Savant catalog under `~/.claude/data/subq-orchestrator/codex-catalog-<route>-<safe_slug>.json` plus a companion `.meta` version stamp, with `context_window: 4,194,304`, `apply_patch_tool_type: null`, `supports_reasoning_summary_parameter: false`, and `support_verbosity: false`.
2. **Process-local overrides**: Passes `--ignore-user-config`, `-c 'approval_policy="never"'`, `-c model_provider=<route>`, `-c model_providers.<route>.wire_api="responses"`, `-c model_catalog_json=<catalog>`, `-c tool_output_token_limit=<N>` (default `2500`), and `-c developer_instructions=<persona>`. Existing `~/.codex/config.toml` and ChatGPT/OpenAI sessions remain untouched.
3. **Direct PTY, process group, and signal discipline**: Opens a direct POSIX PTY via Python `pty.openpty()` with `start_new_session=True` so `codex` itself is the process-group leader (`pgid == proc.pid`, avoiding `script(1)` orphan sessions), closes stdin with `DEVNULL`, and terminates options with `--` before prompts. On cap breach, `SIGINT`/`SIGTERM`, or timeout, `os.killpg` cleanly stops `codex` and all child tool subprocesses.
4. **Default session persistence + live spend metering (`--max-usd`)**: `codex exec --json` stdout does not emit token counts until `turn.completed`, so `codex` persists sessions by default (`~/.codex/sessions/.../*<thread_id>.jsonl`, opt out via `--ephemeral` when `--max-usd` is unused). While Codex runs, `codex_runner.py` tails `token_count` updates in the session JSONL every 3s, prices incremental `delta = current - before_usage`, enforces `--max-usd` and remaining `daily_ceiling_usd` live, and logs partial spend to `ledger.jsonl` even when stopped by cap, signal, or timeout.
5. **Incremental `--resume <thread_id>`**: Resuming a persisted thread snapshots `before_usage` from the existing session JSONL before launch so both `--max-usd` and `ledger.jsonl` account for only the new incremental spend (no double-counting against the `$10` daily ceiling).

## 2. Triangular Growth Cost Model (`--estimate`)

In multi-call tool loops, conversation context grows monotonically as tool outputs accumulate ($S_0 \to S_0 + (N-1)\Delta$). Assuming flat context under-quotes 160-call research loops by 15–30x. `estimate_codex_cost()` models:

- **Uncached input**: $S_0 + (N - 1)\Delta$ (initial prompt + each newly appended tool output)
- **Cached input**: $(N - 1)S_0 + \frac{(N-1)(N-2)}{2}\Delta$ (quadratic resend of growing history)
- **Output**: $N \times 1{,}800$ tokens (reasoning + tool calls)

Defaults scale by profile (`chat=4`, `builder=30`, `reader=45`, `reviewer=50`, `adjudicator=60`; `resumed` runs default to `<=15`), with `--est-calls` and `--est-growth-tokens` (default `2200`) overridable per call. When `--max-usd` is passed, it becomes the binding ceiling for pre-flight approval and live termination.

## 3. Two-Stage `--schema` & Zero-Command Gate

Passing `--output-schema` directly to `codex exec` causes Savant 1.5 to skip tool calls and emit empty or fabricated JSON on Turn 1. Two guardrails prevent this:

1. **Two-stage `--schema` (default)**: Stage 1 runs `codex exec` *without* `--output-schema` so Savant researches freely with local tools and writes a complete evidence report (saved as `<out>.stage1.md`). Stage 2 scans Stage 1's report through the egress guard and invokes a single packed chat API call (`effort=low`, `profile=codex-format`, strict `response_format: json_schema`, ~$0.002) to convert Stage 1's verified report into strict JSON. (`--raw-codex-schema` opts out only if explicitly testing native `--output-schema`.)
2. **Minimum command gate (`--min-commands`)**: Tool-driven profiles (`reader`, `synthesizer`, `reviewer`, `adjudicator`, `architect`, `builder`, `seer`) require at least `1` executed shell command on fresh runs (default `0` for `chat`, `raw`, `extractor`, `--search`, and `--resume`). Runs with fewer commands fail with exit code `4` (`EXIT_EMPTY`, or exit `1` in `codex-batch`) and log to `failures.jsonl` instead of passing as `ok`.

## 4. Context & Round-Trip Compression

- **Runtime output cap**: `-c tool_output_token_limit=2500` (~10K chars, vs Codex's ~10K-token / ~40K-char default) is passed automatically (`--max-tool-tokens 0` disables).
- **Developer instructions**: `build_codex_instructions()` instructs Savant to bound outputs (`--limit`, `| head -n 60`, compact projections), batch related lookups into one shell loop or Python script, pass `yield_time_ms` `30000`–`60000` for slow DB/Python queries, and wait `15000`–`30000` ms between polls.

## 5. Parallel Fan-Out (`codex-batch`)

`codex-batch` orchestrates a directory or glob of packets across `--parallel N` workers:

- **Shared budget controller**: Aggregates finalized + live worker costs against `--total-usd` (and remaining `daily_ceiling_usd`), stops scheduling new packets once exhausted, and terminates active workers cleanly while logging every worker's spend to `ledger.jsonl`.
- **Live stderr progress**: Emits periodic status lines (`done=X/Y active=Z failed=W spent=$A/$B | pkt:Ncmds/$C`).
- **Idempotent `--resume`**: Requires `--out-dir`; persists `<out-dir>/batch-state.json`. Re-running with `--resume` skips completed packets (matching path, extension, and passing coverage) and resumes stopped threads via `codex exec ... resume <thread_id>`. Automatically ignores dotfiles, `batch-state.json`, `schema.json`, `controls.json`, and `*.manifest.json` when scanning directories/globs.
- **Coverage check**: For JSON packets with `--coverage-key` (default `names`), validates JSON outputs (via `--schema`, `extractor`, or JSON responses) to ensure every expected item is present with no extras, duplicates, or unidentified rows (`--no-coverage-check` disables; Markdown reports without `--schema` skip JSON coverage cleanly).

## 6. Empirical Probe Notes (Codex CLI v0.180.0, 2026-12-25)

| Behavior | Observed Result |
|---|---|
| `wire_api = "chat"` | **Removed in Codex v0.180.0** — `codex_runner.py` always uses `wire_api = "responses"`. |
| `-c tool_output_token_limit=2500` | Validated with `--strict-config` on Codex v0.180.0; caps per-command stdout/stderr at the Codex runtime layer. |
| `codex exec ... resume <id> <prompt>` | Verified end-to-end on Codex v0.180.0; session JSONL records cumulative `total_token_usage` across resumed invocations. |
| OpenRouter Responses API (`--via openrouter`, default) | `POST https://openrouter.ai/api/v1/responses` accepts `subquadratic/subq-savant-1.5` natively with `X-Title: subq-orchestrator` (32,768 combined output cap). |
| Direct SubQ Responses API (`--via subq`) | Verified against `https://api.subq.ai/v1/responses` (`subq-savant-1.5` / `subq-savant-latest`, 131K output cap, supports `--search`). |
| Baseline prompt overhead | Codex's built-in system prompt, tools, and skills metadata add ~14K–16K input tokens on Call 1. |

## 7. Common Recipes

```bash
S=~/.claude/skills/subq-orchestrator/scripts/savant_exec.py

# Quote triangular multi-call growth estimate ($0)
uv run $S codex reviewer "Inspect scripts/ and run unit tests." --est-calls 40 --estimate

# Read-only review capped live at $0.50
uv run $S codex reviewer "Inspect scripts/ and run unit tests." --cd ./my-repo --max-usd 0.50

# Two-stage structured research (tools in Stage 1, strict JSON in Stage 2; caps > $0.50 require --approved-usd)
uv run $S codex adjudicator "Review packet A." --cd ./review --schema schema.json --max-usd 0.75 --approved-usd 0.75 --out results/a.json

# Resume a cap-stopped or interrupted session with an incremental $0.40 cap
uv run $S codex adjudicator "Finish writing up the evidence above." --resume <thread_id> --max-usd 0.40

# Parallel batch over packets/ with shared $5.00 budget, two-stage schema, and coverage verification
uv run $S codex-batch reviewer packets/ --brief-file BRIEF.md --schema schema.json \
  --parallel 3 --total-usd 5.00 --approved-usd 5.00 --per-item-usd 1.25 --out-dir results/

# Resume an interrupted or partially capped batch
uv run $S codex-batch reviewer packets/ --brief-file BRIEF.md --schema schema.json \
  --parallel 3 --total-usd 5.00 --approved-usd 5.00 --out-dir results/ --resume
```
