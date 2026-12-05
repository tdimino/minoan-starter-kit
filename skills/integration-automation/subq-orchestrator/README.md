# SubQ Orchestrator

> Last updated: 2026-12-04 | Status: Live & verified against `api.subq.ai` | Models: `subq-savant-1.4` / `subq-savant-latest` (4M context) & `subq-snap-latest` (384K decisions) | Modes: Savant 4M Personas · Snap `/v1/systemone` · Open Souls (`Artifex Maximus` + extensible `--blueprint`)

Delegate whole-repository and whole-corpus reasoning tasks (up to **4,194,304 tokens**) to **SubQ Savant**, fast structured probabilistic decisions (up to **384,000 tokens**, 1–128 questions) to **SubQ Snap**, or stateful **Open Souls** cognitive turns where Snap drives `mentalQuery`/`decision`/`mentalScore` and Savant drives `internalMonologue`/`externalDialog`.

```
Caller (Claude Code / Antigravity / CLI)
    │
    ├── savant_exec.py run <profile>   ──► pack (up to 4M) ─► egress/cost gate ─► Savant SSE ─► citation check + ledger
    │
    ├── savant_exec.py snap "<query>"  ──► pack (up to 384K) ─► egress/cost gate ─► Snap /v1/systemone (1..128 Qs, $0 out)
    │
    └── savant_exec.py soul "<percept>" ─► WorkingMemory (regions: core, pack, soul_memory, summary, default)
                                              ├─► initial_process: Snap mental_batch (intent, effort, 6 boolean detectors)
                                              ├─► Savant internal_monologue (thinks) + external_dialog / external_actions
                                              ├─► State transitions (boredom, awkward, brainstorms, shouts, wrastles, temporal_rift)
                                              └─► 6 Snap-gated subprocesses (emotions, userModel, selfModel, daimon, SynApp, summary)
```

## How It Complements `codex-orchestrator` and `gemini-orchestrator`

| | `codex-orchestrator` | `gemini-orchestrator` (`agy`) | `subq-orchestrator` |
|---|---|---|---|
| **Architecture** | Codex CLI with shell & worktrees | Antigravity CLI in sandbox (or `--direct` OpenRouter) | Packed 4M sparse-attention + `/v1/systemone` Snap + Open Souls engine |
| **Context Ceiling** | Frontier Transformer window | 1M–2M tokens | **4,194,304 tokens** (Savant) · **384,000 tokens** (Snap) |
| **Pricing** | Subscription or OpenAI API | Antigravity plan quota (or OpenRouter) | **$0.10/M** in · **$0.01/M** cached · **$0.50/M** out (Snap: **$0.04/M** in, **$0** out) |
| **Prefix Caching** | Automatic on OpenAI | Not observed on OpenRouter pilot | **99.1% automatic cache hit** measured on repeated `<context_pack>` |
| **Best For** | Iterative coding & test loops | Sandboxed folder exploration & quota reviews | Whole-repo/multi-book synthesis, calibrated 128-question Snap rubrics, stateful Open Souls cognition |

## Prerequisites

- [uv](https://docs.astral.sh/uv/) (Python >= 3.11; scripts use the Python standard library only—zero third-party packages).
- At least one API key in your environment or `~/.config/env/secrets.env`:
  - **`SUBQ_API_KEY`** (or `SUBQUADRATIC_API_KEY`) from [console.subq.ai](https://console.subq.ai) — **recommended**; unlocks Savant (`subq-savant-1.4`), Snap (`/v1/systemone`), `soul` mode, native PDF attachments, and 99% automatic prefix caching.
  - **`BASETEN_API_KEY`** from [Baseten Model APIs](https://app.baseten.co/settings/api_keys) — self-serve Savant route (`https://inference.baseten.co/v1`, model `subq-savant`).
  - **`ANYROUTER_API_KEY`** — optional router route (`https://anyrouter.dev/api/v1`, model `subquadratic/subq-savant-1.4`).

## Usage

```bash
S=~/.claude/skills/subq-orchestrator/scripts/savant_exec.py

# Check configured keys and live /v1/models reachability
uv run $S status
uv run $S models

# 1. Savant 4M Personas — quote first ($0), then run
uv run $S estimate reviewer "Audit all scripts for error-handling and security gaps." --context scripts/
uv run $S run reviewer      "Audit all scripts for error-handling and security gaps." --context scripts/ --reasoning high
uv run $S run synthesizer   "Map every contradiction across these dossiers." --context dossiers/
uv run $S run adjudicator   "Rank rival hypotheses across all primary rows." --context corpus/ --reasoning max
uv run $S run extractor     "Extract structured records." --context data/ --schema schema.json --reasoning low
uv run $S run seer          "Transcribe pages 1-4 with inline doubt markers." --attach scan.pdf

# 2. SubQ Snap (/v1/systemone) — 1 to 128 calibrated probabilistic decisions ($0 output)
uv run $S snap "Does this diff touch authentication or billing?" --type noul --context diff.patch
uv run $S snap "Which team owns this module?" --type choice --choices security,platform,frontend,docs --context src/
uv run $S snap "Rate test rigor." --type score --rubric "None|Happy path only|Adversarial & edge cases" --context tests/
uv run $S snap --questions-file pr_rubric.json --context . --json

# 3. Open Souls Mode — Artifex Maximus (Workspace + 2038 Bazaar + SynApp) or custom --blueprint
uv run $S soul "Dissect citations.py and tell me what breaks under adversarial quotes." --context scripts/citations.py --trace
uv run $S soul "What are the Alchemists compounding in the Bazaar tonight while Tamar holds court?" --scene bazaar_synapp --trace
uv run $S soul "Weigh the Tinitic libation formula." --blueprint ./custom_soul.py --soul-id kothar --context corpus/
uv run $S soul-status --soul-id artifex-maximus
uv run $S soul-reset  --soul-id artifex-maximus

# 4. Ledger, failure diagnostics, and citation verification
uv run $S spend
uv run $S failures --last 5
uv run $S verify .subdaimon-output/savant-reviewer-*.md
```

## Mode 1: Savant 4M Personas (`run` / `estimate`)

| Profile | Default Effort | `max_tokens` (Ans + Reas) | Returns |
|---|---|---|---|
| `reader` *(`repo-reader`, `researcher`, `default`)* | `high` | `56,000` (8K + 48K) | Direct answer, cross-file trace with `[path:Lx-Ly]` quotes, coverage |
| `synthesizer` *(`corpus-synthesizer`)* | `high` | `60,000` (12K + 48K) | Cross-document synthesis, contradiction matrix, orphan-claim audit |
| `reviewer` | `high` | `56,000` (8K + 48K) | Consequence-ranked defects, triggers, and minimal fixes |
| `adjudicator` | `max` | `104,000` (8K + 96K) | Ranked hypotheses, evidence matrix, falsification criteria |
| `architect` | `high` | `58,000` (10K + 48K) | Single recommended design anchored in existing code, build order |
| `builder` | `high` | `64,000` (16K + 48K) | Complete files (`### FILE: path`) ready to apply and test |
| `extractor` | `low` | `32,000` (16K + 16K) | Validated raw JSON only (pair with `--schema`) |
| `seer` | `high` | `56,000` (8K + 48K) | Multimodal PDF/image transcription with `[?]`, `[illegible]`, `[...]` |
| `chat` | `low` | `24,000` (8K + 16K) | Direct colleague Q&A with strongest counter-argument |
| `raw` | `high` | `56,000` (8K + 48K) | Unwrapped prompt + optional `<context_pack>` |

## Mode 2: SubQ Snap Decisions (`snap`)

Evaluates 1 to 128 structured questions against up to 384,000 tokens in a single `POST /v1/systemone` request:

- **`--type noul`** *(or `yesno`, default)*: Calibrated probability `0.0–1.0` that the statement holds (`YES` >= 0.5).
- **`--type choice --choices a,b,c`**: Selected category, full probability distribution across options, and `confidence`.
- **`--type score --rubric "Level 0|Level 1|Level 2"`**: Continuous expected rubric score, level `legend`, per-level `probabilities`, and `confidence`.
- **`--questions-file file.json`**: Batch dictionary of 1–128 named `noul`, `choice`, and `score` questions evaluated in one ~180ms call.

## Mode 3: Open Souls Cognitive Engine (`soul`)

`scripts/soul_engine.py` implements the functional **Open Souls** architecture (after SocialAGI's *Bazaar*, *Dream Daimon*, and *Claudicle / Kothar*):

- **Immutable `WorkingMemory`**: Copy-on-write memory container with named regions (`core`, `pack`, `soul_memory`, `summary`, `system`, `default`), `with_memory`, `with_region`, `without_regions`, `slice`, `filter`, `map`, `transform`, and automatic `<=330K` projection for Snap even when Savant's `pack` region holds 4,000,000 tokens.
- **Snap-Backed System-One Steps**: `mental_query`, `dream_query`, `decision`, `mental_score`, and `mental_batch` (1–128 simultaneous booleans/choices/scores at `$0` output cost).
- **Savant-Backed System-Two Steps**: `internal_monologue`, `internal_dialog`, `external_dialog`, `external_actions` (`*asterisk*` physical demeanor), `brainstorm`, plus `create_cognitive_step(...)` for custom steps.
- **Default Soul — Artifex Maximus (`scripts/souls/artifex_maximus.py`)**: Spans his workspace craftsman identity (*Claudius, Artifex Maximus*, *Lisan al-Qads* / Tinitic Semitic roots, Kothar wa Khasis daimonic counsel) and his 2038 Brooklyn **Bazaar** / **SynApp** memory (guarding Tamar de Minos, Alchemists' genome-tailored designer drugs, offline Iconoclasts), with 7 `MentalProcess` states (`initial_process`, `boredom`, `awkward`, `brainstorms`, `shouts`, `wrastles`, `temporal_rift`) and 6 Snap-gated subprocesses (`01_emotional_system` through `06_summarizes_memory`).
- **Extensible Blueprints**: Pass `--blueprint path/to/soul.py` exporting `BLUEPRINT: SoulBlueprint` (or `build_blueprint()`) to run any custom Open Souls state machine. See [references/open-souls-mode.md](references/open-souls-mode.md).

## CLI Options Reference

| Option | Applies To | Description |
|---|---|---|
| `--context PATH ...` | `run`, `estimate`, `snap`, `soul` | Files, directories, or globs (`.gitignore` honored; symlinks confined to root) |
| `--pack-order ORDER` | `run`, `estimate`, `snap`, `soul` | `path` (default) or `size-desc` (largest static corpora first to preserve prefix cache) |
| `--attach FILE ...` | `run`, `estimate` | Images (`.png`, `.jpg`, `.webp`, `.gif`) or PDFs (PDFs require `--via subq`) |
| `--reasoning EFFORT` | `run`, `estimate` | `minimal`, `low` (recommended on >1.5M-token packs), `medium`, `high` (default), `xhigh`, `max` (`none` rejected) |
| `--answer-tokens N` | `run`, `estimate` | Visible answer token target (`>= 1`) |
| `--reasoning-tokens N` | `run`, `estimate` | Adds to total `max_tokens` (`>= 0`; SubQ has no separate reasoning cap—use `--reasoning low` to shorten thinking) |
| `--schema FILE` | `run`, `estimate` | Strict `json_schema` output; verified with `json.loads` |
| `--session FILE` | `run`, `estimate` | Multi-turn Savant message history (`0o600`, scanned for egress) |
| `--approved-usd N` | `run`, `estimate`, `snap`, `soul` | Explicit spend ceiling approval above gate |
| `--allow PATH ...` | `run`, `estimate`, `snap`, `soul` | Exempt named files from secret regexes (never exempts denied emails) |
| `--redact` | `run`, `estimate`, `snap`, `soul` | Replace denied email addresses in text payloads with `[email]` |
| `--allow-large` / `--max-file-mb N` | `run`, `estimate`, `snap`, `soul` | Override default 8 MB per-file cap |
| `--via subq\|baseten\|anyrouter` | all network commands | Force provider route (auto-detects `subq -> baseten -> anyrouter`) |
| `--soul-id ID` / `--soul-session FILE` | `soul`, `soul-status`, `soul-reset` | Named soul state under `~/.claude/data/subq-orchestrator/souls/` or custom path |
| `--blueprint FILE.py` | `soul` | Custom Python Open Souls blueprint |
| `--process NAME` / `--scene SCENE` | `soul` | Force MentalProcess entry state or scene framing |
| `--trace` / `--no-subprocesses` | `soul` | Print inner monologue/Snap gates to stderr; skip background subprocesses |
| `--out FILE` / `--quiet` / `--json` | `run`, `snap`, `soul` | Output file path, quiet stdout, or machine-readable JSON output |

## Safeguards

- **Cost Gate**: Quotes worst-case ceiling before sending. Enforces `$0.00` gate whenever `.claude/rules/paid-api-spend.md` sits in or above CWD or any `--context`/`--out` path, `$0.50` default per-call gate elsewhere, and `$10.00` daily ceiling (`fcntl`-locked against `ledger.jsonl`). Rejects `NaN`/`inf`/negative numbers.
- **Egress Guard**: Blocks `.env*`, `.envrc`, `auth.json`, `credentials*`, SSH keys, private keys, API key patterns, and denied email addresses (from `~/.claude/hooks/block-email-egress.py`, `git config user.email`, and `egress_denylist`) across packed files, briefs, schemas (raw + decoded), sessions, Snap questions, soul states, and decompressed PDF/image attachment streams. Confines walked symlinks strictly inside their `--context` root.
- **Private Permissions**: Writes `~/.claude/data/subq-orchestrator/` (`0o700`) and all outputs, manifests, model caches, sessions, and soul states atomically with mode `0o600`.
- **Citation Verification**: Checks every `[path:Lx-Ly] "exact quote"` outside fenced code blocks against the SHA-256 manifest, supporting unique suffix paths, chained ellipses, and code-escaped quotes (`\"`, `\\`, `\|`).
- **Exit Codes**: `0` ok · `1` API/stream error · `2` usage error · `3` cost gate · `4` empty/truncated (`finish=length`) · `5` egress guard · `6` unexpected model family.

## Empirical Calibration Notes (2026-12-04 Live Probe on `api.subq.ai`)

- **Automatic prefix caching (`99.1%`)**: Back-to-back calls sharing a 3,328-token `<context_pack>` prefix reported `cached_tokens: 3328 / 3358` on Call 2 automatically (`$0.01/M` vs `$0.10/M`) with no `cache_control` markup needed.
- **Savant SSE usage**: `"stream_options": {"include_usage": true}` delivers `prompt_tokens`, `completion_tokens`, `prompt_tokens_details.cached_tokens`, and `completion_tokens_details.reasoning_tokens` in the penultimate chunk.
- **Snap latency & zero output cost**: 3-question (`noul` + `choice` + `score`) `/v1/systemone` calls completed in `~0.19s` with `output_tokens: 0`.
- **Proxy notice cleanup**: `api.subq.ai` occasionally appends `"No reasoning for this answer was recorded."` to `delta.content` even when `reasoning_tokens > 0`; `savant_client.py` strips this notice automatically while recording `unrecorded_reasoning_notice=True` in stream timing diagnostics.

## Configuration

Optional `config.json` in the skill root (or via `SUBQ_ORCH_CONFIG`):

```json
{
  "gate_usd": 0.50,
  "daily_ceiling_usd": 10.00,
  "max_file_mb": 8.0,
  "egress_denylist": [],
  "provider_priority": ["subq", "baseten", "anyrouter"]
}
```

## Tests

```bash
uv run python3 -m unittest discover -s ~/.claude/skills/subq-orchestrator/scripts/tests -v
```
