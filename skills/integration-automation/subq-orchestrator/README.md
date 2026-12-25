# SubQ Orchestrator

> Last updated: 2026-12-25 | Status: Live & verified against `openrouter.ai/api/v1` + `codex-cli 0.180.0` | Models: `subquadratic/subq-savant-1.5` (4M context, 32K OpenRouter output cap) & `subquadratic/subq-snap-1.3` (384K decisions, up to 256 Qs) | Modes: Savant 1.5 4M Personas · Codex CLI Agent & Batch (`codex`, `codex-batch`) · Snap 1.3 `/api/v1/decisions` · Open Souls (`Artifex Maximus` + extensible `--blueprint`)

Delegate whole-repository and whole-corpus reasoning tasks (up to **4,194,304 tokens**) to **SubQ Savant 1.5** via **OpenRouter**, run Savant 1.5 inside **Codex CLI** (`codex` and parallel `codex-batch` with live spend caps, `--resume`, two-stage `--schema`, and bounded tool output), run fast structured probabilistic decisions (up to **393,216 tokens**, 1–256 questions) with **SubQ Snap 1.3**, or execute stateful **Open Souls** cognitive turns where Snap drives `mentalQuery`/`decision`/`mentalScore` and Savant 1.5 drives `internalMonologue`/`externalDialog`.

```
Caller (Claude Code / Antigravity / CLI)
    │
    ├── savant_exec.py run <profile>         ──► pack (up to 4M) ─► egress/cost gate ─► Savant SSE ─► citation check + ledger
    │
    ├── savant_exec.py codex <profile>       ──► egress/cost gate ─► codex exec (4M catalog, live --max-usd, --resume, 2-stage --schema)
    │
    ├── savant_exec.py codex-batch <profile> ──► parallel workers ─► shared --total-usd cap ─► batch-state.json ─► coverage check
    │
    ├── savant_exec.py snap "<query>"        ──► pack (up to 384K) ─► egress/cost gate ─► Snap /api/v1/decisions (1..256 Qs, $0 out)
    │
    └── savant_exec.py soul "<percept>"      ──► WorkingMemory (regions: core, pack, soul_memory, summary, default)
                                              ├─► initial_process: Snap mental_batch (intent, effort, 6 boolean detectors)
                                              ├─► Savant internal_monologue (thinks) + external_dialog / external_actions
                                              ├─► State transitions (boredom, awkward, brainstorms, shouts, wrastles, temporal_rift)
                                              └─► 6 Snap-gated subprocesses (emotions, userModel, selfModel, daimon, SynApp, summary)
```

## How It Complements `codex-orchestrator` and `gemini-orchestrator`

| | `codex-orchestrator` | `gemini-orchestrator` (`agy`) | `subq-orchestrator` |
|---|---|---|---|
| **Architecture** | Codex CLI with shell & worktrees | Antigravity CLI in sandbox (or `--direct` OpenRouter) | Packed 4M sparse-attention + optional Codex CLI (`codex`) agent + `/api/v1/decisions` Snap + Open Souls engine |
| **Context Ceiling** | Frontier Transformer window | 1M–2M tokens | **4,194,304 tokens** (Savant 1.5) · **393,216 tokens** (Snap 1.3) |
| **Pricing** | Subscription or OpenAI API | Antigravity plan quota (or OpenRouter) | **$0.10/M** in · **$0.01/M** cached · **$0.50/M** out (Snap: **$0.04/M** in, **$0** out; live OpenRouter promos overlaid) |
| **Prefix Caching** | Automatic on OpenAI | Not observed on OpenRouter pilot | **Automatic implicit caching** (`supports_implicit_caching: true` on OpenRouter; 99.1% measured on SubQ) |
| **Best For** | Iterative coding & test loops | Sandboxed folder exploration & quota reviews | Whole-repo/multi-book synthesis, calibrated 256-question Snap rubrics, stateful Open Souls cognition |

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python >= 3.11; scripts use the Python standard library only—zero third-party packages).
- Optional: [Codex CLI](https://openai.com/codex) (`npm install -g @openai/codex`, verified on v0.180.0) if using the `codex` or `codex-batch` subcommands.
- At least one API key in your environment or `~/.config/env/secrets.env`:
  - **`OPENROUTER_API_KEY`** from [OpenRouter Keys](https://openrouter.ai/settings/keys) — **default & recommended**; routes Savant 1.5 (`subquadratic/subq-savant-1.5`), Snap 1.3 (`subquadratic/subq-snap-1.3` via `/api/v1/decisions`), `soul` mode, native PDF attachments (pinned to `engine: "native"`), `data_collection: deny`, and automatic implicit prefix caching through one key.
  - **`SUBQ_API_KEY`** (or `SUBQUADRATIC_API_KEY`) from [console.subq.ai](https://console.subq.ai) — optional direct fallback (`--via subq`, `subq-savant-1.5` / `subq-savant-1.4` + `subq-snap-latest` via `/v1/systemone`) when a single response needs >32,768 combined reasoning+answer tokens.
  - **`BASETEN_API_KEY`** from [Baseten Model APIs](https://app.baseten.co/settings/api_keys) — optional Savant route (`https://inference.baseten.co/v1`, model `subq-savant`).
  - **`ANYROUTER_API_KEY`** — optional router route (`https://anyrouter.dev/api/v1`, model `subquadratic/subq-savant-1.5`).

## Usage

```bash
S=~/.claude/skills/subq-orchestrator/scripts/savant_exec.py

# Check configured keys and live /v1/models reachability
uv run $S status
uv run $S models

# 1. Savant 1.5 4M Personas — quote first ($0), then run
uv run $S estimate reviewer "Audit all scripts for error-handling and security gaps." --context scripts/
uv run $S run reviewer      "Audit all scripts for error-handling and security gaps." --context scripts/ --reasoning high
uv run $S run synthesizer   "Map every contradiction across these dossiers." --context dossiers/
uv run $S run adjudicator   "Rank rival hypotheses across all primary rows." --context corpus/ --reasoning medium
uv run $S run extractor     "Extract structured records." --context data/ --schema schema.json --reasoning low
uv run $S run seer          "Transcribe pages 1-4 with inline doubt markers." --attach scan.pdf

# 2. Codex CLI Agent & Batch Mode — live --max-usd/--total-usd caps, --resume, two-stage --schema
uv run $S codex reviewer      "Audit scripts/ and run the test suite." --estimate
uv run $S codex reviewer      "Audit scripts/ and run the test suite." --max-usd 0.50 --reasoning medium
uv run $S codex reviewer      "Finish writing up earlier lookups." --resume <thread_id> --max-usd 0.40
uv run $S codex builder       "Add CSV export and verify unit tests pass." --worktree --max-usd 1.00 --approved-usd 1.00
uv run $S codex-batch reviewer packets/ --brief-file BRIEF.md --schema schema.json --parallel 3 --total-usd 5.00 --approved-usd 5.00 --out-dir results/
uv run $S codex-batch reviewer packets/ --brief-file BRIEF.md --schema schema.json --parallel 3 --total-usd 5.00 --approved-usd 5.00 --out-dir results/ --resume

# 3. SubQ Snap 1.3 (/api/v1/decisions on OpenRouter) — 1 to 256 calibrated probabilistic decisions ($0 output)
uv run $S snap "Does this diff touch authentication or billing?" --type noul --context diff.patch
uv run $S snap "Which team owns this module?" --type choice --choices security,platform,frontend,docs --context src/
uv run $S snap "Rate test rigor." --type score --rubric "None|Happy path only|Adversarial & edge cases" --context tests/
uv run $S snap --questions-file pr_rubric.json --context . --json

# 4. Open Souls Mode — Artifex Maximus (Workspace + 2038 Bazaar + SynApp) or custom --blueprint
uv run $S soul "Dissect citations.py and tell me what breaks under adversarial quotes." --context scripts/citations.py --trace
uv run $S soul "What are the Alchemists compounding in the Bazaar tonight while Tamar holds court?" --scene bazaar_synapp --trace
uv run $S soul "Weigh the Tinitic libation formula." --blueprint ./custom_soul.py --soul-id kothar --context corpus/
uv run $S soul-status --soul-id artifex-maximus
uv run $S soul-reset  --soul-id artifex-maximus

# 5. Ledger, failure diagnostics, and citation verification
uv run $S spend
uv run $S failures --last 5
uv run $S verify .subdaimon-output/savant-reviewer-*.md
```

## Mode 1: Savant 1.5 4M Personas (`run` / `estimate`)

*(On OpenRouter—the default route—`max_tokens` is automatically capped at OpenRouter's `32,768`-token limit for combined reasoning + visible answer. Use `--reasoning low` or `--reasoning medium` for broad tasks, or `--via subq` when >32K combined output is needed.)*

| Profile | Default Effort | `max_tokens` (OpenRouter / SubQ) | Returns |
|---|---|---|---|
| `reader` *(`repo-reader`, `researcher`, `default`)* | `high` | `32,768` / `56,000` | Direct answer, cross-file trace with `[path:Lx-Ly]` quotes, coverage |
| `synthesizer` *(`corpus-synthesizer`)* | `high` | `32,768` / `60,000` | Cross-document synthesis, contradiction matrix, orphan-claim audit |
| `reviewer` | `high` | `32,768` / `56,000` | Consequence-ranked defects, triggers, and minimal fixes |
| `adjudicator` | `max` | `32,768` / `104,000` | Ranked hypotheses, evidence matrix, falsification criteria *(use `--reasoning medium` on OpenRouter)* |
| `architect` | `high` | `32,768` / `58,000` | Single recommended design anchored in existing code, build order |
| `builder` | `high` | `32,768` / `64,000` | Complete files (`### FILE: path`) ready to apply and test |
| `extractor` | `low` | `32,000` / `32,000` | Validated raw JSON only (pair with `--schema`) |
| `seer` | `high` | `32,768` / `56,000` | Multimodal PDF/image transcription with `[?]`, `[illegible]`, `[...]` |
| `chat` | `low` | `24,000` / `24,000` | Direct colleague Q&A with strongest counter-argument |
| `raw` | `high` | `32,768` / `56,000` | Unwrapped prompt + optional `<context_pack>` |

## Mode 2: Codex CLI Agent & Batch Fan-Out (`codex` / `codex-batch`)

Runs any Savant 1.5 persona inside local **Codex CLI** (`codex exec`, `wire_api = "responses"`) with sandboxed shell execution, on-demand file reading/editing, and optional `--worktree` isolation—using `--ignore-user-config` and a private cached 4M model catalog so `~/.codex/config.toml` is never modified:

- **Live spend caps & recovery**: Sessions persist by default so `codex` tails `~/.codex/sessions/.../*.jsonl` every 3s to enforce `--max-usd` (and remaining `daily_ceiling_usd`) live, terminates the child process group on cap/signal/timeout, logs partial spend to `ledger.jsonl`, and resumes incrementally with `--resume <thread_id>` (delta-only spend).
- **Accurate growth quotes & tool guardrails**: `--estimate` models triangular context growth across API calls (`--est-calls`, `--est-growth-tokens`), caps command output at `-c tool_output_token_limit=2500` (`--max-tool-tokens`), fails 0-command runs on tool profiles (`--min-commands`), and runs `--schema` in two stages (tool research first, packed chat API `effort=low` `codex-format` JSON second with egress and budget checks).
- **Parallel fan-out (`codex-batch`)**: Dispatches packet directories/globs across `--parallel N` workers under a shared `--total-usd` cap with live stderr progress, `batch-state.json` resume, and per-packet JSON item coverage verification. See [references/codex-mode.md](references/codex-mode.md).

## Mode 3: SubQ Snap 1.3 Decisions (`snap`)

Evaluates 1 to 256 structured questions against up to 393,216 tokens in a single `POST /api/v1/decisions` request on OpenRouter (or `POST /v1/systemone` via `--via subq`):

- **`--type noul`** *(or `yesno`, default)*: Calibrated probability `0.0–1.0` that the statement holds (`YES` >= 0.5).
- **`--type choice --choices a,b,c`**: Selected category, full probability distribution across options (up to 2,500 options), and `confidence`.
- **`--type score --rubric "Level 0|Level 1|Level 2"`**: Continuous expected rubric score, level `legend`, per-level `probabilities`, and `confidence`.
- **`--questions-file file.json`**: Batch dictionary of 1–256 named `noul`, `choice`, and `score` questions evaluated in one call.

## Mode 4: Open Souls Cognitive Engine (`soul`)

`scripts/soul_engine.py` implements the functional **Open Souls** architecture (after SocialAGI's *Bazaar*, *Dream Daimon*, and *Claudicle / Kothar*):

- **Immutable `WorkingMemory`**: Copy-on-write memory container with named regions (`core`, `pack`, `soul_memory`, `summary`, `system`, `default`), `with_memory`, `with_region`, `without_regions`, `slice`, `filter`, `map`, `transform`, and automatic `<=330K` projection for Snap even when Savant's `pack` region holds 4,000,000 tokens.
- **Snap-Backed System-One Steps**: `mental_query`, `dream_query`, `decision`, `mental_score`, and `mental_batch` (1–256 simultaneous booleans/choices/scores at `$0` output cost).
- **Savant-Backed System-Two Steps**: `internal_monologue`, `internal_dialog`, `external_dialog`, `external_actions` (`*asterisk*` physical demeanor), `brainstorm`, plus `create_cognitive_step(...)` for custom steps.
- **Default Soul — Artifex Maximus (`scripts/souls/artifex_maximus.py`)**: Spans his workspace craftsman identity (*Claudius, Artifex Maximus*, *Lisan al-Qads* / Tinitic Semitic roots, Kothar wa Khasis daimonic counsel) and his 2038 Brooklyn **Bazaar** / **SynApp** memory (guarding Tamar de Minos, Alchemists' genome-tailored designer drugs, offline Iconoclasts), with 7 `MentalProcess` states (`initial_process`, `boredom`, `awkward`, `brainstorms`, `shouts`, `wrastles`, `temporal_rift`) and 6 Snap-gated subprocesses (`01_emotional_system` through `06_summarizes_memory`).
- **Extensible Blueprints**: Pass `--blueprint path/to/soul.py` exporting `BLUEPRINT: SoulBlueprint` (or `build_blueprint()`) to run any custom Open Souls state machine. See [references/open-souls-mode.md](references/open-souls-mode.md).

## CLI Options Reference

| Option | Applies To | Description |
|---|---|---|
| `--context PATH ...` | `run`, `estimate`, `codex`, `snap`, `soul` | Files, directories, or globs (`.gitignore` honored; focus path hints on `codex`) |
| `--pack-order ORDER` | `run`, `estimate`, `snap`, `soul` | `path` (default) or `size-desc` (largest static corpora first to preserve prefix cache) |
| `--attach FILE ...` | `run`, `estimate`, `codex` | Images (`.png`, `.jpg`, `.webp`, `.gif`) or PDFs (PDFs on `run`/`estimate` via `openrouter`/`subq`; images only on `codex`) |
| `--model ALIAS\|ID` | `run`, `estimate`, `codex`, `codex-batch`, `snap`, `soul` | Model alias or ID (`savant-1.4` requires `--via subq`) |
| `--reasoning EFFORT` | `run`, `estimate`, `codex`, `codex-batch` | `minimal`, `low`, `medium`, `high`, `xhigh`, `max` (`none` rejected; `codex` defaults high/max profiles to `medium` on OpenRouter) |
| `--answer-tokens N` | `run`, `estimate` | Visible answer token target (`>= 1`) |
| `--reasoning-tokens N` | `run`, `estimate` | Replaces default reasoning allowance for `effort` and adds to `answer_tokens` (capped at 32,768 on OpenRouter) |
| `--schema FILE` | `run`, `estimate`, `codex`, `codex-batch` | Strict `json_schema` output (two-stage by default on `codex`/`codex-batch`; `--raw-codex-schema` opts out) |
| `--session FILE` | `run`, `estimate` | Multi-turn Savant message history (`0o600`, scanned for egress) |
| `--approved-usd N` | `run`, `estimate`, `codex`, `codex-batch`, `snap`, `soul` | Explicit spend ceiling approval above gate (also fallback live cap on persisted `codex`/`codex-batch`) |
| `--allow PATH ...` | `run`, `estimate`, `codex`, `codex-batch`, `snap`, `soul` | Exempt named files from secret regexes (never exempts denied emails) |
| `--redact` | `run`, `estimate`, `codex`, `codex-batch`, `snap`, `soul` | Replace denied email addresses in text payloads with `[email]` (on `codex`/`codex-batch`: `<brief>`, `<persona>`, and Stage 2 report) |
| `--allow-large` / `--max-file-mb N` | `run`, `estimate`, `codex`, `snap`, `soul` | Override default 8 MB per-file cap |
| `--via openrouter\|subq\|baseten\|anyrouter` | all network commands | Force provider route (auto-detects `openrouter -> subq -> baseten -> anyrouter`; `codex`/`codex-batch`/`snap`/`soul` require `openrouter` or `subq`) |
| `--cd DIR` / `--sandbox MODE` / `--worktree` | `codex`, `codex-batch` | Working directory (checked against credentials dirs), sandbox (`read-only` default; `workspace-write` for `builder` or `--worktree`), or isolated Git worktree |
| `--max-usd N` / `--resume ID` / `--ephemeral` | `codex` | Live session-log spend cap (stops process group at cap and logs spend), incremental thread resume, or opt-out ephemeral run |
| `--max-tool-tokens N` / `--min-commands N` / `--est-calls N` / `--est-growth-tokens N` | `codex`, `codex-batch` | Codex `tool_output_token_limit` (default `2500`), minimum shell commands for `ok`, and triangular growth call/token estimate |
| `--brief` / `--brief-file` / `--out-dir` / `--parallel N` / `--total-usd N` / `--per-item-usd N` / `--coverage-key K` / `--no-coverage-check` | `codex-batch` | Brief text/file, output dir (required with `--resume`), parallel workers (default `3`), shared live batch cap, per-packet cap, and JSON packet item coverage check |
| `--estimate` / `--timeout SEC` | `codex`, `codex-batch`, `snap`, `soul` (`--timeout` also on `run`) | Quote cost without sending; wall-clock/socket idle timeout in seconds |
| `--soul-id ID` / `--soul-session FILE` | `soul`, `soul-status`, `soul-reset` | Named soul state under `~/.claude/data/subq-orchestrator/souls/` or custom path |
| `--blueprint FILE.py` | `soul` | Custom Python Open Souls blueprint |
| `--process NAME` / `--scene SCENE` | `soul` | Force MentalProcess entry state or scene framing |
| `--trace` / `--no-subprocesses` | `soul` | Print inner monologue/Snap gates to stderr; skip background subprocesses |
| `--out FILE` / `--quiet` / `--json` | `run`, `codex`, `codex-batch`, `snap`, `soul` | Output file path, quiet stdout (`run`/`codex`/`codex-batch`/`soul`), or JSON output (`snap`/`soul`) |

## Safeguards

- **Cost Gate**: Quotes worst-case ceiling before sending. Enforces `$0.00` gate whenever `.claude/rules/paid-api-spend.md` sits in or above CWD, `--cd`, or any `--context`/`--out` path, `$0.50` default per-call gate elsewhere, and `$10.00` daily ceiling (`fcntl`-locked against `ledger.jsonl`). Rejects `NaN`/`inf`/negative numbers.
- **Egress Guard**: Blocks `.env*`, `.envrc`, `auth.json`, `credentials*`, SSH keys, private keys, API key patterns, and denied email addresses across packed files, briefs, schemas (raw + decoded), sessions (including embedded PDFs/images), Snap questions, soul states, `codex` steering files (`AGENTS.md`, `AGENTS.override.md`, `CLAUDE.md`) and focus paths, and decompressed PDF/image attachment streams. Confines walked symlinks strictly inside their `--context` root.
- **Private Permissions**: Writes `~/.claude/data/subq-orchestrator/` (`0o700`) and all outputs, manifests, model caches, sessions, and soul states atomically with mode `0o600`.
- **Citation Verification**: Checks every `[path:Lx-Ly] "exact quote"` outside fenced code blocks against the SHA-256 manifest, supporting unique suffix paths, chained ellipses, and code-escaped quotes (`\"`, `\\`, `\|`).
- **Exit Codes**: `0` ok · `1` API/stream/batch-packet error · `2` usage error · `3` cost gate or live spend cap (`--max-usd`/`--total-usd`/`daily_ceiling_usd`) · `4` empty/truncated (`finish=length`) or insufficient tool commands (`--min-commands`) · `5` egress guard · `6` unexpected model family · `128+N` interrupted by signal `N` (partial spend recorded in ledger).

## Empirical Calibration Notes (2026-12-25 Live Probe on `openrouter.ai/api/v1`)

- **OpenRouter Savant 1.5 (`subquadratic/subq-savant-1.5`)**: Supports all 6 `reasoning.effort` values (`minimal`..`max`), `"provider": {"data_collection": "deny"}`, strict `json_schema`, SSE `include_usage` with exact `usage.cost`, native PDFs (`plugins: [{"id": "file-parser", "pdf": {"engine": "native"}}]`), and `supports_implicit_caching: true`, with a **32,768-token combined reasoning+answer cap**.
- **OpenRouter Snap 1.3 (`subquadratic/subq-snap-1.3`)**: Uses `POST /api/v1/decisions` (1–256 questions, 393,216-token context, `$0` output) and returns `usage.cost` plus body `id` (`gen-dec-...`).
- **Direct SubQ fallback (`--via subq`)**: Measured 99.1% automatic prefix caching (`3328 / 3358` tokens) and ~1,800s SSE reverse-proxy limit; strips occasional `"No reasoning for this answer was recorded."` proxy notices automatically.

## Configuration

Optional `config.json` in the skill root (or via `SUBQ_ORCH_CONFIG`):

```json
{
  "gate_usd": 0.50,
  "daily_ceiling_usd": 10.00,
  "max_file_mb": 8.0,
  "egress_denylist": [],
  "provider_priority": ["openrouter", "subq", "baseten", "anyrouter"]
}
```

## Tests

```bash
uv run python3 -m unittest discover -s ~/.claude/skills/subq-orchestrator/scripts/tests -v
```
