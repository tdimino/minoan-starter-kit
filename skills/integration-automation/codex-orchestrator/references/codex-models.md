# Codex CLI Model Reference

Last updated: 2026-12-12

## Current Models

### Astra Family

Read from the Codex model catalog (`~/.codex/models_cache.json`, client 0.177.3) on 2026-12-12.

| Model | ID | Catalog default | Supported reasoning | Service tiers | Input |
|-------|----|-----------------|---------------------|---------------|-------|
| **GPT-6.3 Astra** | `gpt-6.3-astra` | `low` | `low`, `medium`, `high`, `xhigh`, `max`, `ultra`, `persistent` | `default`, `priority` | text, image, audio |
| GPT-6.2 Astra | `gpt-6.2-astra` | `low` | `low` to `ultra` | `default`, `priority` | text, image |
| GPT-6 Astra | `gpt-6-astra` | `medium` | `low` to `ultra` | `default`, `priority` | text, image |

GPT-6.3 Astra (released 2026-12-11) is the default in Codex's bundled model catalog from CLI 0.177.1 and the most capable option. It is rolling out to Plus, Pro, Business, Edu and Enterprise accounts. `codex-astra.sh` and `--astra` select it; `codex-astra.sh --astra-version 6.2|6` reaches the earlier two, which the catalog lists as previous generation.

What 6.3 changes for a subagent launch:

- **Needs Codex CLI 0.177.0 or later.** Third-party reports have an older CLI answering that the model "is not supported when using Codex with a ChatGPT account". Check `codex --version` first; an account the rollout has not reached, or a plan below Plus, can be refused too.
- **`persistent` reasoning** (6.3 only): Astra keeps working on one request, checking its progress and trying other approaches, for hours and sometimes more than a day. In the Responses API it is a beta with up to 24 hours per turn. It can use substantially more tokens on some tasks. `codex exec -c model_reasoning_effort='"persistent"'` is accepted on CLI 0.177.1 (probed 2026-12-12 with a one-line prompt, which returned at once); that shows the value is accepted, and a long run under `codex exec` has not been tried. The effort is fixed for the run. In the Codex app, Persistent mode is off until turned on in Settings; on supported models `/persistent` and `/goal` both turn it on, with no separate goal to manage.
- **Audio and video understanding** in the Responses API (`video_read` tool), rolling out in ChatGPT and Codex. The launchers attach images only (`--image`); `codex exec --help` on 0.177.1 lists no audio option.
- **Catalog default effort is `low`.** The launcher still defaults to `medium`, where OpenAI reports "the highest scores and the lowest cost per task across key benchmarks".
- **Priority tier** ("Fast") is 2x speed at increased usage.
- **Context**: 272,000 tokens by default, 872,000 maximum.
- **API price**: $8 input, $0.40 cached input, $40 output per million tokens, unchanged from 6.2. Plus, Pro and Business plans get 3x the 6.2 usage allowance.
- **Not on every provider**: Bedrock and Vertex AI lack `persistent`, Vertex lacks the priority tier, and both take text and image only.

```bash
codex-astra.sh reviewer "Review this patch"
codex-astra.sh architect "Design the migration" --reasoning max --service-tier priority
codex-astra.sh builder "Implement the plan" --reasoning ultra
codex-astra.sh builder "Port the app to Swift; done when the suite passes" --reasoning persistent
codex-astra.sh reviewer "Compare against the earlier model" --astra-version 6.2
codex-astra.sh list
```

Seven efforts and two tiers give 14 runtime permutations per persona on 6.3, and 12 on 6.2 and 6.

**Choosing an effort.** `ultra` delegates to subagents, so it suits work with independent parallel workstreams. `persistent` suits one long task with a clear goal and a stated definition of done, where trial and error pays: migrations, performance tuning, renders. Give it the outcome, the constraints and the stopping condition, and run it in the background, because a real task can hold the process for hours.

Sources: [Introducing GPT-6.3 Astra](https://openai.com/index/introducing-gpt-6-3-astra), [ChatGPT Learn: GPT-6.3 Astra](https://learn.chatgpt.com/docs/whats-new/gpt-63-astra), [openai/codex#67276](https://github.com/openai/codex/pull/67276), [API changelog](https://developers.openai.com/api/docs/changelog).

### Other GPT-6 Models in the Catalog

The same catalog lists `gpt-6.2-sol` (go-to coding model, 500k context), `gpt-6.1-terra`, `gpt-6.1-sol`, `gpt-6-sol` and `gpt-6-luna`, each with a priority tier. Pass any of them with `--model`. The persona defaults below still name the GPT-5.6 family, which the catalog now marks legacy.

### GPT-5.6 Family

| Model | ID | Released | ChatGPT Auth | API Key | Description |
|-------|----|----------|:---:|:---:|-------------|
| **GPT-5.6 Sol** | `gpt-5.6-sol` | Jul 9, 2026 | **Yes** (Plus+) | Yes | GPT-5.6 flagship, now legacy in the Codex catalog. Complex reasoning, agentic workflows, coding, cybersecurity. Supports `max` reasoning effort and `ultra` mode (subagent-driven). Default for all coding/planning profiles. |
| **GPT-5.6 Terra** | `gpt-5.6-terra` | Jul 9, 2026 | **Yes** (all tiers) | Yes | Balanced everyday model. GPT-5.5-class performance at half the cost. Default for Free/Go ChatGPT users in Codex. |
| **GPT-5.6 Luna** | `gpt-5.6-luna` | Jul 9, 2026 | **Yes** (Plus+) | Yes | Fastest and most cost-efficient. Chatbots, classification, real-time responses, high-throughput pipelines. |

> **ChatGPT account tiers:** Free and Go users get **Terra only** in ChatGPT Work and Codex. Plus, Pro, Business, and Enterprise users can select Sol, Terra, or Luna. All models available with `OPENAI_API_KEY`.

> **API alias:** `gpt-5.6` routes to **Sol**, not Terra or Luna. Always use the full model ID (`gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`) to avoid ambiguity.

> **New capabilities:** GPT-5.6 introduces `max` reasoning effort (above `high`) and `ultra` mode, which coordinates multiple subagents across parallel workstreams for complex tasks. Ultra is enabled via `--reasoning ultra` or `model_reasoning_effort = "ultra"` in config. Within GPT-5.6 it is Sol and Terra only; every GPT-6 Astra, Sol and Terra has it.

> **Sol Fast pricing:** Sol Fast is the same model ID (`gpt-5.6-sol`) accessed at a higher throughput tier (up to 750 tokens/sec) with separate pricing ($12.50/$75.00 per M tokens). Availability depends on API plan tier.

#### GPT-5.6 Pricing

| Model | Input | Output | Cached Input |
|-------|-------|--------|-------------|
| Sol | $5.00/M | $30.00/M | $0.50/M |
| Sol Fast | $12.50/M | $75.00/M | — |
| Terra | $2.50/M | $15.00/M | $0.25/M |
| Luna | $1.00/M | $6.00/M | $0.10/M |

Long-context pricing (all tiers including Sol): 2x the short-context input/output rates.

### GPT-5.5 Family

| Model | ID | Released | ChatGPT Auth | API Key | Description |
|-------|----|----------|:---:|:---:|-------------|
| **GPT-5.5** | `gpt-5.5` | Apr 23, 2026 | **Yes** | Yes | Previous flagship. 2M context, agentic workflows, more token-efficient than 5.4. |
| **GPT-5.5 Pro** | `gpt-5.5-pro` | Apr 23, 2026 | **No** | Yes | Iterative research partner variant. Deeper reasoning. Pro/Business/Enterprise + API key. |
| **GPT-5 Mini** | `gpt-5-mini` | Mar 2026 | **No** | Yes | Cost-optimized. Requires API key auth. |
| **GPT-5 Nano** | `gpt-5-nano` | Mar 2026 | **No** | Yes | High-throughput. Requires API key auth. |

> **ChatGPT account limitation:** `gpt-5.5` and legacy models (`gpt-5.4`, `gpt-5.3-codex`, `gpt-5.2`) work with ChatGPT-authenticated Codex sessions. GPT-5.6 models are also available via ChatGPT auth (see above). `gpt-5.5-pro`, `gpt-5-mini`, and `gpt-5-nano` require `OPENAI_API_KEY` (API billing).

> **API pricing:** GPT-5.5 is priced at approximately 2x GPT-5.4's per-token rate. GPT-5.5 Pro is higher still. However, GPT-5.5 uses significantly fewer tokens to complete equivalent tasks, partially offsetting the price increase.

## Previous Generation

These models still work but are superseded by the GPT-5.5+ families.

| Model | ID | Released | Description |
|-------|----|----------|-------------|
| **GPT-5.4** | `gpt-5.4` | Mar 2026 | Previous flagship. 1M+ context, native compaction. |
| **GPT-5.4 Pro** | `gpt-5.4-pro` | Mar 2026 | Previous deeper reasoning variant. |
| **GPT-5.3-Codex** | `gpt-5.3-codex` | Feb 5, 2026 | Previous coding SOTA. 25% faster than 5.2. SWE-Bench Pro 56.8%. |
| **GPT-5.3-Codex Spark** | `gpt-5.3-codex-spark` | Feb 5, 2026 | Lightweight variant of 5.3. Near-instant responses. Pro subscribers only. |
| **GPT-5.2** | `gpt-5.2` | Dec 2025 | Deeper single-pass reasoning. |

## Deprecated Models

These model IDs no longer work with Codex CLI. Use the current equivalents above.

| Deprecated ID | Era | Replaced By |
|---------------|-----|-------------|
| `o3` | Mid-2025 | `gpt-5.4` |
| `o3-mini` | Mid-2025 | `gpt-5-mini` |
| `o4-mini` | Late 2025 | `gpt-5-mini` |
| `codex-mini` | Early 2025 | `gpt-5-mini` |
| `codex-5.2` | Alias | `gpt-5.2` |
| `gpt-5.1-codex-mini` | Oct 2025 | `gpt-5-mini` |
| `gpt-5.1-codex-max` | Oct 2025 | `gpt-5.4` |

## Reasoning Effort Levels

Reasoning effort controls how much "thinking" the model does before responding. Higher effort = deeper reasoning but slower and more expensive.

| Level | CLI Value | Use Case |
|-------|-----------|----------|
| None | `none` | Lowest latency, no chain-of-thought (GPT-5.2+ only) |
| Minimal | `minimal` | Trivial lookups, status checks |
| Low | `low` | Simple reads, formatting |
| Medium | `medium` | Research, read-only Q&A (speed/quality balance) |
| High | `high` | Default for most coding and planning tasks |
| Max | `max` | Deepest single-agent reasoning on supported models. Use for the hardest problems. |
| Ultra | `ultra` | Maximum reasoning with automatic task delegation on supported models. |
| Persistent | `persistent` | GPT-6.3 Astra only. Keeps working on one long task for hours; can use substantially more tokens. |

> **`xhigh`:** a regular level between `high` and `max` on every GPT-6 model. On GPT-5.5 and GPT-5.6 it is a holdover from GPT-5.3-Codex, where `high` reaches the same depth.

**Model compatibility:** Reasoning effort is supported on GPT-5.x+ and o-series models only. GPT-4.x models (gpt-4.1, gpt-4o, etc.) reject the parameter.

Source: [Codex Config Reference](https://developers.openai.com/codex/config-reference) — `model_reasoning_effort` key.

### How to Set Reasoning Effort

In `~/.codex/config.toml`:

```toml
model = "gpt-5.6-sol"
model_reasoning_effort = "high"
```

Per-invocation via codex-orchestrator:

```bash
codex-exec.sh builder "task" --reasoning max
codex-exec.sh planner "task" --reasoning high
```

Raw Codex CLI:

```bash
codex --config model_reasoning_effort='"max"'
codex -c model_reasoning_effort='"max"'
```

### Plan Mode Reasoning

Codex has a separate `plan_mode_reasoning_effort` config key. When unset, Plan mode defaults to `medium`. This is independent of `model_reasoning_effort`.

```toml
plan_mode_reasoning_effort = "high"
```

## Configuration

Default model is set in `~/.codex/config.toml`:

```toml
model = "gpt-5.6-sol"
```

Override per-invocation with `--model` and `--reasoning`:

```bash
codex exec --model gpt-5.6-luna "Quick review of auth.ts"
codex exec --model gpt-5.6-sol "Design the caching architecture" --reasoning max
codex exec --model gpt-5.5 "Use previous flagship for comparison"
```

Both `codex-orchestrator` and `codex-cto` skills pass `--model` and `-c model_reasoning_effort` through to `codex exec`. Any model ID that Codex CLI accepts will work.

For service-tier selection, the public launcher values are `default` and `priority`. The orchestrator maps them to Codex CLI config values `service_tier="default"` and `service_tier="fast"`; Codex maps `fast` to the request/API value `priority`.

## Selection Guide

| Task | Model (ChatGPT auth) | Model (API key) | Reasoning | Why |
|------|---------------------|-----------------|-----------|-----|
| Coding subagents (builder, reviewer, debugger, etc.) | `gpt-5.6-sol` | `gpt-5.6-sol` | `high` | Flagship agentic coding, strongest single-agent performance |
| Planning subagents (planner, architect) | `gpt-5.6-sol` | `gpt-5.6-sol` | `high` | Complex reasoning, long-horizon planning |
| Research subagent (researcher) | `gpt-5.6-sol` | `gpt-5.6-sol` | `medium` | Large context analysis, speed/quality balance |
| Adjudication subagent (adjudicator) | `gpt-5.6-sol` | `gpt-5.6-sol` | `high` | Rival-hypothesis weighing, evidence ranking |
| Quick reads, fast iteration | `gpt-5.6-terra` | `gpt-5.6-luna` | `medium` | ChatGPT: balanced tier; API: cheapest option |
| Chat (open-ended) | `gpt-5.6-terra` | `gpt-5.6-terra` | `medium` | Everyday conversation, cost-efficient |
| CTO planning (codex-cto) | `gpt-5.6-sol` | `gpt-5.6-sol` | `high` | Architectural decomposition |
| CTO review (codex-cto) | `gpt-5.6-sol` | `gpt-5.6-sol` | `high` | Diff analysis and acceptance criteria |
| Hardest problems (complex bugs, architecture) | `gpt-6.3-astra` | `gpt-6.3-astra` (CLI only here) | `max` | Most capable model at maximum depth: `codex-astra.sh <profile> "task" --reasoning max` |
| One long task with a clear finish line | `gpt-6.3-astra` | — | `persistent` | Keeps iterating for hours; run in the background |
