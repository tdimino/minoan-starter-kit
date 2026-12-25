# Packing & Briefing Guide for SubQ Savant (4M) & Snap (384K)

## 1. Exploiting the 4M Sparse-Attention Window

On traditional Transformer APIs, packing more than 100K–200K tokens incurs quadratic latency, 2x pricing cliffs, and attention dilution—forcing aggressive pre-filtering. On SubQ Savant 1.5 via OpenRouter (`$0.10/M` list flat, `$0.01/M` cached; live promo rates overlaid automatically):

- **Pack whole subsystems or repositories, not isolated diffs.** A 500,000-token repository (~1.3 MB of source code) costs `$0.05` list on the first run and **`$0.005` (half a cent)** on every subsequent run via automatic implicit prefix caching.
- **Keep `--context` stable across follow-up questions.** Because `context_pack.py` sorts convention files (`CLAUDE.md`, `AGENTS.md`, `README.md`) first and all remaining paths deterministically before `<task>`, changing only `<brief>` preserves the entire prefix cache. Use `--pack-order size-desc` when small files change beside a large static corpus.
- **Budget reasoning effort for OpenRouter's 32,768-token output cap.** OpenRouter caps combined reasoning + visible answer at 32,768 tokens. Because Savant 1.5 is verbose at `high`/`max`, start with `--reasoning low` or `--reasoning medium` for broad repository questions and reserve `--via subq` for single-shot responses needing >32K combined output tokens.
- **Still pre-compute exact arithmetic or SQL aggregations locally.** Even with a 4M window, no LLM should count 10,000 rows by eye when `duckdb` or `python3` can pack a 40-line frequency table beside the primary rows.

## 2. Pre-Fetched Dossiers & Small Packet Sizing (Avoiding Tool-Loop Bloat)

In `codex` agent mode, each tool call resends the entire growing conversation history, so cost climbs **quadratically** ($O(N^2 \Delta)$) with the number of calls and output size. In a 12-item research packet where Savant runs 160–185 lookups, context grows from ~14K to ~240K–368K tokens—costing 20–50x more than a single packed call.

Follow this escalation ladder to minimize cost per item:

1. **Pre-run standard lookups locally for `$0` -> packed `run` (cheapest, ~$0.01–$0.03).** Write a short Python script to run the deterministic corpus/database/lexicon queries once, format compact evidence tables into a dossier, and pass that dossier to `savant_exec.py run adjudicator --context dossier/ --schema schema.json`. Single API call, zero polling, native strict JSON, automatic citation verification.
2. **Pre-fetched dossier -> short `codex` follow-up (when exploratory queries are still needed).** Hand Savant the pre-computed dossier so it only executes 5–20 targeted follow-up commands instead of 170 routine lookups.
3. **Keep `codex` / `codex-batch` packets to 5–6 items rather than 12.** Halving items per packet cuts call count roughly in half and quadratic context-resend cost by ~3–4x, lowering total cost *per item* while staying well inside `--max-usd`.

## 3. Writing High-Signal Briefs

1. **State the exact decision or artifact needed** (e.g., "List every caller of `resolveSubqAccessToken` that ignores null returns").
2. **Define project-specific invariants** if not already in a packed `CLAUDE.md`.
3. **Preserve independence on `adjudicator` and `reviewer` runs**: never telegraph a preferred verdict or another model's conclusion in the brief.

## 4. Combining Snap + Savant in Two-Stage Pipelines

Because SubQ Snap 1.3 evaluates up to **256 structured questions in a single `$0.04/M` request with `$0` output cost**, use Snap as a fast probabilistic gate or rubric scorer in front of (or after) Savant 1.5:

1. **Pre-triage (`snap` -> `run`)**: Run `snap` with a `choice` + `noul` rubric on a diff/dossier to decide whether it requires a `medium`-effort `adjudicator`/`reviewer` pass on OpenRouter (or `max`-effort with `--via subq`).
2. **Post-check (`run` -> `snap`)**: Score a generated plan, patch, or synthesis across 10–30 explicit quality criteria in a single `--questions-file` Snap call.
