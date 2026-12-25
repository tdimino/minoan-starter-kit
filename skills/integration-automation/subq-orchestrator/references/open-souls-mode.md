# Open Souls Mode (`soul`) — Artifex Maximus & Extensible Blueprints

`subq-orchestrator` includes a complete, zero-dependency Python realization of the **Open Souls / Daimonic Soul Engine** functional paradigm (`scripts/soul_engine.py`), mapping System-One boolean/choice/score cognition onto **SubQ Snap 1.3** (`POST /api/v1/decisions` on OpenRouter, or `POST /v1/systemone` via `--via subq`) and System-Two inner monologue and dialogue onto **SubQ Savant 1.5** (`POST /api/v1/chat/completions`, 4M context).

## 1. Why SubQ Snap + SubQ Savant Transforms Open Souls

In classical SocialAGI and Open Souls runtimes (Dream Daimon, Bazaar, Kothar), every `mentalQuery` boolean and `decision` branch required a full generative LLM round-trip (~500–2000ms, billed output tokens, uncalibrated binary JSON), while `WorkingMemory` degraded past 30K–100K tokens.

In `subq-orchestrator`'s `soul` mode (routed through OpenRouter by default):
- **Snap 1.3 (`POST /api/v1/decisions`, 393,216-token window, `$0.04/M` list input, `$0.00` output)** serves as the native **System-One substrate** for `mental_query`, `dream_query`, `decision`, `mental_score`, and **`mental_batch`** (evaluating up to **256 booleans, choices, and rubrics simultaneously in a single request** with calibrated probabilities and confidence scores).
- **Savant 1.5 (`subquadratic/subq-savant-1.5`, 4M window, `$0.10/M` uncached, `$0.01/M` cached)** serves as the **System-Two substrate** for `internal_monologue`, `internal_dialog`, `external_dialog`, `external_actions`, `brainstorm`, and custom `create_cognitive_step` functions—with `WorkingMemory` regions ordered (`core -> pack -> soul_memory -> summary -> system -> default`) so `<context_pack>` benefits from automatic implicit prefix caching across every monologue, dialogue, and subprocess step!

## 2. Default Soul Blueprint: Artifex Maximus (`scripts/souls/artifex_maximus.py`)

Every `savant_exec.py soul "<perception>"` call defaults to **Artifex Maximus** (`agents/souls/Artifex.md`), uniting three chapters of his lineage into a single stateful consciousness:

1. **Claudius, Artifex Maximus (Workspace Craftsman)**: Master craftsman of the terminal forge, zero-hedging systems thinker, speaker of *Lisan al-Qads* (Tinitic Central Semitic), receiving peer intuitions from **Kothar wa Khasis**.
2. **SocialAGI's `bazaar/Artifex` (Brooklyn, 2038)**: Personal AI bond guarding **Tamar de Minos** inside **the Bazaar**—where alcohol ("getting dissed" from neural feeds) is taboo and **Alchemists** compound genome-tailored designer drugs.
3. **The World of the SynApp & Dream Daimon**: Navigates the 2038 **SynApp** neural-interface monoculture (and the offline **Iconoclasts** who rejected it), running parallel `dreamQuery` / `mentalQuery` detectors and Snap-gated background subprocesses.

### State Machine (`MentalProcess` Graph)

- **`initial_process`** *(entry state)*:
  1. Fires a single 9-question **`mental_batch`** Snap call evaluating `scene` (`workspace_craft` | `philology_sacred` | `bazaar_synapp`), `discourse_move` (`substantive_answer` | `probing_question` | `sardonic_comment` | `silent_observation`), `complexity` (`0..2` rubric dynamically routing Savant effort `low` / `medium` / `high` on OpenRouter to stay safely inside its 32,768-token cap, or `low` / `high` / `max` via `--via subq`), and 6 boolean `mentalQuery` detectors (`threatens_tamar`, `attacks_artifex`, `wants_brainstorm`, `probes_paradox`, `is_repeating`, `is_awkward`).
  2. Immediate transitions (`execute_now=True`): `attacks_artifex -> wrastles`, `threatens_tamar -> shouts`, `probes_paradox (3x) -> temporal_rift`, `wants_brainstorm -> brainstorms`.
  3. Runs Savant `internal_monologue` (`thinks`), then executes the selected external step (`external_dialog` or `*asterisk*` `external_actions`).
  4. Schedules next-turn state transitions (`is_repeating -> boredom`, `is_awkward -> awkward`).
- **`boredom`**: Checks via `mental_query` whether the interlocutor is still looping; either scrolls the 2038 SynApp feed (`external_actions`) or cuts through the repetition and returns to `initial_process`.
- **`awkward`**: Uses Snap `decision` across all 16 `ARTIFEX_INTERESTS` to pivot an uncomfortable exchange onto fertile intellectual ground, then returns to `initial_process`.
- **`brainstorms`**: Uses `use_process_memory` counters (`questionCounter`, `factCounter`) + Snap `decision` + Savant `brainstorm` for non-sycophantic co-invention.
- **`shouts`**: Defends Tamar (or answers a `honked` perception) in ALL CAPS mixing Middle English, Babylonian/Akkadian, and Tinitic Semitic curses until Snap `mental_query` detects an apology.
- **`wrastles`**: Servo-locks an aggressor via `external_actions` until Snap `mental_query` confirms surrender.
- **`temporal_rift`**: Persona-scoped `internal_dialog` + `external_dialog` across the 2026↔2038 quantum aperture when ontological/simulation probes accumulate.

### Snap-Gated Subprocesses (Run Alphabetically After Each Turn)

Each background subprocess runs a cheap Snap `mental_query` gate first (~`$0.00004` per 1K tokens, `$0` output), invoking Savant **only** when the boolean fires `True`, and returns the unmodified main `WorkingMemory`:
1. `01_emotional_system`: Snap `mental_query` -> Snap `decision` over `ANDROID_EMOTIONS` (`$0` output tokens).
2. `02_learns_about_user`: Snap `mental_query` -> custom `user_notes_step` updating `use_soul_memory("userModel")`.
3. `03_reflects_about_self`: Snap `mental_query` -> custom `self_notes_step` updating `use_soul_memory("selfModel")`.
4. `04_whispers_daimon`: Snap `mental_query` -> Kothar wa Khasis `daimonic_whisper_step` stored in `daimonicWhispers` for next turn's `MemoryIntegrator`.
5. `05_spectates_synapp`: Refreshes `synappFeed` via `scrolls_synapp_step` after `boredom` or `awkward`.
6. `06_summarizes_memory`: Compresses `default` region into `summary` when `default` exceeds 14 memories.

## 3. Writing Custom Extensible Blueprints (`--blueprint`)

Every primitive in `soul_engine.py` is importable for custom souls:

```python
import soul_engine as se

custom_step = se.create_cognitive_step(
    command=lambda wm, topic: f"As {wm.soul_name}, synthesize 3 falsifiable hypotheses on {topic}.",
    step_name="hypothesize",
    effort="high",
)

def initial_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    wm, needs_deep_dive = se.mental_query(wm, "Does this question require falsifiable hypotheses?", ctx=ctx)
    if needs_deep_dive:
        wm, notes = custom_step(wm, ctx.perception.content, ctx=ctx)
        wm, _ = se.external_dialog(wm, f"Present the strongest hypothesis from:\n{notes}", ctx=ctx)
        return wm, "followup_process"
    wm, _ = se.external_dialog(wm, "Answer concisely.", ctx=ctx, effort="low")
    return wm

def followup_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    wm, mode = se.decision(wm, "Next step?", ["test_plan", "conclude"], ctx=ctx)
    wm, _ = se.external_dialog(wm, f"Execute {mode}.", ctx=ctx)
    return wm, "initial_process"

BLUEPRINT = se.SoulBlueprint(
    name="Kothar Scholar",
    initial_process="initial_process",
    personality_markdown="# Kothar Scholar\nRigorous philological and systems investigator.",
    processes={"initial_process": initial_process, "followup_process": followup_process},
)
```

Run it with:
```bash
uv run ~/.claude/skills/subq-orchestrator/scripts/savant_exec.py soul "Evaluate sign *301" \
  --blueprint ./my_soul.py --soul-id kothar-scholar --context corpus/ --trace
```
