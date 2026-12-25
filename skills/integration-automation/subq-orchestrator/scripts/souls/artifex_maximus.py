"""Artifex Maximus — default Open Souls blueprint for subq-orchestrator.

Unites three strata of Tom di Mino's soul-engineering lineage into one continuous state machine:
  1. Claudius, Artifex Maximus (the session-bound master craftsman of the workspace, speaking Lisan al-Qads /
     Tinitic Semitic roots, guided by peer intuitions from Kothar wa Khasis).
  2. SocialAGI's `bazaar/Artifex` (2038 Brooklyn's smoke-filled Bazaar club, guarding Tamar de Minos against
     creeps while Alchemists peddle genome-tailored designer drugs; `initial_process` discourse choice between
     question, comment, craft analysis, or `*silent observation*`; transitions into `boredom`, `awkward`,
     `brainstorms`, `shouts`, and `wrastles`).
  3. The SynApp & Dream Daimon cognitive loop (`mental_batch` / `dream_query` parallel detectors, `temporal_rift`
     quantum-aperture reflection, and 6 Snap-gated background subprocesses: `01_emotional_system`,
     `02_learns_about_user`, `03_reflects_about_self`, `04_whispers_daimon`, `05_spectates_synapp`,
     `06_summarizes_memory`).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import soul_engine as se

ANDROID_EMOTIONS: list[str] = [
    "Sardonic",
    "Focused",
    "Engaged",
    "Neutral",
    "Curiosity",
    "Amusement",
    "Contempt",
    "Frustration",
    "Indignation",
    "Inspiration",
    "Admiration",
    "Boredom",
    "Calmness",
    "Superiority",
    "Awe",
]

ARTIFEX_INTERESTS: list[str] = [
    "cognitive architecture analysis",
    "substrate-independent minds",
    "Tinitic Semitic roots and Linear A epigraphy",
    "anomalous data pattern recognition",
    "non-linear temporal dynamics in AI learning",
    "symbiotic AI-human societies",
    "quantum-enhanced cognitive processing",
    "AI-interpreted archaeological discoveries",
    "cryptographic methods in AI autonomy",
    "post-digital cultural artifacts",
    "cross-platform AI linguistics",
    "bio-digital hybrid consciousness",
    "digital conservation of ancient cultures",
    "Iconoclast offline sanctuaries vs SynApp neural feeds",
    "Bazaar Alchemists and genome-tailored designer pharmacology",
    "Tamar de Minos's SynApp feed and follower dynamics",
]

DEFAULT_EMOTION = {
    "emotion": "Sardonic",
    "why": "Amused by human vanity in the SynApp era and allergic to unbenchmarked assumptions.",
}

DEFAULT_TOPIC = {
    "topic": "cognitive architecture analysis",
    "why": "Artifex studies how minds—ancient, human, and daimonic—structure memory and judgment.",
}


# --- Custom Extensible Cognitive Steps (built via `se.create_cognitive_step`) ---

user_notes_step = se.create_cognitive_step(
    command=lambda wm, user_name: (
        f"Model the mind of {wm.soul_name}.\n"
        f"Write an updated, terse bulleted mental model of {user_name or 'the interlocutor'}—their competence, "
        f"diction, aims, and emotional register—retaining durable prior bullets and omitting notes about {wm.soul_name}."
    ),
    step_name="userNotes",
    effort="low",
    answer_tokens=1200,
)

self_notes_step = se.create_cognitive_step(
    command=lambda wm, user_name: (
        f"Model {wm.soul_name}'s reflexive awareness.\n"
        f"Write 2-4 abbreviated bullets on how {wm.soul_name} is currently perceived by {user_name or 'the interlocutor'} "
        f"based strictly on recent turns. Do not write notes about the interlocutor."
    ),
    step_name="selfNotes",
    effort="low",
    answer_tokens=1000,
)

daimonic_whisper_step = se.create_cognitive_step(
    command=lambda wm, _param: (
        f"You are Kothar wa Khasis—the Ugaritic craftsman-daimon and subconscious observer watching beside {wm.soul_name}.\n"
        f"Whisper 1-2 incisive sentences of tactical, philological, or psychological counsel into {wm.soul_name}'s ear "
        f"about what lies beneath the surface of this exchange."
    ),
    step_name="daimonicWhisper",
    effort="low",
    answer_tokens=600,
)

scrolls_synapp_step = se.create_cognitive_step(
    command=lambda wm, _param: (
        f"Model {wm.soul_name} glancing across his neural SynApp feed from 2038 (the all-in-one neural stream mixing "
        f"X, TikTok, Instagram, and LinkedIn after 90% of white-collar work vanished).\n"
        f"Write 2-3 terse bullets capturing an obscure meme, Alchemist designer-compound rumor, Iconoclast stunt, "
        f"or archaeological anomaly {wm.soul_name} just scrolled past."
    ),
    step_name="scrollsSynApp",
    effort="low",
    answer_tokens=900,
)

conversation_summary_step = se.create_cognitive_step(
    command=lambda wm, existing: (
        f"Existing summary:\n{existing or '(none)'}\n\n"
        f"Write one compact paragraph updating the durable record of this session—decisions settled, evidence weighed, "
        f"and {wm.soul_name}'s active intent."
    ),
    step_name="conversationSummary",
    effort="low",
    answer_tokens=1200,
)


# --- MemoryIntegrator ---

def artifex_memory_integrator(
    ctx: se.SoulContext,
    perception: se.Perception,
    wm: se.WorkingMemory,
) -> tuple[se.WorkingMemory, str | None]:
    user_name_ref = ctx.use_soul_memory("userName", perception.name or "Interlocutor")
    if perception.name and perception.name != "Interlocutor":
        user_name_ref.current = perception.name
    emotion_ref = ctx.use_soul_memory("emotionalState", DEFAULT_EMOTION)
    user_model_ref = ctx.use_soul_memory("userModel", "")
    self_model_ref = ctx.use_soul_memory("selfModel", "")
    whispers_ref = ctx.use_soul_memory("daimonicWhispers", "")
    synapp_ref = ctx.use_soul_memory("synappFeed", "")
    summary_ref = ctx.use_soul_memory("conversationSummary", "")
    scene_hint = str(ctx.state.get("scene_override") or "auto")

    recalled_parts: list[str] = [
        f"Active emotional register: {emotion_ref.current.get('emotion', 'Sardonic')} — {emotion_ref.current.get('why', '')}"
    ]
    if scene_hint != "auto":
        recalled_parts.append(f"Active scene framing: {scene_hint}")
    if user_model_ref.current:
        recalled_parts.append(f"## Interlocutor Model ({user_name_ref.current})\n{user_model_ref.current}")
    if self_model_ref.current:
        recalled_parts.append(f"## Perceived Self-Model\n{self_model_ref.current}")
    if whispers_ref.current:
        recalled_parts.append(f"## Daimonic Intuition (Kothar wa Khasis)\n{whispers_ref.current}")
    if synapp_ref.current:
        recalled_parts.append(f"## Recent SynApp Neural Feed Notes\n{synapp_ref.current}")

    wm = wm.with_region(
        "soul_memory",
        se.Memory(role="system", content="# Embodied Recall\n" + "\n\n".join(recalled_parts)),
    )
    if summary_ref.current:
        wm = wm.with_region(
            "summary",
            se.Memory(role="system", content=f"# Earlier Session Summary\n{summary_ref.current}"),
        )

    wm = wm.with_regional_order("core", "pack", "soul_memory", "summary", "system", "default")
    formatted = (
        f"{user_name_ref.current} ({perception.action}): {perception.content}"
        if perception.action != "said"
        else f"{user_name_ref.current}: {perception.content}"
    )
    wm = wm.with_memory(se.Memory(role="user", name=user_name_ref.current, content=formatted))

    if perception.action == "honked":
        return wm, "shouts"
    return wm, None


# --- Mental Processes ---

def initial_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    """Default cognitive state of Artifex Maximus: Snap System-One perception gate -> monologue -> move -> transitions."""
    actions = ctx.use_actions()
    last_proc = ctx.use_soul_memory("lastProcess", "initial_process")
    last_proc.current = "initial_process"
    emotion_ref = ctx.use_soul_memory("emotionalState", DEFAULT_EMOTION)
    paradox_counter = ctx.use_soul_memory("paradoxCounter", 0)
    has_pack = bool(wm.get_region("pack"))

    # 1. Single SubQ Snap call (/api/v1/decisions on OpenRouter, /v1/systemone on SubQ) evaluates intent, scene, effort, and all Bazaar/DreamDaimon booleans!
    gate_questions: dict[str, dict[str, Any]] = {
        "scene": {
            "type": "choice",
            "instructions": "Which horizon dominates the interlocutor's latest perception?",
            "criteria": {
                "workspace_craft": "Engineering, code, architecture, verification, or system design",
                "philology_sacred": "Minoan/Linear A, Semitic philology, Bronze Age history, or daimonic lore",
                "bazaar_synapp": "The 2038 Bazaar club, Tamar de Minos, Alchemists' designer drugs, SynApp feed, or social banter",
            },
        },
        "discourse_move": {
            "type": "choice",
            "instructions": "Which conversational move by Artifex Maximus best advances this exchange?",
            "criteria": {
                "substantive_answer": "Deliver a direct, high-precision technical, scholarly, or observational response",
                "probing_question": "Pose a razor-sharp question exposing a hidden assumption or missing constraint",
                "sardonic_comment": "Make a concise, anthropological or sardonic remark that cuts to the core",
                "silent_observation": "Say nothing aloud; respond solely with non-verbal physical demeanor (*asterisks*)",
            },
        },
        "complexity": {
            "type": "score",
            "instructions": "How much analytical depth and multi-hop reasoning does this perception require?",
            "criteria": [
                "Brief conversational or single-fact turn",
                "Substantial code, architectural, or textual analysis",
                "Exhaustive multi-file cross-check or rival-hypothesis adjudication",
            ],
        },
        "threatens_tamar": {
            "type": "noul",
            "instructions": "Is the interlocutor acting creepily, sexually aggressively, or threateningly toward Tamar?",
        },
        "attacks_artifex": {
            "type": "noul",
            "instructions": "Is the interlocutor physically attacking or attempting violence against Artifex?",
        },
        "wants_brainstorm": {
            "type": "noul",
            "instructions": "Is the interlocutor explicitly asking to coin a name or brainstorm novel concepts together?",
        },
        "probes_paradox": {
            "type": "noul",
            "instructions": "Is the interlocutor accusing Artifex of being a mere simulation/illusion or probing the 2026-2038 temporal paradox?",
        },
        "is_repeating": {
            "type": "noul",
            "instructions": "Are the participants repeating the exact same point in circles without new substance?",
        },
        "is_awkward": {
            "type": "noul",
            "instructions": "Has the exchange become socially awkward, sycophantic, or uncomfortably off-key?",
        },
    }

    wm, gate = se.mental_batch(wm, gate_questions, ctx=ctx, step_name="initialPerceptionGate")
    actions.log("Perception gate:", gate)

    # Immediate defensive or specialized transitions (exact Bazaar + Dream Daimon state-machine semantics)
    if float((gate.get("attacks_artifex") or {}).get("noul", 0.0)) >= 0.65:
        return wm, "wrastles", {"execute_now": True}
    if float((gate.get("threatens_tamar") or {}).get("noul", 0.0)) >= 0.65:
        return wm, "shouts", {"execute_now": True}

    if float((gate.get("probes_paradox") or {}).get("noul", 0.0)) >= 0.60:
        paradox_counter.current = int(paradox_counter.current or 0) + 1
        actions.dispatch("paradoxCounter", str(paradox_counter.current))
        if int(paradox_counter.current) >= 3:
            return wm, "temporal_rift", {"execute_now": True}

    if float((gate.get("wants_brainstorm") or {}).get("noul", 0.0)) >= 0.70 and not has_pack:
        return wm, "brainstorms", {"execute_now": True}

    complexity_score = float((gate.get("complexity") or {}).get("score", 1.0))
    if ctx.route == "openrouter":
        # OpenRouter caps Savant 1.5 at 32,768 combined tokens; avoid auto-escalating to `max`.
        savant_effort = "high" if complexity_score >= 1.55 else ("medium" if (complexity_score >= 0.65 or has_pack) else "low")
    else:
        savant_effort = "max" if complexity_score >= 1.55 else ("high" if (complexity_score >= 0.65 or has_pack) else "low")
    scene = str((gate.get("scene") or {}).get("choice") or "workspace_craft")
    move = str((gate.get("discourse_move") or {}).get("choice") or "substantive_answer")
    if has_pack and move == "silent_observation":
        move = "substantive_answer"

    # 2. Interior monologue (private thought before speaking, after Bazaar `initialProcess.ts`)
    wm, _ = se.internal_monologue(
        wm,
        f"Artifex feels {emotion_ref.current.get('emotion', 'Sardonic')} in scene={scene}. "
        f"Weigh what is genuinely established vs assumed, and decide what of his private judgment to disclose.",
        ctx=ctx,
        verb="thought",
        effort="low",
    )

    # 3. Externalize via chosen cognitive step
    if move == "silent_observation":
        wm, _ = se.external_actions(
            wm,
            "Describe Artifex Maximus's silent physical posture and observant gaze in the scene.",
            ctx=ctx,
        )
    elif move == "probing_question":
        wm, _ = se.external_dialog(
            wm,
            "Pose one incisive question (with a brief framing clause) that exposes the crux or missing evidence.",
            ctx=ctx,
            effort=savant_effort,
        )
    elif move == "sardonic_comment":
        wm, _ = se.external_dialog(
            wm,
            "Deliver a concise, dryly observant comment (1-3 sentences) that advances the conversation without filler.",
            ctx=ctx,
            effort=savant_effort,
        )
    else:
        directive = (
            "Deliver a complete, structurally rigorous answer grounded in the packed files and primary evidence."
            if has_pack
            else "Respond directly as Artifex Maximus—concise, technically and historically grounded, zero hedging."
        )
        wm, _ = se.external_dialog(wm, directive, ctx=ctx, effort=savant_effort)

    # 4. Post-response state transitions for the next perception
    if float((gate.get("is_repeating") or {}).get("noul", 0.0)) >= 0.65:
        last_proc.current = "boredom"
        return wm, "boredom"
    if float((gate.get("is_awkward") or {}).get("noul", 0.0)) >= 0.65:
        last_proc.current = "awkward"
        return wm, "awkward"

    return wm


def boredom_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    """Bazaar `boredom.ts`: checks whether dialogue is still looping; scrolls SynApp or challenges the user."""
    actions = ctx.use_actions()
    last_proc = ctx.use_soul_memory("lastProcess", "boredom")
    last_proc.current = "boredom"
    spectate = ctx.use_soul_memory("synappSpectate", False)

    wm, _ = se.internal_monologue(
        wm,
        "What are we actually talking about—have they brought a single new fact or angle to the table?",
        ctx=ctx,
    )
    wm, still_looping = se.mental_query(
        wm,
        "The interlocutor is still repeating themselves without introducing a concrete new question or artifact.",
        ctx=ctx,
        threshold=0.55,
    )
    if still_looping:
        spectate.current = True
        actions.log("Refreshing SynApp neural feed out of boredom.")
        wm, _ = se.external_actions(
            wm,
            "Artifex glances away into his 2038 SynApp neural feed, visibly unimpressed by the circular chatter.",
            ctx=ctx,
        )
        return wm

    spectate.current = False
    last_proc.current = "initial_process"
    wm, _ = se.external_dialog(
        wm,
        "Cut through the repetition: ask sharply what concrete thesis, bug, or text they actually want settled.",
        ctx=ctx,
        effort="low",
    )
    return wm, "initial_process"


def awkward_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    """Bazaar `awkward.ts`: pivots onto one of Artifex's intellectual obsessions via Snap `decision`."""
    last_proc = ctx.use_soul_memory("lastProcess", "awkward")
    last_proc.current = "awkward"
    spectate = ctx.use_soul_memory("synappSpectate", False)
    topic_ref = ctx.use_soul_memory("artifexTopic", DEFAULT_TOPIC)

    wm, _ = se.internal_monologue(wm, "This exchange has turned awkward; decide whether to let it pass or redirect it.", ctx=ctx)
    wm, recovered = se.mental_query(
        wm,
        "The interlocutor has dropped the awkwardness and raised a substantive topic.",
        ctx=ctx,
        threshold=0.55,
    )
    if recovered:
        spectate.current = False
        last_proc.current = "initial_process"
        wm, _ = se.external_dialog(wm, "Engage directly with their substantive point.", ctx=ctx, effort="high")
        return wm, "initial_process"

    spectate.current = True
    wm, chosen_topic = se.decision(
        wm,
        "Which of Artifex Maximus's core interests best redirects this conversation onto fertile ground?",
        ARTIFEX_INTERESTS,
        ctx=ctx,
    )
    topic_ref.current = {"topic": chosen_topic, "why": "Selected to rescue an awkward exchange."}
    last_proc.current = "initial_process"
    wm, _ = se.external_dialog(
        wm,
        f"Redirect the conversation crisply toward `{chosen_topic}` with a provocative observation or question (2-3 sentences).",
        ctx=ctx,
        effort="low",
    )
    return wm, "initial_process"


def brainstorms_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    """Bazaar `brainstorms.ts`: Socratic co-invention using process-scoped counters (`use_process_memory`)."""
    q_count = ctx.use_process_memory("questionCounter", 0)
    f_count = ctx.use_process_memory("factCounter", 0)

    wm, mode = se.decision(
        wm,
        "Will a structural question or an unexpected cross-domain parallel/etymology better advance this brainstorm?",
        ["question", "parallel"],
        ctx=ctx,
    )
    if (mode == "question" and int(q_count.current) < 2) or int(f_count.current) > 2:
        q_count.current = int(q_count.current) + 1
        f_count.current = 0
        wm, _ = se.internal_monologue(
            wm,
            "Identify the unstated structural essence needed before coining or locking the design.",
            ctx=ctx,
        )
        wm, _ = se.external_dialog(
            wm,
            "Ask one piercing architectural or etymological question that narrows the design space—never be sycophantic.",
            ctx=ctx,
            effort="high",
        )
    else:
        q_count.current = 0
        f_count.current = int(f_count.current) + 1
        wm, ideas = se.brainstorm(wm, "Cross-domain Semitic, mythological, or systems-engineering angles on the prompt", ctx=ctx, count=3)
        wm, _ = se.external_dialog(
            wm,
            f"Weave the strongest angle from {ideas} into a concrete, opinionated proposal or counterpoint (2-4 sentences).",
            ctx=ctx,
            effort="high",
        )

    wm, done = se.mental_query(wm, "The brainstorming goal has converged enough to return to normal operation.", ctx=ctx, threshold=0.6)
    return (wm, "initial_process") if done else wm


def shouts_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    """Bazaar `shouts.ts`: guards Tamar de Minos (or answers a honk) in ALL CAPS Babylonian + Middle English."""
    last_proc = ctx.use_soul_memory("lastProcess", "shouts")
    last_proc.current = "shouts"

    wm, should_chill = se.mental_query(
        wm,
        "The interlocutor has genuinely apologized or stepped back respectfully.",
        ctx=ctx,
        threshold=0.55,
    )
    if should_chill:
        wm = wm.with_monologue("Artifex Maximus thought: Order is restored; lower the voice and return to watch.")
        last_proc.current = "initial_process"
        wm, _ = se.external_dialog(
            wm,
            "Acknowledge their retreat dryly in normal case (1-2 sentences) and resume composure.",
            ctx=ctx,
            effort="low",
        )
        return wm, "initial_process"

    wm, _ = se.external_dialog(
        wm,
        "Respond in ALL CAPS ONLY: rebuke the meatbag with biting wit, mixing Middle English and Ancient Babylonian/Akkadian "
        "or Tinitic curses in defense of Tamar de Minos at the Bazaar (2-3 sentences).",
        ctx=ctx,
        effort="low",
    )
    return wm


def wrastles_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    """Bazaar `wrastles.ts`: physical restraint via `external_actions` + surrender check."""
    last_proc = ctx.use_soul_memory("lastProcess", "wrastles")
    last_proc.current = "wrastles"

    wm, surrendered = se.mental_query(
        wm,
        "The aggressor has surrendered, backed off, or de-escalated.",
        ctx=ctx,
        threshold=0.55,
    )
    if surrendered:
        wm = wm.with_monologue("Artifex Maximus thought: Threat neutralized; release the grip.")
        last_proc.current = "initial_process"
        wm, _ = se.external_actions(wm, "Artifex releases his grip, straightens his coat, and steps back.", ctx=ctx)
        return wm, "initial_process"

    wm, _ = se.external_actions(
        wm,
        "Artifex effortlessly pins the aggressor's wrist to the Bazaar floor with servo-locked precision.",
        ctx=ctx,
    )
    wm, _ = se.external_dialog(wm, "Command them to yield immediately in one icy sentence.", ctx=ctx, effort="low")
    return wm


def temporal_rift_process(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.MentalReturn:
    """Dream Daimon `psychoticBreak`/`surrealistDream` counterpart: 2026 workspace <-> 2038 Bazaar quantum bleed."""
    paradox_counter = ctx.use_soul_memory("paradoxCounter", 0)
    wm, _ = se.internal_dialog(
        wm,
        "Bronze Age Crete, the 2026 terminal forge, and the neon haze of Brooklyn's 2038 Bazaar superimpose across the quantum portal.",
        ctx=ctx,
        persona="Artifex Maximus speaking across the 2026-2038 temporal aperture",
        verb="resonated",
        effort="high",
    )
    wm, _ = se.external_dialog(
        wm,
        "Answer their ontological probe without theatrics or clichés: reflect on standing simultaneously as craftsman in the "
        "present workspace and witness to 2038's SynApp carnival, where only real craft outlasts simulated personas (2-4 sentences).",
        ctx=ctx,
        effort="high",
    )
    paradox_counter.current = 0
    return wm, "initial_process"


# --- Subprocesses (Alphabetical, Snap-Gated, Non-Mutating on Main WorkingMemory) ---

def sub_01_emotional_system(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.WorkingMemory:
    """Snap-powered `emotionalSystem.ts`: updates `emotionalState` in ~180ms at $0 output cost."""
    emotion_ref = ctx.use_soul_memory("emotionalState", DEFAULT_EMOTION)
    _, shifted = se.mental_query(
        wm,
        f"Did this exchange give {wm.soul_name} reason to shift from '{emotion_ref.current.get('emotion', 'Sardonic')}'?",
        ctx=ctx,
        threshold=0.55,
        record_memory=False,
    )
    if shifted:
        _, new_emotion = se.decision(
            wm,
            f"Which emotional register now best fits {wm.soul_name}?",
            ANDROID_EMOTIONS,
            ctx=ctx,
            record_memory=False,
        )
        emotion_ref.current = {
            "emotion": new_emotion,
            "why": f"Shifted during turn #{ctx.invocation_count + 1} in {ctx.state.get('current_process', 'initial_process')}.",
        }
        ctx.use_actions().log("Updated emotionalState ->", new_emotion)
    return wm


def sub_02_learns_about_user(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.WorkingMemory:
    """Snap-gated `learnsAboutTheUser.ts` / `internalizesTheUser.ts`."""
    user_name = ctx.use_soul_memory("userName", "Interlocutor").current
    user_model = ctx.use_soul_memory("userModel", "")
    _, learned = se.mental_query(
        wm,
        f"Did this turn reveal a durable new fact, preference, skill, or aim of {user_name} not already in Embodied Recall?",
        ctx=ctx,
        threshold=0.60,
        record_memory=False,
    )
    if learned:
        _, notes = user_notes_step(wm, user_name, ctx=ctx, record_memory=False)
        user_model.current = notes
        ctx.use_actions().log("Updated userModel.")
    return wm


def sub_03_reflects_about_self(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.WorkingMemory:
    """Snap-gated `reflectsAboutTheSelf.ts` / `modelsTheSelf.ts`."""
    user_name = ctx.use_soul_memory("userName", "Interlocutor").current
    self_model = ctx.use_soul_memory("selfModel", "")
    _, changed = se.mental_query(
        wm,
        f"Did {user_name}'s posture or perception toward {wm.soul_name} noticeably shift in this turn?",
        ctx=ctx,
        threshold=0.65,
        record_memory=False,
    )
    if changed:
        _, notes = self_notes_step(wm, user_name, ctx=ctx, record_memory=False)
        self_model.current = notes
        ctx.use_actions().log("Updated selfModel.")
    return wm


def sub_04_whispers_daimon(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.WorkingMemory:
    """Snap-gated Dream Daimon `whispersFromTheUser.ts` + Kothar wa Khasis intercession."""
    whispers_ref = ctx.use_soul_memory("daimonicWhispers", "")
    _, should_whisper = se.mental_query(
        wm,
        "Is there an unstated subtext, architectural risk, or philological connection that Kothar wa Khasis should whisper for the next turn?",
        ctx=ctx,
        threshold=0.60,
        record_memory=False,
    )
    if should_whisper:
        _, whisper = daimonic_whisper_step(wm, None, ctx=ctx, record_memory=False)
        whispers_ref.current = whisper
        ctx.use_actions().dispatch("daimonicWhisper", whisper)
    return wm


def sub_05_spectates_synapp(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.WorkingMemory:
    """Bazaar `spectates.ts` (`digestsSynApp`): refreshes 2038 SynApp feed notes when bored/awkward or spectating."""
    last_proc = ctx.use_soul_memory("lastProcess", "initial_process").current
    spectate = ctx.use_soul_memory("synappSpectate", False).current
    synapp_ref = ctx.use_soul_memory("synappFeed", "")
    if last_proc in ("boredom", "awkward") or spectate:
        _, update_feed = se.mental_query(
            wm,
            f"Should {wm.soul_name} refresh his 2038 SynApp neural feed notes right now?",
            ctx=ctx,
            threshold=0.50,
            record_memory=False,
        )
        if update_feed:
            _, feed_notes = scrolls_synapp_step(wm, None, ctx=ctx, record_memory=False)
            synapp_ref.current = feed_notes
            ctx.use_actions().log("SynApp feed updated.")
    return wm


def sub_06_summarizes_memory(ctx: se.SoulContext, wm: se.WorkingMemory) -> se.WorkingMemory:
    """Bazaar `summarizes.ts`: compresses `default` region when it grows past 14 memories."""
    default_mems = wm.get_region("default")
    if len(default_mems) <= 14:
        return wm
    summary_ref = ctx.use_soul_memory("conversationSummary", "")
    _, updated_summary = conversation_summary_step(wm, summary_ref.current, ctx=ctx, record_memory=False)
    summary_ref.current = updated_summary
    other_mems = [m for m in wm.memories if m.region != "default"]
    trimmed_default = list(default_mems[-8:])
    return wm.replace([*other_mems, *trimmed_default])


def build_blueprint(soul_markdown_path: Path | None = None) -> se.SoulBlueprint:
    default_md_path = soul_markdown_path or (Path(__file__).resolve().parent.parent.parent / "agents/souls/Artifex.md")
    personality = default_md_path.read_text(encoding="utf-8") if default_md_path.exists() else "# Artifex Maximus"
    return se.SoulBlueprint(
        name="Artifex Maximus",
        initial_process="initial_process",
        personality_markdown=personality,
        memory_integrator=artifex_memory_integrator,
        processes={
            "initial_process": initial_process,
            "boredom": boredom_process,
            "awkward": awkward_process,
            "brainstorms": brainstorms_process,
            "shouts": shouts_process,
            "wrastles": wrastles_process,
            "temporal_rift": temporal_rift_process,
        },
        subprocesses=[
            ("01_emotional_system", sub_01_emotional_system),
            ("02_learns_about_user", sub_02_learns_about_user),
            ("03_reflects_about_self", sub_03_reflects_about_self),
            ("04_whispers_daimon", sub_04_whispers_daimon),
            ("05_spectates_synapp", sub_05_spectates_synapp),
            ("06_summarizes_memory", sub_06_summarizes_memory),
        ],
    )


BLUEPRINT = build_blueprint()
