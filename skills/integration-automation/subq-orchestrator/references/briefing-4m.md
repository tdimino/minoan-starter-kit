# Packing & Briefing Guide for SubQ Savant (4M) & Snap (384K)

## 1. Exploiting the 4M Sparse-Attention Window

On traditional Transformer APIs, packing more than 100K–200K tokens incurs quadratic latency, 2x pricing cliffs, and attention dilution—forcing aggressive pre-filtering. On SubQ Savant (`$0.10/M` flat, `$0.01/M` cached):

- **Pack whole subsystems or repositories, not isolated diffs.** A 500,000-token repository (~1.3 MB of source code) costs `$0.05` on the first run and **`$0.005` (half a cent)** on every subsequent run via automatic prefix caching.
- **Keep `--context` stable across follow-up questions.** Because `context_pack.py` sorts convention files (`CLAUDE.md`, `AGENTS.md`, `README.md`) first and all remaining paths deterministically before `<task>`, changing only `<brief>` preserves the entire prefix cache.
- **Still pre-compute exact arithmetic or SQL aggregations locally.** Even with a 4M window, no LLM should count 10,000 rows by eye when `duckdb` or `python3` can pack a 40-line frequency table beside the primary rows.

## 2. Writing High-Signal Briefs

1. **State the exact decision or artifact needed** (e.g., "List every caller of `resolveSubqAccessToken` that ignores null returns").
2. **Define project-specific invariants** if not already in a packed `CLAUDE.md`.
3. **Preserve independence on `adjudicator` and `reviewer` runs**: never telegraph your preferred verdict or another model's conclusion in the brief.

## 3. Combining Snap + Savant in Two-Stage Pipelines

Because SubQ Snap evaluates up to **128 structured questions in a single `$0.04/M` request with `$0` output cost**, use Snap as a fast probabilistic gate or rubric scorer in front of (or after) Savant:

1. **Pre-triage (`snap` -> `run`)**: Run `snap` with a `choice` + `noul` rubric on a diff/dossier to decide whether it requires a `max`-effort `adjudicator`/`reviewer` pass.
2. **Post-check (`run` -> `snap`)**: Score a generated plan, patch, or synthesis across 10–30 explicit quality criteria in a single `--questions-file` Snap call.
