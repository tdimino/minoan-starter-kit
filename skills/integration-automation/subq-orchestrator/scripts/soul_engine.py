"""Open Souls functional cognitive architecture for subq-orchestrator, powered by SubQ Snap + SubQ Savant.

Implements the canonical Open Souls / Daimonic Soul Engine primitives in zero-dependency Python:
  - `Memory` & `WorkingMemory`: immutable, copy-on-write, region-ordered state container (`with_memory`,
    `with_monologue`, `with_region`, `without_regions`, `with_only_regions`, `with_regional_order`, `slice`,
    `concat`, `filter`, `map`, `transform`).
  - `create_cognitive_step`: pure functional factory `(WorkingMemory, *args) -> (WorkingMemory, T)`.
  - System-One Snap Cognitive Steps (`POST /api/v1/decisions` on OpenRouter or `/v1/systemone` on SubQ, 384K window, $0.04/M list input, $0 output):
      * `mental_query`  — boolean evaluation (`noul` probability >= threshold)
      * `dream_query`   — subconscious / subtle-cue boolean detector (`noul`)
      * `decision`      — categorical choice with probability distribution & confidence (`choice`)
      * `mental_score`  — continuous rubric evaluation (`score`)
      * `mental_batch`  — 1 to 256 simultaneous mental queries, decisions, and scores in ONE call
  - System-Two Savant Cognitive Steps (`POST /v1/chat/completions`, 4M window, mandatory reasoning):
      * `internal_monologue` — private thought (`thinks` action)
      * `internal_dialog`    — persona-scoped inner reflection
      * `external_dialog`    — user-facing speech (`speaks` action), preserving [path:Lx-Ly] citations
      * `external_actions`   — non-verbal `*asterisk*` physical actions (SocialAGI Bazaar pattern)
      * `brainstorm`         — strict JSON-schema idea list
  - `MentalProcess`, `MemoryIntegrator`, alphabetical `Subprocesses`, and persistent hooks (`use_actions`,
    `use_soul_memory`, `use_process_memory`, `use_perceptions`, `use_process_manager`).
"""
from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import context_pack as cp
import savant_client as sc

DEFAULT_REGIONAL_ORDER = ("core", "pack", "soul_memory", "summary", "system", "default")
SNAP_SAFE_TOKEN_BUDGET = 330_000


@dataclass(frozen=True)
class Memory:
    role: str  # "system" | "user" | "assistant"
    content: str
    name: str | None = None
    region: str = "default"
    metadata: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "role": self.role,
            "content": self.content,
            "region": self.region,
            "_id": self.id,
            "_timestamp": self.timestamp,
        }
        if self.name:
            out["name"] = self.name
        if self.metadata:
            out["metadata"] = self.metadata
        return out

    @staticmethod
    def from_dict(d: dict[str, Any]) -> Memory:
        return Memory(
            role=str(d["role"]),
            content=str(d["content"]),
            name=d.get("name"),
            region=str(d.get("region") or "default"),
            metadata=dict(d.get("metadata") or {}),
            id=str(d.get("_id") or uuid.uuid4()),
            timestamp=float(d.get("_timestamp") or time.time()),
        )


@dataclass(frozen=True)
class Perception:
    action: str = "said"
    content: str = ""
    name: str = "Interlocutor"
    internal: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


class WorkingMemory:
    """Immutable Open Souls WorkingMemory container with named region ordering and Snap/Savant projections."""

    def __init__(
        self,
        soul_name: str,
        memories: tuple[Memory, ...] | list[Memory] = (),
        region_order: tuple[str, ...] = DEFAULT_REGIONAL_ORDER,
    ):
        self._soul_name = soul_name
        self._memories: tuple[Memory, ...] = tuple(memories)
        self._region_order: tuple[str, ...] = tuple(region_order)

    @property
    def soul_name(self) -> str:
        return self._soul_name

    @property
    def region_order(self) -> tuple[str, ...]:
        return self._region_order

    @property
    def memories(self) -> tuple[Memory, ...]:
        if not self._region_order:
            return self._memories
        rank = {r: idx for idx, r in enumerate(self._region_order)}
        fallback = len(rank)
        # Python's Timsort is stable: preserves insertion order within each region while ordering regions.
        return tuple(sorted(self._memories, key=lambda m: rank.get(m.region, fallback)))

    def __len__(self) -> int:
        return len(self._memories)

    @property
    def region_names(self) -> list[str]:
        seen: list[str] = []
        for m in self.memories:
            if m.region not in seen:
                seen.append(m.region)
        return seen

    def at(self, index: int) -> Memory | None:
        ordered = self.memories
        try:
            return ordered[index]
        except IndexError:
            return None

    def get_region(self, region_name: str) -> tuple[Memory, ...]:
        return tuple(m for m in self._memories if m.region == region_name)

    def clone(
        self,
        memories: tuple[Memory, ...] | list[Memory] | None = None,
        *,
        region_order: tuple[str, ...] | None = None,
    ) -> WorkingMemory:
        return WorkingMemory(
            self._soul_name,
            self._memories if memories is None else memories,
            self._region_order if region_order is None else region_order,
        )

    def with_memory(self, memory: Memory | dict[str, Any]) -> WorkingMemory:
        mem = memory if isinstance(memory, Memory) else Memory.from_dict(memory)
        return self.clone((*self._memories, mem))

    def with_monologue(self, content: str, *, region: str = "default", metadata: dict[str, Any] | None = None) -> WorkingMemory:
        return self.with_memory(
            Memory(role="assistant", content=content, name=self._soul_name, region=region, metadata=metadata or {})
        )

    def prepend(self, memories: list[Memory] | tuple[Memory, ...] | WorkingMemory) -> WorkingMemory:
        items = memories.memories if isinstance(memories, WorkingMemory) else tuple(memories)
        return self.clone((*items, *self._memories))

    def concat(self, other: list[Memory] | tuple[Memory, ...] | WorkingMemory) -> WorkingMemory:
        items = other.memories if isinstance(other, WorkingMemory) else tuple(other)
        return self.clone((*self._memories, *items))

    def slice(self, start: int | None = None, end: int | None = None) -> WorkingMemory:
        return self.clone(self.memories[slice(start, end)])

    def replace(self, memories: list[Memory] | tuple[Memory, ...]) -> WorkingMemory:
        return self.clone(tuple(memories))

    def filter(self, predicate: Callable[[Memory], bool]) -> WorkingMemory:
        return self.clone(tuple(m for m in self._memories if predicate(m)))

    def map(self, fn: Callable[[Memory], Memory]) -> WorkingMemory:
        return self.clone(tuple(fn(m) for m in self._memories))

    def find(self, predicate: Callable[[Memory], bool]) -> Memory | None:
        for m in self.memories:
            if predicate(m):
                return m
        return None

    def some(self, predicate: Callable[[Memory], bool]) -> bool:
        return any(predicate(m) for m in self._memories)

    def with_region(self, region_name: str, *memories: Memory | dict[str, Any]) -> WorkingMemory:
        kept = tuple(m for m in self._memories if m.region != region_name)
        added = tuple(
            dataclasses.replace(m, region=region_name)
            if isinstance(m, Memory)
            else Memory.from_dict({**m, "region": region_name})
            for m in memories
        )
        return self.clone((*kept, *added))

    def without_regions(self, *region_names: str) -> WorkingMemory:
        drop = set(region_names)
        return self.clone(tuple(m for m in self._memories if m.region not in drop))

    def with_only_regions(self, *region_names: str) -> WorkingMemory:
        keep = set(region_names)
        return self.clone(tuple(m for m in self._memories if m.region in keep))

    def with_regional_order(self, *region_order: str) -> WorkingMemory:
        return self.clone(region_order=tuple(region_order))

    def order_regions(self, *region_order: str) -> WorkingMemory:
        rank = {r: idx for idx, r in enumerate(region_order)}
        fallback = len(rank)
        reordered = tuple(sorted(self._memories, key=lambda m: rank.get(m.region, fallback)))
        return WorkingMemory(self._soul_name, reordered, region_order=())

    def transform(self, step_fn: Callable[..., tuple[WorkingMemory, Any]], *args: Any, **kwargs: Any) -> tuple[WorkingMemory, Any]:
        return step_fn(self, *args, **kwargs)

    def to_openai_messages(self, *, command_msg: dict[str, str] | None = None) -> list[dict[str, Any]]:
        """Render ordered WorkingMemory into OpenAI messages while keeping `core` + `pack` prefix-cache-stable."""
        ordered = self.memories
        sys_parts: list[str] = []
        convo: list[dict[str, Any]] = []

        # Merge leading system regions ("core") into a single system message for clean prefix caching.
        idx = 0
        while idx < len(ordered) and ordered[idx].role == "system" and ordered[idx].region in ("core", "soul_memory", "summary"):
            sys_parts.append(ordered[idx].content)
            idx += 1
        if sys_parts:
            convo.append({"role": "system", "content": "\n\n".join(sys_parts)})

        # Keep "pack" as the first user message so SubQ's automatic prefix cache hits across all steps!
        for m in ordered[idx:]:
            convo.append({"role": m.role, "content": m.content})

        if command_msg is not None:
            convo.append(command_msg)
        return convo

    def for_snap_state(self, *, max_tokens: int = SNAP_SAFE_TOKEN_BUDGET) -> str:
        """Project WorkingMemory into a Snap state string guaranteed to fit Snap's 393,216-token window."""
        blocks: list[str] = []
        non_pack_blocks: list[str] = []
        pack_blocks: list[str] = []

        for m in self.memories:
            tag = f"[{m.region}:{m.role}]"
            entry = f"{tag}\n{m.content}"
            if m.region == "pack":
                pack_blocks.append(entry)
            else:
                non_pack_blocks.append(entry)

        non_pack_text = "\n\n".join(non_pack_blocks)
        non_pack_tok = cp.estimate_tokens(non_pack_text)
        # Keep non-pack history bounded if multi-turn transcripts grow near Snap's limit.
        max_non_pack = max(max_tokens - 32_000, 32_000)
        if non_pack_tok > max_non_pack:
            keep_bytes = max_non_pack * 2
            enc = non_pack_text.encode("utf-8")
            non_pack_text = enc[-keep_bytes:].decode("utf-8", "ignore")
            non_pack_tok = cp.estimate_tokens(non_pack_text)
        remaining_tok = max(max_tokens - non_pack_tok, 8_000)

        if pack_blocks:
            full_pack = "\n\n".join(pack_blocks)
            if cp.estimate_tokens(full_pack) <= remaining_tok:
                blocks.append(full_pack)
            else:
                # Slice strictly by UTF-8 bytes so multi-byte scripts (Greek, Hebrew, Linear A, CJK) never overflow Snap.
                file_headers = "\n".join(re.findall(r'<file path="[^"]+" lines="\d+">', full_pack)[:200])
                header_tok = cp.estimate_tokens(file_headers)
                body_tok = max(remaining_tok - header_tok - 128, 2_000)
                byte_budget = int(body_tok * 1.8)
                half = byte_budget // 2
                raw_bytes = full_pack.encode("utf-8")
                head_str = raw_bytes[:half].decode("utf-8", "ignore")
                tail_str = raw_bytes[-half:].decode("utf-8", "ignore")
                excerpt = (
                    f'<snap_pack_projection total_files="{len(re.findall(r"<file path=", full_pack))}">\n'
                    + file_headers
                    + "\n--- HEAD EXCERPT ---\n"
                    + head_str
                    + "\n--- TAIL EXCERPT ---\n"
                    + tail_str
                    + "\n</snap_pack_projection>"
                )
                blocks.append(excerpt)

        blocks.append(non_pack_text)
        return "\n\n".join(b for b in blocks if b)

    def to_dict(self, *, omit_regions: set[str] | None = None) -> dict[str, Any]:
        omit = omit_regions or set()
        return {
            "soul_name": self._soul_name,
            "region_order": list(self._region_order),
            "memories": [m.to_dict() for m in self._memories if m.region not in omit],
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> WorkingMemory:
        return WorkingMemory(
            soul_name=str(data.get("soul_name") or "Artifex Maximus"),
            memories=[Memory.from_dict(m) for m in (data.get("memories") or [])],
            region_order=tuple(data.get("region_order") or DEFAULT_REGIONAL_ORDER),
        )


class MemoryRef:
    """Mutable `.current` cell backed by a persistent dictionary (mirrors Open Souls `useSoulMemory`/`useProcessMemory`)."""

    def __init__(self, store: dict[str, Any], key: str, default: Any):
        self._store = store
        self._key = key
        if key not in store:
            store[key] = json.loads(json.dumps(default))

    @property
    def current(self) -> Any:
        return self._store[self._key]

    @current.setter
    def current(self, value: Any) -> None:
        self._store[self._key] = value


@dataclass
class DispatchedAction:
    action: str
    content: str
    name: str
    metadata: dict[str, Any] = field(default_factory=dict)


class ActionsHook:
    def __init__(self, ctx: SoulContext):
        self._ctx = ctx

    def speak(self, content: str, *, verb: str = "said", metadata: dict[str, Any] | None = None) -> None:
        self._ctx.spoken.append(content)
        self.dispatch(verb, content, metadata=metadata)

    def log(self, *args: Any) -> None:
        msg = " ".join(str(a) for a in args)
        self._ctx.logs.append(f"[{self._ctx.active_process}] {msg}")

    def dispatch(self, action: str, content: str, *, metadata: dict[str, Any] | None = None) -> None:
        self._ctx.dispatched.append(
            DispatchedAction(
                action=action,
                content=content,
                name=self._ctx.soul_name,
                metadata=metadata or {},
            )
        )

    def schedule_event(self, delay_seconds: float, perception: dict[str, Any]) -> None:
        self._ctx.scheduled_events.append({"delay_seconds": delay_seconds, "perception": perception})


class ProcessManagerHook:
    def __init__(self, ctx: SoulContext):
        self._ctx = ctx

    @property
    def invocation_count(self) -> int:
        return self._ctx.invocation_count

    def set_next_process(self, process_name: str, *, params: dict[str, Any] | None = None, execute_now: bool = False) -> None:
        self._ctx._scheduled_next = (process_name, params or {}, execute_now)

    def wait(self, _ms: int) -> None:
        # Deterministic no-op in CLI orchestrator runs (recorded for parity with Open Souls blueprints).
        return


@dataclass
class CallTelemetry:
    kind: str  # "snap" | "savant"
    step: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    cached_tokens: int = 0
    cost: float = 0.0
    seconds: float = 0.0
    request_id: str = ""
    detail: dict[str, Any] = field(default_factory=dict)


class SoulContext:
    """Execution context & Open Souls hook provider for a single perception turn."""

    def __init__(
        self,
        *,
        soul_name: str,
        perception: Perception,
        pending_perceptions: list[Perception] | None = None,
        state_store: dict[str, Any],
        api_key: str,
        route: str = "openrouter",
        savant_model: dict[str, Any],
        snap_model: dict[str, Any],
        timeout: float = 900.0,
        params: dict[str, Any] | None = None,
    ):
        self.soul_name = soul_name
        self.perception = perception
        self.pending_perceptions = list(pending_perceptions or [])
        self.state = state_store
        self.api_key = api_key
        self.route = route
        self.savant_model = savant_model
        self.snap_model = snap_model
        self.timeout = timeout
        self.params: dict[str, Any] = dict(params or {})

        self.active_process: str = str(self.state.get("current_process") or "initial_process")
        self.invocation_count: int = int(self.state.get("invocation_count") or 0)
        self._scheduled_next: tuple[str, dict[str, Any], bool] | None = None

        self.spoken: list[str] = []
        self.dispatched: list[DispatchedAction] = []
        self.logs: list[str] = []
        self.scheduled_events: list[dict[str, Any]] = []
        self.telemetry: list[CallTelemetry] = []

    def use_actions(self) -> ActionsHook:
        return ActionsHook(self)

    def use_process_manager(self) -> ProcessManagerHook:
        return ProcessManagerHook(self)

    def use_perceptions(self) -> tuple[Perception, list[Perception]]:
        return self.perception, self.pending_perceptions

    def use_soul_memory(self, key: str, default: Any = None) -> MemoryRef:
        soul_mem = self.state.setdefault("soul_memory", {})
        return MemoryRef(soul_mem, key, default)

    def use_process_memory(self, key: str, default: Any = None, *, process_name: str | None = None) -> MemoryRef:
        pname = process_name or self.active_process
        proc_all = self.state.setdefault("process_memory", {})
        proc_bucket = proc_all.setdefault(pname, {})
        return MemoryRef(proc_bucket, key, default)


# --- Boilerplate stripping (SocialAGI / Open Souls `stripEntityAndVerb` + SubQ proxy notice) ---

_UNRECORDED_REASONING_RE = re.compile(r"\n*No reasoning for this answer was recorded\.\s*$")


def clean_savant_text(text: str) -> str:
    return _UNRECORDED_REASONING_RE.sub("", text).strip()


def strip_entity_and_verb(soul_name: str, verb: str, text: str) -> str:
    cleaned = clean_savant_text(text)
    escaped_name = re.escape(soul_name)
    first_word = re.escape(soul_name.split()[0])
    pattern = re.compile(rf"^(?:{escaped_name}|{first_word})\s+{re.escape(verb)}\s*:\s*", re.IGNORECASE)
    cleaned = pattern.sub("", cleaned, count=1).strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        inner = cleaned[1:-1].strip()
        # Do not strip outer quotes if doing so leaves an unbalanced citation quote inside.
        if inner.count('"') % 2 == 0:
            cleaned = inner
    return cleaned


# --- Extensible CognitiveStep Factory & Standard Library ---

def create_cognitive_step(
    command: Callable[[WorkingMemory, Any], str | dict[str, str]],
    post_process: Callable[[WorkingMemory, str, Any], tuple[Memory | None, Any]] | None = None,
    *,
    step_name: str = "customStep",
    effort: str = "low",
    answer_tokens: int = 4000,
    schema: dict[str, Any] | None = None,
) -> Callable[..., tuple[WorkingMemory, Any]]:
    """Create a pure Open Souls CognitiveStep backed by SubQ Savant: `(memory, param=None, *, ctx, **opts) -> (new_memory, value)`."""

    def _step(
        memory: WorkingMemory,
        param: Any = None,
        *,
        ctx: SoulContext,
        effort_override: str | None = None,
        answer_tokens_override: int | None = None,
        schema_override: dict[str, Any] | None = None,
        record_memory: bool = True,
    ) -> tuple[WorkingMemory, Any]:
        eff = sc.check_effort(effort_override or effort, route=ctx.route)
        ans_tok = answer_tokens_override or answer_tokens
        active_schema = schema_override if schema_override is not None else schema
        max_tok = sc.max_tokens_for(ans_tok, eff, ctx.savant_model)

        cmd_raw = command(memory, param)
        cmd_msg = cmd_raw if isinstance(cmd_raw, dict) else {"role": "system", "content": str(cmd_raw)}
        messages = memory.to_openai_messages(command_msg=cmd_msg)

        body = sc.build_savant_body(
            ctx.savant_model["id"],
            messages,
            effort=eff,
            max_tokens=max_tok,
            schema=active_schema,
            route=ctx.route,
        )
        res = sc.chat(body, ctx.api_key, route=ctx.route, timeout=ctx.timeout)
        est_in = sum(cp.estimate_message_tokens(m) for m in messages)
        raw_reply = clean_savant_text(res.content)
        cost = sc.compute_savant_cost(res.usage, ctx.savant_model)
        if cost is None:
            cost = est_in * ctx.savant_model["price_in"] + cp.estimate_tokens(raw_reply) * ctx.savant_model["price_out"]
        details = res.usage.get("completion_tokens_details") or {}
        cached = int((res.usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        ctx.telemetry.append(
            CallTelemetry(
                kind="savant",
                step=step_name,
                model=res.model or ctx.savant_model["id"],
                prompt_tokens=int(res.usage.get("prompt_tokens") or 0),
                completion_tokens=int(res.usage.get("completion_tokens") or 0),
                reasoning_tokens=int(details.get("reasoning_tokens") or 0),
                cached_tokens=cached,
                cost=cost,
                seconds=float(res.timing.get("total_s") or 0.0),
                request_id=res.request_id or res.generation_id,
                detail={"effort": eff, "finish_reason": res.finish_reason},
            )
        )
        if res.partial:
            raise sc.ClientError(f"{step_name} stream failed: {res.error}")
        if not sc.served_family_ok(res.model, ctx.savant_model["id"], ctx.route, family="savant"):
            raise sc.ClientError(f"{step_name} served by unexpected model ({res.model})")
        if not raw_reply or res.finish_reason == "length":
            raise sc.ClientError(f"{step_name} returned empty or truncated output (finish={res.finish_reason})")
        if res.finish_reason != "stop":
            raise sc.ClientError(f"{step_name} abnormal finish_reason ({res.finish_reason})")

        if post_process is not None:
            mem_item, value = post_process(memory, raw_reply, param)
        else:
            mem_item = Memory(
                role="assistant",
                content=raw_reply,
                name=memory.soul_name,
                metadata={"step": step_name},
            )
            value = raw_reply

        next_mem = memory.with_memory(mem_item) if (record_memory and mem_item is not None) else memory
        return next_mem, value

    return _step


def mental_batch(
    memory: WorkingMemory,
    questions: dict[str, dict[str, Any]],
    *,
    ctx: SoulContext,
    step_name: str = "mentalBatch",
    record_memory: bool = True,
) -> tuple[WorkingMemory, dict[str, Any]]:
    """Evaluate 1..256 Snap questions (`noul`, `choice`, `score`) simultaneously over WorkingMemory in ONE Snap call."""
    state_str = memory.for_snap_state()
    res = sc.snap(
        ctx.snap_model["id"],
        state_str,
        questions,
        ctx.api_key,
        route=ctx.route,
        timeout=min(ctx.timeout, 120.0),
    )
    cost = sc.compute_snap_cost(res.usage, ctx.snap_model)
    if cost is None:
        cost = cp.estimate_tokens(state_str) * ctx.snap_model["price_in"]
    ctx.telemetry.append(
        CallTelemetry(
            kind="snap",
            step=step_name,
            model=res.model or ctx.snap_model["id"],
            prompt_tokens=int(res.usage.get("input_tokens") or 0),
            completion_tokens=0,
            cost=cost,
            seconds=res.seconds,
            request_id=res.request_id,
            detail={"questions": list(questions.keys()), "answers": res.answers},
        )
    )
    if not sc.served_family_ok(res.model, ctx.snap_model["id"], ctx.route, family="snap"):
        raise sc.ClientError(f"{step_name} served by unexpected Snap model ({res.model})")
    missing = [q for q in questions if q not in res.answers]
    if not res.answers or missing:
        raise sc.ClientError(f"{step_name} returned incomplete Snap answers (missing={missing})")

    if not record_memory:
        return memory, res.answers

    summary_lines: list[str] = []
    for k, ans in res.answers.items():
        q_type = ans.get("type")
        if q_type == "noul":
            p = float(ans.get("noul", 0.0))
            summary_lines.append(f"- {k}: {'true' if p >= 0.5 else 'false'} (p={p:.3f})")
        elif q_type == "choice":
            summary_lines.append(f"- {k}: {ans.get('choice')} (conf={float(ans.get('confidence', 0.0)):.3f})")
        elif q_type == "score":
            summary_lines.append(f"- {k}: {float(ans.get('score', 0.0)):.2f} (conf={float(ans.get('confidence', 0.0)):.3f})")

    trace_mem = Memory(
        role="assistant",
        name=memory.soul_name,
        content=f"{memory.soul_name} System-One evaluation ({step_name}):\n" + "\n".join(summary_lines),
        metadata={"step": step_name, "answers": res.answers},
    )
    return memory.with_memory(trace_mem), res.answers


def mental_query(
    memory: WorkingMemory,
    query: str,
    *,
    ctx: SoulContext,
    threshold: float = 0.5,
    criteria: dict[str, str] | None = None,
    record_memory: bool = True,
    step_name: str = "mentalQuery",
) -> tuple[WorkingMemory, bool]:
    """Open Souls `mentalQuery` backed by SubQ Snap `noul` probability."""
    q_spec: dict[str, Any] = {"type": "noul", "instructions": query}
    if criteria:
        q_spec["criteria"] = criteria
    _, answers = mental_batch(memory, {"query": q_spec}, ctx=ctx, step_name=step_name, record_memory=False)
    p = float((answers.get("query") or {}).get("noul", 0.0))
    verdict = p >= threshold
    ctx.use_actions().dispatch("evaluates", f"{query} -> {verdict} (p={p:.3f})", metadata={"noul": p, "threshold": threshold})
    if not record_memory:
        return memory, verdict
    mem = Memory(
        role="assistant",
        name=memory.soul_name,
        content=f'{memory.soul_name} evaluated: "{query}" and decided that the statement is {"true" if verdict else "false"} (p={p:.3f}).',
        metadata={"step": step_name, "query": query, "noul": p, "result": verdict},
    )
    return memory.with_memory(mem), verdict


def dream_query(
    memory: WorkingMemory,
    query: str,
    *,
    ctx: SoulContext,
    threshold: float = 0.5,
    criteria: dict[str, str] | None = None,
    record_memory: bool = False,
) -> tuple[WorkingMemory, bool]:
    """Dream Daimon `dreamQuery`: subtle-cue / subconscious detector backed by SubQ Snap `noul`."""
    return mental_query(
        memory,
        query,
        ctx=ctx,
        threshold=threshold,
        criteria=criteria,
        record_memory=record_memory,
        step_name="dreamQuery",
    )


def decision(
    memory: WorkingMemory,
    description: str,
    choices: list[str] | dict[str, str | None],
    *,
    ctx: SoulContext,
    record_memory: bool = True,
) -> tuple[WorkingMemory, str]:
    """Open Souls `decision` backed by SubQ Snap `choice`."""
    crit = choices if isinstance(choices, dict) else {str(c): None for c in choices}
    if len(crit) < 2:
        raise ValueError("decision requires at least 2 choices")
    _, answers = mental_batch(
        memory,
        {"decision": {"type": "choice", "instructions": description, "criteria": crit}},
        ctx=ctx,
        step_name="decision",
        record_memory=False,
    )
    ans = answers.get("decision") or {}
    picked = str(ans.get("choice") or next(iter(crit)))
    conf = float(ans.get("confidence", 0.0))
    probs = ans.get("probabilities") or {}
    ctx.use_actions().dispatch("decides", f"{picked} (conf={conf:.3f})", metadata={"probabilities": probs, "confidence": conf})
    if not record_memory:
        return memory, picked
    mem = Memory(
        role="assistant",
        name=memory.soul_name,
        content=f'{memory.soul_name} decided: "{picked}" (confidence={conf:.3f}).',
        metadata={"step": "decision", "choice": picked, "confidence": conf, "probabilities": probs},
    )
    return memory.with_memory(mem), picked


def mental_score(
    memory: WorkingMemory,
    description: str,
    rubric: list[str],
    *,
    ctx: SoulContext,
    record_memory: bool = True,
) -> tuple[WorkingMemory, float]:
    """Scalar rubric evaluation backed by SubQ Snap `score`."""
    if len(rubric) < 2:
        raise ValueError("mental_score requires at least 2 ordered rubric levels")
    _, answers = mental_batch(
        memory,
        {"score": {"type": "score", "instructions": description, "criteria": list(rubric)}},
        ctx=ctx,
        step_name="mentalScore",
        record_memory=False,
    )
    ans = answers.get("score") or {}
    val = float(ans.get("score", 0.0))
    conf = float(ans.get("confidence", 0.0))
    idx = min(max(round(val), 0), len(rubric) - 1)
    label = rubric[idx]
    if not record_memory:
        return memory, val
    mem = Memory(
        role="assistant",
        name=memory.soul_name,
        content=f'{memory.soul_name} scored "{description}": {val:.2f} [{label}] (confidence={conf:.3f}).',
        metadata={"step": "mentalScore", "score": val, "label": label, "confidence": conf},
    )
    return memory.with_memory(mem), val


def internal_monologue(
    memory: WorkingMemory,
    instructions: str,
    *,
    ctx: SoulContext,
    verb: str = "thought",
    effort: str = "low",
    record_memory: bool = True,
) -> tuple[WorkingMemory, str]:
    """Open Souls `internalMonologue` backed by SubQ Savant."""
    step = create_cognitive_step(
        command=lambda wm, instr: (
            f"Model the private interior mind of {wm.soul_name}.\n"
            f"Write ONLY {wm.soul_name}'s unspoken internal thought (1-3 tight sentences, never addressed aloud to the user).\n"
            f"Instructions: {instr}\n"
            f'Format: {wm.soul_name} {verb}: "<internal thought>"'
        ),
        post_process=lambda wm, raw, _p: (
            Memory(
                role="assistant",
                name=wm.soul_name,
                content=f'{wm.soul_name} {verb}: "{strip_entity_and_verb(wm.soul_name, verb, raw)}"',
                metadata={"step": "internalMonologue", "verb": verb},
            ),
            strip_entity_and_verb(wm.soul_name, verb, raw),
        ),
        step_name="internalMonologue",
        effort=effort,
        answer_tokens=2000,
    )
    next_mem, thought = step(memory, instructions, ctx=ctx, record_memory=record_memory)
    ctx.use_actions().dispatch("thinks", thought, metadata={"verb": verb})
    return next_mem, thought


def internal_dialog(
    memory: WorkingMemory,
    instructions: str,
    *,
    ctx: SoulContext,
    persona: str | None = None,
    verb: str = "mused",
    effort: str = "high",
) -> tuple[WorkingMemory, str]:
    """Dream Daimon `internalDialog`: persona-modulated deep interior reflection."""
    scoped = (
        memory.with_region("system", Memory(role="system", content=f"Interior sub-persona lens: {persona}"))
        if persona
        else memory
    )
    with_thought, thought = internal_monologue(scoped, instructions, ctx=ctx, verb=verb, effort=effort)
    return (with_thought.without_regions("system") if persona else with_thought), thought


def external_dialog(
    memory: WorkingMemory,
    instructions: str,
    *,
    ctx: SoulContext,
    verb: str = "said",
    effort: str = "high",
    answer_tokens: int = 8000,
    schema: dict[str, Any] | None = None,
    speak_action: bool = True,
) -> tuple[WorkingMemory, str]:
    """Open Souls `externalDialog` backed by SubQ Savant (preserves [path:Lx-Ly] citations when <context_pack> is present)."""
    has_pack = bool(memory.get_region("pack"))
    cite_clause = (
        '\n- Ground every claim about packed files in exact `[path:Lx-Ly] "exact words"` verbatim citations (one outer pair of straight double quotes; never invent unseen files).'
        if has_pack and schema is None
        else ""
    )

    step = create_cognitive_step(
        command=lambda wm, instr: (
            f"Model the voice and mind of {wm.soul_name} speaking aloud.\n"
            f"- Output ONLY {wm.soul_name}'s spoken/written response—no `{wm.soul_name} {verb}:` prefix, no stage directions unless instructed.{cite_clause}\n"
            f"Directive:\n{instr}"
        ),
        post_process=lambda wm, raw, _p: (
            Memory(
                role="assistant",
                name=wm.soul_name,
                content=strip_entity_and_verb(wm.soul_name, verb, raw),
                metadata={"step": "externalDialog", "verb": verb},
            ),
            strip_entity_and_verb(wm.soul_name, verb, raw),
        ),
        step_name="externalDialog",
        effort=effort,
        answer_tokens=answer_tokens,
        schema=schema,
    )
    next_mem, reply = step(memory, instructions, ctx=ctx)
    if speak_action:
        ctx.use_actions().speak(reply, verb=verb)
    return next_mem, reply


def external_actions(
    memory: WorkingMemory,
    instructions: str,
    *,
    ctx: SoulContext,
    verb: str = "acted",
    effort: str = "low",
    speak_action: bool = True,
) -> tuple[WorkingMemory, str]:
    """SocialAGI Bazaar `externalActions`: non-verbal physical demeanor wrapped in `*asterisks*`."""
    step = create_cognitive_step(
        command=lambda wm, instr: (
            f"Model {wm.soul_name}'s physical demeanor and non-verbal action.\n"
            f"- Include ONLY non-verbal physical action wrapped in asterisks (e.g. *{wm.soul_name} leans against the obsidian bar, scanning the room*).\n"
            f"- Do NOT include spoken dialogue or internal thoughts.\n"
            f"Instructions: {instr}"
        ),
        post_process=lambda wm, raw, _p: (
            Memory(
                role="assistant",
                name=wm.soul_name,
                content=strip_entity_and_verb(wm.soul_name, verb, raw),
                metadata={"step": "externalActions", "verb": verb},
            ),
            strip_entity_and_verb(wm.soul_name, verb, raw),
        ),
        step_name="externalActions",
        effort=effort,
        answer_tokens=1000,
    )
    next_mem, act_text = step(memory, instructions, ctx=ctx)
    if speak_action:
        ctx.use_actions().speak(act_text, verb=verb)
    return next_mem, act_text


def _parse_json_object(raw: str, step_name: str) -> dict[str, Any]:
    s = raw.strip()
    m = re.match(r"^```(?:json)?\s*\n(.*)\n```\s*$", s, flags=re.S)
    cleaned = m.group(1).strip() if m else s
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError as e:
        raise sc.ClientError(f"{step_name} returned invalid JSON: {e}") from e
    if not isinstance(obj, dict):
        raise sc.ClientError(f"{step_name} expected JSON object, got {type(obj).__name__}")
    return obj


def brainstorm(
    memory: WorkingMemory,
    description: str,
    *,
    ctx: SoulContext,
    count: int = 5,
    effort: str = "low",
) -> tuple[WorkingMemory, list[str]]:
    """Open Souls `brainstorm` backed by Savant strict `json_schema`."""
    schema = {
        "type": "object",
        "properties": {"ideas": {"type": "array", "items": {"type": "string"}}},
        "required": ["ideas"],
        "additionalProperties": False,
    }
    step = create_cognitive_step(
        command=lambda wm, desc: f"Model {wm.soul_name} brainstorming {count} sharp, original ideas for: {desc}",
        post_process=lambda wm, raw, _p: (
            Memory(
                role="assistant",
                name=wm.soul_name,
                content=f"{wm.soul_name} brainstormed: {raw}",
                metadata={"step": "brainstorm"},
            ),
            list(_parse_json_object(raw, "brainstorm").get("ideas") or []),
        ),
        step_name="brainstorm",
        effort=effort,
        answer_tokens=3000,
        schema=schema,
    )
    return step(memory, description, ctx=ctx)


# --- Blueprint & State-Machine Runner ---

MentalReturn = WorkingMemory | tuple[WorkingMemory, str | None] | tuple[WorkingMemory, str | None, dict[str, Any]]
MentalProcessFn = Callable[[SoulContext, WorkingMemory], MentalReturn]
MemoryIntegratorFn = Callable[[SoulContext, Perception, WorkingMemory], tuple[WorkingMemory, str | None]]


@dataclass
class SoulBlueprint:
    name: str
    initial_process: str
    processes: dict[str, MentalProcessFn]
    subprocesses: list[tuple[str, MentalProcessFn]] = field(default_factory=list)
    memory_integrator: MemoryIntegratorFn | None = None
    personality_markdown: str = ""


@dataclass
class SoulTurnResult:
    soul_name: str
    initial_process_entered: str
    final_process: str
    transitions: list[str]
    subprocesses_run: list[str]
    spoken: list[str]
    dispatched: list[DispatchedAction]
    logs: list[str]
    telemetry: list[CallTelemetry]
    working_memory: WorkingMemory
    state: dict[str, Any]

    @property
    def response_text(self) -> str:
        return "\n\n".join(s for s in self.spoken if s.strip())

    @property
    def total_cost(self) -> float:
        return sum(c.cost for c in self.telemetry)


def _unpack_process_return(ret: MentalReturn, ctx: SoulContext, current_name: str) -> tuple[WorkingMemory, str, dict[str, Any], bool]:
    if isinstance(ret, WorkingMemory):
        if ctx._scheduled_next is not None:
            nxt, params, exec_now = ctx._scheduled_next
            ctx._scheduled_next = None
            return ret, nxt, params, exec_now
        return ret, current_name, {}, False
    if isinstance(ret, tuple) and len(ret) == 2:
        wm, nxt = ret
        return wm, (nxt or current_name), {}, False
    if isinstance(ret, tuple) and len(ret) == 3:
        wm, nxt, opts = ret
        opts_copy = dict(opts or {})
        exec_now = bool(opts_copy.pop("execute_now", opts_copy.pop("executeNow", False)))
        return wm, (nxt or current_name), opts_copy, exec_now
    raise TypeError(f"Invalid MentalProcess return value from '{current_name}': {type(ret)!r}")


def run_soul_turn(
    blueprint: SoulBlueprint,
    *,
    perception: Perception,
    pack_text: str = "",
    state: dict[str, Any] | None = None,
    api_key: str,
    route: str = "openrouter",
    savant_model: dict[str, Any],
    snap_model: dict[str, Any],
    timeout: float = 900.0,
    run_subprocesses: bool = True,
    max_immediate_transitions: int = 4,
    telemetry_out: list[CallTelemetry] | None = None,
) -> SoulTurnResult:
    """Execute one complete Open Souls perception cycle: MemoryIntegrator -> MentalProcess(es) -> Subprocesses."""
    store = json.loads(json.dumps(state)) if state else {}
    wm = (
        WorkingMemory.from_dict(store["working_memory"])
        if "working_memory" in store
        else WorkingMemory(blueprint.name)
    )
    current_proc = str(store.get("current_process") or blueprint.initial_process)
    if current_proc not in blueprint.processes:
        current_proc = blueprint.initial_process
    store["current_process"] = current_proc

    ctx = SoulContext(
        soul_name=blueprint.name,
        perception=perception,
        state_store=store,
        api_key=api_key,
        route=route,
        savant_model=savant_model,
        snap_model=snap_model,
        timeout=timeout,
    )
    if telemetry_out is not None:
        ctx.telemetry = telemetry_out

    # Always refresh transient `core` and `pack` regions before MemoryIntegrator runs.
    if blueprint.personality_markdown:
        wm = wm.with_region("core", Memory(role="system", content=blueprint.personality_markdown))
    if pack_text:
        wm = wm.with_region("pack", Memory(role="user", content=pack_text))
    else:
        wm = wm.without_regions("pack")

    if blueprint.memory_integrator is not None:
        wm, override_proc = blueprint.memory_integrator(ctx, perception, wm)
        if override_proc and override_proc in blueprint.processes:
            current_proc = override_proc
    else:
        wm = wm.with_memory(
            Memory(
                role="user",
                name=perception.name,
                content=f"{perception.name} ({perception.action}): {perception.content}"
                if perception.action != "said"
                else f"{perception.name}: {perception.content}",
            )
        )

    entered_proc = current_proc
    transitions: list[str] = [current_proc]

    for hop in range(max_immediate_transitions + 1):
        ctx.active_process = current_proc
        proc_fn = blueprint.processes.get(current_proc)
        if proc_fn is None:
            raise ValueError(f"unknown MentalProcess '{current_proc}' in blueprint '{blueprint.name}'")
        ret = proc_fn(ctx, wm)
        wm, next_proc, next_params, exec_now = _unpack_process_return(ret, ctx, current_proc)

        if next_proc != current_proc:
            # Open Souls invariant: `useProcessMemory` resets whenever transitioning to a different MentalProcess.
            store.get("process_memory", {}).pop(current_proc, None)
            current_proc = next_proc
            transitions.append(current_proc)

        ctx.params = next_params
        if not exec_now or hop == max_immediate_transitions:
            break

    sub_names: list[str] = []
    if run_subprocesses and not ctx.pending_perceptions:
        for sub_name, sub_fn in sorted(blueprint.subprocesses, key=lambda item: item[0]):
            ctx.active_process = f"subprocess:{sub_name}"
            sub_ret = sub_fn(ctx, wm)
            wm, _, _, _ = _unpack_process_return(sub_ret, ctx, current_proc)
            sub_names.append(sub_name)

    store["current_process"] = current_proc
    store["invocation_count"] = int(store.get("invocation_count") or 0) + 1
    # Persist WorkingMemory without duplicating multi-megabyte `pack` or static `core` in the session file.
    store["working_memory"] = wm.to_dict(omit_regions={"core", "pack", "system"})

    return SoulTurnResult(
        soul_name=blueprint.name,
        initial_process_entered=entered_proc,
        final_process=current_proc,
        transitions=transitions,
        subprocesses_run=sub_names,
        spoken=ctx.spoken,
        dispatched=ctx.dispatched,
        logs=ctx.logs,
        telemetry=ctx.telemetry,
        working_memory=wm,
        state=store,
    )


def load_custom_blueprint(path: str) -> SoulBlueprint:
    """Dynamically load a user-authored Python blueprint exporting `BLUEPRINT` or `build_blueprint()`."""
    bp_path = Path(path).resolve()
    if not bp_path.is_file():
        raise FileNotFoundError(f"soul blueprint file not found: {path}")
    spec = importlib.util.spec_from_file_location(f"custom_soul_{bp_path.stem}", bp_path)
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load Python module from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if hasattr(module, "build_blueprint") and callable(module.build_blueprint):
        bp = module.build_blueprint()
    elif hasattr(module, "BLUEPRINT"):
        bp = module.BLUEPRINT
    else:
        raise ValueError(f"{path} must export `BLUEPRINT: SoulBlueprint` or `build_blueprint() -> SoulBlueprint`")
    if not isinstance(bp, SoulBlueprint):
        raise ValueError(f"{path} did not return a SoulBlueprint instance")
    return bp
