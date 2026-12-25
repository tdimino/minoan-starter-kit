"""Codex CLI runner for subq-orchestrator: run SubQ Savant 1.5 inside `codex exec` with local shell/file tools.

Supports OpenRouter (default, `https://openrouter.ai/api/v1/responses`, `subquadratic/subq-savant-1.5`)
and direct SubQ (`--via subq`, `https://api.subq.ai/v1/responses`, `subq-savant-1.5` / `subq-savant-latest`).
Uses `--ignore-user-config` + `-c` provider overrides + a cached 4M-context model catalog so the user's
`~/.codex/config.toml` is never modified or shadowed.

Provides live session-log spend metering (`--max-usd`), default session persistence + `--resume`,
direct `pty.openpty()` process-group control (no `script(1)` orphan sessions), signal/timeout
accounting for stopped runs, triangular multi-call cost estimation, and bounded tool output.
"""
from __future__ import annotations

import errno
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

try:
    import pty as pty_mod
except ImportError:  # pragma: no cover (non-POSIX)
    pty_mod = None  # type: ignore[assignment]

import savant_client as sc

CODEX_SUPPORTED_ROUTES = ("openrouter", "subq")
CODEX_BASELINE_PROMPT_TOKENS = 16_000  # Empirically measured Codex system/tool/skills prompt overhead (~14.3K on v0.180)
DEFAULT_TOOL_OUTPUT_TOKEN_LIMIT = 2_500  # ~10K chars (vs Codex's ~10K-token / ~40K-char default)
DEFAULT_CAP_POLL_INTERVAL = 3.0
DEFAULT_EST_GROWTH_TOKENS = 2_200
DEFAULT_EST_OUT_PER_CALL = 1_800

WRITE_PROFILES = {"builder"}
TOOL_REQUIRED_PROFILES = {"reader", "synthesizer", "reviewer", "adjudicator", "architect", "builder", "seer"}
PROFILE_DEFAULT_EST_CALLS = {
    "chat": 4,
    "raw": 12,
    "extractor": 12,
    "seer": 20,
    "builder": 30,
    "architect": 30,
    "reader": 45,
    "synthesizer": 45,
    "reviewer": 50,
    "adjudicator": 60,
}

_SAFE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{3,}$")
_PTY_PREFIX_RE = re.compile(r"^(?:\x04|\^D\x08*|\x08|\s)+")


@dataclass
class CodexResult:
    content: str = ""
    thread_id: str = ""
    session_log: str = ""
    returncode: int = 0
    turns: int = 0
    api_calls: int = 0
    peak_context_tokens: int = 0
    commands: list[str] = field(default_factory=list)
    files_changed: list[str] = field(default_factory=list)
    input_tokens: int = 0
    cached_input_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    stopped_reason: str = ""  # "", "cap", "daily_cap", "signal", "timeout", "external_stop"
    stop_signal: int = 0
    error: str = ""
    seconds: float = 0.0
    raw_events: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)


def codex_binary() -> str | None:
    override = os.environ.get("SUBQ_ORCH_CODEX_BIN", "").strip()
    if override:
        return override
    return shutil.which("codex")


def codex_version(binary: str | None = None) -> str | None:
    exe = binary or codex_binary()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            lines = (out.stdout or out.stderr or "").strip().splitlines()
            return lines[0].strip() if lines else None
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def codex_sessions_dir() -> Path:
    override = os.environ.get("SUBQ_ORCH_CODEX_SESSIONS_DIR", "").strip()
    if override:
        return Path(override)
    codex_home = os.environ.get("CODEX_HOME", "").strip()
    if codex_home:
        return Path(codex_home) / "sessions"
    return Path.home() / ".codex" / "sessions"


def validate_session_id(session_id: str) -> str:
    sid = session_id.strip()
    if not sid or "/" in sid or "\\" in sid or ".." in sid or not _SAFE_SESSION_ID_RE.match(sid):
        raise sc.ClientError(f"invalid Codex session ID '{session_id}' (expected >=4 safe characters, e.g. thread UUID)", usage=True)
    return sid


def find_session_log(thread_id: str, sessions_dir: Path | None = None) -> Path | None:
    sid = (thread_id or "").strip()
    if not sid or "/" in sid or "\\" in sid or ".." in sid or not _SAFE_SESSION_ID_RE.match(sid):
        return None
    root = sessions_dir or codex_sessions_dir()
    if not root.is_dir():
        return None
    # Require boundary before sid (`<sid>.jsonl`, `...-<sid>.jsonl`, or `..._<sid>.jsonl`) so short suffixes never collide.
    boundary_re = re.compile(rf"(?:^|[-_]){re.escape(sid)}\.jsonl$")
    try:
        matches = [p for p in root.rglob(f"*{sid}.jsonl") if boundary_re.search(p.name)]
    except OSError:
        return None
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    matches.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0.0, reverse=True)
    return matches[0]


def _safe_nonneg_int(val: Any) -> int:
    try:
        return max(int(val or 0), 0)
    except (TypeError, ValueError):
        return 0


def _extract_token_snapshot(line: str) -> tuple[dict[str, int] | None, int]:
    """Extract (total_token_usage, last_input_tokens) from a Codex session JSONL `token_count` line."""
    if '"token_count"' not in line:
        return None, 0
    try:
        ev = json.loads(line)
    except json.JSONDecodeError:
        return None, 0
    if not isinstance(ev, dict):
        return None, 0
    payload = ev.get("payload")
    if not isinstance(payload, dict) or payload.get("type") != "token_count":
        return None, 0
    info = payload.get("info")
    if not isinstance(info, dict):
        return None, 0
    tot = info.get("total_token_usage")
    last = info.get("last_token_usage")
    last_in = _safe_nonneg_int(last.get("input_tokens")) if isinstance(last, dict) else 0
    if not isinstance(tot, dict):
        return None, last_in
    inp = _safe_nonneg_int(tot.get("input_tokens"))
    snap = {
        "input_tokens": inp,
        "cached_input_tokens": min(_safe_nonneg_int(tot.get("cached_input_tokens")), inp),
        "output_tokens": _safe_nonneg_int(tot.get("output_tokens")),
        "reasoning_output_tokens": _safe_nonneg_int(tot.get("reasoning_output_tokens")),
    }
    return snap, last_in


class SessionUsageTracker:
    """Incrementally tails a Codex session JSONL for `token_count` updates in O(new bytes)."""

    def __init__(self, path: Path):
        self.path = path
        self._offset = 0
        self._buf = ""
        self.total_usage: dict[str, int] = {
            "input_tokens": 0,
            "cached_input_tokens": 0,
            "output_tokens": 0,
            "reasoning_output_tokens": 0,
        }
        self.api_calls: int = 0
        self.peak_context_tokens: int = 0

    def _reset(self) -> None:
        self._offset = 0
        self._buf = ""
        self.total_usage = {
            "input_tokens": 0,
            "cached_input_tokens": 0,
            "output_tokens": 0,
            "reasoning_output_tokens": 0,
        }
        self.api_calls = 0
        self.peak_context_tokens = 0

    def poll(self) -> dict[str, int]:
        try:
            size = self.path.stat().st_size
            if size < self._offset:
                self._reset()
            with self.path.open("r", encoding="utf-8", errors="replace") as fh:
                fh.seek(self._offset)
                chunk = fh.read()
                self._offset = fh.tell()
        except OSError:
            return dict(self.total_usage)

        if not chunk:
            return dict(self.total_usage)

        data = self._buf + chunk
        lines = data.splitlines(keepends=True)
        if lines and not (lines[-1].endswith("\n") or lines[-1].endswith("\r")):
            self._buf = lines.pop()
        else:
            self._buf = ""

        for line in lines:
            snap, last_in = _extract_token_snapshot(line)
            if last_in > self.peak_context_tokens:
                self.peak_context_tokens = last_in
            if snap is not None and snap != self.total_usage:
                self.api_calls += 1
                self.total_usage = snap
        return dict(self.total_usage)


def read_session_usage(log_path: Path) -> tuple[dict[str, int], int, int]:
    """Read full session JSONL returning (total_usage, api_calls, peak_context_tokens)."""
    tracker = SessionUsageTracker(log_path)
    usage = tracker.poll()
    # Handle a final line without trailing newline if the process exited abruptly.
    if tracker._buf:
        snap, last_in = _extract_token_snapshot(tracker._buf)
        if last_in > tracker.peak_context_tokens:
            tracker.peak_context_tokens = last_in
        if snap is not None and snap != tracker.total_usage:
            tracker.api_calls += 1
            tracker.total_usage = snap
            usage = dict(snap)
    return usage, tracker.api_calls, tracker.peak_context_tokens


def subtract_usage(after: dict[str, int], before: dict[str, int] | None) -> dict[str, int]:
    b = before or {}
    inp = max(_safe_nonneg_int(after.get("input_tokens")) - _safe_nonneg_int(b.get("input_tokens")), 0)
    cached = max(_safe_nonneg_int(after.get("cached_input_tokens")) - _safe_nonneg_int(b.get("cached_input_tokens")), 0)
    out = max(_safe_nonneg_int(after.get("output_tokens")) - _safe_nonneg_int(b.get("output_tokens")), 0)
    reas = max(_safe_nonneg_int(after.get("reasoning_output_tokens")) - _safe_nonneg_int(b.get("reasoning_output_tokens")), 0)
    cached = min(cached, inp)
    return {
        "input_tokens": inp,
        "cached_input_tokens": cached,
        "output_tokens": out,
        "reasoning_output_tokens": reas,
    }


def compute_usage_cost(
    usage: dict[str, int],
    *,
    price_in: float,
    price_cached: float,
    price_out: float,
) -> float:
    inp = _safe_nonneg_int(usage.get("input_tokens"))
    cached = min(_safe_nonneg_int(usage.get("cached_input_tokens")), inp)
    uncached = max(inp - cached, 0)
    out = _safe_nonneg_int(usage.get("output_tokens"))
    return uncached * price_in + cached * price_cached + out * price_out


def estimate_codex_cost(
    *,
    first_turn_in: int,
    est_calls: int,
    growth_per_call: int = DEFAULT_EST_GROWTH_TOKENS,
    out_per_call: int = DEFAULT_EST_OUT_PER_CALL,
    price_in: float,
    price_cached: float,
    price_out: float,
) -> dict[str, Any]:
    """Model quadratic (triangular) cached-input growth across an N-call tool loop.

    Call 0 sends `first_turn_in` uncached. Each subsequent call k (1..N-1) resends the entire
    growing conversation `first_turn_in + (k-1)*g` from prefix cache plus `g` newly appended
    uncached tokens (tool output + prior assistant call).
    """
    n = max(int(est_calls), 1)
    g = max(int(growth_per_call), 0)
    o = max(int(out_per_call), 0)
    uncached_in = first_turn_in + (n - 1) * g
    cached_in = (n - 1) * first_turn_in + ((n - 1) * (n - 2) // 2) * g
    total_out = n * o
    peak_context = first_turn_in + (n - 1) * g
    est_usd = uncached_in * price_in + cached_in * price_cached + total_out * price_out
    return {
        "calls": n,
        "first_call_in": first_turn_in,
        "peak_context_tokens": peak_context,
        "uncached_in_tokens": uncached_in,
        "cached_in_tokens": cached_in,
        "output_tokens": total_out,
        "estimated_usd": est_usd,
    }


def _toml_str(val: str) -> str:
    # TOML 1.0 basic strings forbid unescaped U+007F (DEL), which json.dumps leaves literal.
    return json.dumps(val, ensure_ascii=False).replace("\x7f", "\\u007f")


def _supported_efforts_for(route: str) -> list[dict[str, str]]:
    if route == "openrouter":
        return [
            {"effort": "minimal", "description": "Minimal reasoning"},
            {"effort": "low", "description": "Fastest"},
            {"effort": "medium", "description": "Balanced (recommended for 32K OpenRouter cap)"},
            {"effort": "high", "description": "Deep"},
            {"effort": "xhigh", "description": "Extra deep"},
            {"effort": "max", "description": "Deepest"},
        ]
    return [
        {"effort": "low", "description": "Fastest"},
        {"effort": "high", "description": "Default"},
        {"effort": "max", "description": "Deepest"},
    ]


def ensure_codex_catalog(model_id: str, route: str, *, binary: str | None = None, force: bool = False) -> Path:
    """Generate and cache a 4M-context Codex model catalog JSON for Savant without touching ~/.codex/config.toml."""
    exe = binary or codex_binary()
    if not exe:
        raise sc.ClientError("Codex CLI (`codex`) not found on PATH; install with `npm install -g @openai/codex`", usage=True)

    safe_slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", model_id)
    cat_path = sc.data_dir() / f"codex-catalog-{route}-{safe_slug}.json"
    ver = codex_version(exe) or "unknown"
    meta_path = sc.data_dir() / f"codex-catalog-{route}-{safe_slug}.meta"

    if not force and cat_path.exists() and meta_path.exists():
        try:
            if meta_path.read_text(encoding="utf-8").strip() == ver:
                return cat_path
        except OSError:
            pass

    try:
        proc = subprocess.run([exe, "debug", "models", "--bundled"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        raise sc.ClientError(f"failed to run `{exe} debug models --bundled`: {e}") from e
    if proc.returncode != 0:
        raise sc.ClientError(f"`{exe} debug models --bundled` exited {proc.returncode}: {(proc.stderr or proc.stdout).strip()[:300]}")
    try:
        bundled = json.loads(proc.stdout)
        template = dict((bundled.get("models") or [])[0])
    except (json.JSONDecodeError, IndexError, TypeError, AttributeError) as e:
        raise sc.ClientError(f"unexpected JSON from `{exe} debug models --bundled`: {e}") from e

    template.update({
        "slug": model_id,
        "display_name": f"SubQ Savant ({route})",
        "context_window": 4_194_304,
        "max_context_window": 4_194_304,
        "default_reasoning_level": "medium" if route == "openrouter" else "high",
        "supported_reasoning_levels": _supported_efforts_for(route),
        "service_tiers": [],
        "default_service_tier": None,
        "additional_speed_tiers": [],
        "apply_patch_tool_type": None,
        "supports_reasoning_summary_parameter": False,
        "support_verbosity": False,
    })

    sc.write_private_file(cat_path, json.dumps({"models": [template]}, indent=2, ensure_ascii=False) + "\n")
    sc.write_private_file(meta_path, ver + "\n")
    return cat_path


def build_codex_instructions(
    profile_name: str,
    persona_text: str,
    *,
    sandbox: str,
    structured_json: bool = False,
    two_stage_schema: bool = False,
    schema_hint_path: str | None = None,
    max_tool_tokens: int | None = DEFAULT_TOOL_OUTPUT_TOKEN_LIMIT,
) -> str:
    """Wrap a subq-orchestrator persona for interactive Codex CLI execution with local tools."""
    write_rule = (
        "You have workspace write access; make minimal, well-tested changes and report exact files modified."
        if sandbox != "read-only"
        else "You are running in a read-only sandbox; inspect files and run read-only checks/tests without modifying project files."
    )
    if two_stage_schema:
        schema_ref = f" (`{schema_hint_path}`)" if schema_hint_path else ""
        format_rule = (
            f"Two-stage structured output is active: use local tools to research and verify every item completely first. "
            f"Write a complete, evidence-backed final report containing every field, exact quoted evidence, and command "
            f"required by the target schema{schema_ref}; a separate post-processing stage will format your report into strict JSON."
        )
    elif structured_json:
        format_rule = (
            "Strict JSON schema output is enabled: return ONLY valid JSON conforming to the provided schema "
            "(override any Markdown Output template below)."
        )
    else:
        format_rule = (
            'When citing files in your final report, use exact `[path/to/file:L12]` or `[path/to/file:L12-L15] "exact words"` '
            "verbatim quotes (single outer straight double quotes, under 25 words) so the post-run citation checker can verify them."
        )

    cap_note = f" (runtime tool output cap: ~{max_tool_tokens:,} tokens)" if (max_tool_tokens and max_tool_tokens > 0) else ""
    efficiency_rules = (
        "## Tool & Context Discipline\n"
        f"- Keep command outputs short{cap_note}: every byte printed to stdout/stderr stays in conversation history and is re-sent "
        "and re-billed on every later API call. Bound queries with `--limit`, `| head -n 60`, or compact JSON field projections instead of dumping whole tables or files.\n"
        "- Batch related lookups into one shell loop or one Python script instead of issuing one tool call per term.\n"
        "- Avoid rapid polling on slow commands: pass a generous `yield_time_ms` (30000-60000) upfront for Python/database/corpus queries, "
        "and wait at least 15000-30000 ms between polls because each poll resends the entire conversation.\n"
    )

    header = (
        f"# SubQ Savant Agent Mode (via Codex CLI, profile={profile_name})\n\n"
        f"You are SubQ Savant running inside Codex CLI with local file inspection and sandboxed shell tools. {write_rule}\n"
        f"{format_rule}\n\n"
        f"{efficiency_rules}"
    )
    if not persona_text.strip():
        return header
    return f"{header}\n{persona_text.strip()}\n"


def _terminate_pg(proc: subprocess.Popen, grace: float = 5.0) -> None:
    """Terminate the entire child process group (`codex` + any spawned tool subprocesses)."""
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError:
        try:
            proc.terminate()
        except OSError:
            return
    deadline = time.monotonic() + grace
    while proc.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass


def _parse_jsonl_output(raw_stdout: str, api_key: str) -> tuple[CodexResult, str]:
    """Parse Codex `--json` JSONL events while ignoring non-JSON PTY/logging lines."""
    res = CodexResult()
    last_agent_text = ""
    transient_error = ""
    for raw_line in raw_stdout.splitlines():
        line = _PTY_PREFIX_RE.sub("", raw_line.replace("\r", "")).strip()
        if not line:
            continue
        if not line.startswith("{"):
            res.diagnostics.append(sc._scrub_secrets(line, api_key))
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            res.diagnostics.append(sc._scrub_secrets(line, api_key))
            continue
        if not isinstance(ev, dict):
            continue
        res.raw_events.append(ev)
        etype = str(ev.get("type") or "")
        if etype == "thread.started":
            res.thread_id = str(ev.get("thread_id") or res.thread_id)
        elif etype == "turn.completed":
            res.turns += 1
            usage = ev.get("usage") or {}
            res.input_tokens += _safe_nonneg_int(usage.get("input_tokens"))
            res.cached_input_tokens += _safe_nonneg_int(usage.get("cached_input_tokens"))
            res.output_tokens += _safe_nonneg_int(usage.get("output_tokens"))
            res.reasoning_tokens += _safe_nonneg_int(usage.get("reasoning_output_tokens"))
        elif etype == "item.completed":
            item = ev.get("item") or {}
            itype = str(item.get("type") or "")
            if itype == "agent_message" and item.get("text"):
                last_agent_text = str(item["text"])
            elif itype == "command_execution":
                cmd = sc._scrub_secrets(str(item.get("command") or "").strip(), api_key)
                if cmd:
                    res.commands.append(cmd)
            elif itype == "file_change":
                for ch in item.get("changes") or []:
                    if isinstance(ch, dict) and ch.get("path"):
                        res.files_changed.append(str(ch["path"]))
        elif etype == "turn.failed":
            err = ev.get("error")
            raw_msg = err.get("message") if isinstance(err, dict) else err
            msg = str(raw_msg or "").strip()
            res.error = sc._scrub_secrets(msg or "codex turn failed", api_key)
        elif etype == "error":
            msg = str(ev.get("message") or "").strip()
            if msg:
                transient_error = sc._scrub_secrets(msg, api_key)
                res.diagnostics.append(transient_error)
    res.cached_input_tokens = min(res.cached_input_tokens, res.input_tokens)
    # Only promote transient `error` events (e.g. "Reconnecting... 1/5") if no turn actually completed.
    if transient_error and not res.error and res.turns == 0:
        res.error = transient_error
    return res, last_agent_text


def _cap_poll_interval() -> float:
    raw = os.environ.get("SUBQ_ORCH_CAP_POLL_S", "").strip()
    if raw:
        try:
            val = float(raw)
            if 0.02 <= val <= 60.0:
                return val
        except ValueError:
            pass
    return DEFAULT_CAP_POLL_INTERVAL


def run_codex_savant(
    *,
    prompt: str,
    model_id: str,
    route: str,
    effort: str,
    api_key: str,
    developer_instructions: str,
    workdir: Path,
    sandbox: str = "read-only",
    images: list[Path] | None = None,
    schema_path: Path | None = None,
    worktree: bool = False,
    ephemeral: bool = False,
    resume_session: str | None = None,
    search: bool = False,
    timeout: float = 900.0,
    max_usd: float | None = None,
    daily_remaining_usd: float | None = None,
    pricing: dict[str, float] | None = None,
    max_tool_tokens: int | None = DEFAULT_TOOL_OUTPUT_TOKEN_LIMIT,
    on_event: Callable[[dict[str, Any]], None] | None = None,
    on_progress: Callable[[dict[str, Any]], None] | None = None,
    external_stop: threading.Event | None = None,
    install_signal_handlers: bool = True,
    binary: str | None = None,
) -> CodexResult:
    """Execute `codex exec` (or `codex exec ... resume <id>`) routed to SubQ Savant 1.5 over Responses API."""
    if route not in CODEX_SUPPORTED_ROUTES:
        raise sc.ClientError(
            f"`codex` mode requires --via openrouter or --via subq (Responses API), not '{route}'",
            usage=True,
        )
    if ephemeral and max_usd is not None:
        raise sc.ClientError(
            "--max-usd requires persisted session logs to meter live token spend; omit --ephemeral",
            usage=True,
        )
    if resume_session and ephemeral:
        raise sc.ClientError("cannot combine --resume with --ephemeral", usage=True)
    if resume_session:
        resume_session = validate_session_id(resume_session)

    exe = binary or codex_binary()
    if not exe:
        raise sc.ClientError("Codex CLI (`codex`) not found on PATH; install with `npm install -g @openai/codex`", usage=True)

    catalog_path = ensure_codex_catalog(model_id, route, binary=exe)
    base_url = sc.base_url_for(route)
    provider_name = sc.PROVIDERS[route]["name"]
    env_key_name = "OPENROUTER_API_KEY" if route == "openrouter" else "SUBQ_API_KEY"

    # Snapshot prior cumulative usage for `--resume` so live caps and ledger record incremental delta only.
    before_usage: dict[str, int] = {}
    before_calls = 0
    existing_log: Path | None = None
    if resume_session:
        existing_log = find_session_log(resume_session)
        if existing_log is not None:
            before_usage, before_calls, _ = read_session_usage(existing_log)
        elif max_usd is not None:
            raise sc.ClientError(
                f"cannot meter incremental --max-usd for --resume '{resume_session}': "
                f"no session log matching '*{resume_session}.jsonl' found under {codex_sessions_dir()} "
                f"(pass the session UUID printed as THREAD_ID=...)",
                usage=True,
            )

    with tempfile.NamedTemporaryFile(prefix="subq-codex-last-", suffix=".txt", delete=False) as tf:
        last_msg_path = Path(tf.name)

    try:
        argv: list[str] = [
            exe,
            "exec",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "-s", sandbox,
            "-C", str(workdir),
            "-m", model_id,
            "--effort", effort,
            "-c", 'approval_policy="never"',
            "-c", f"model_provider={_toml_str(route)}",
            "-c", f"model_providers.{route}.name={_toml_str(provider_name)}",
            "-c", f"model_providers.{route}.base_url={_toml_str(base_url)}",
            "-c", f"model_providers.{route}.env_key={_toml_str(env_key_name)}",
            "-c", f'model_providers.{route}.wire_api="responses"',
            "-c", f"model_catalog_json={_toml_str(str(catalog_path))}",
            "-c", f"developer_instructions={_toml_str(developer_instructions)}",
            "-o", str(last_msg_path),
            "--json",
        ]
        if max_tool_tokens is not None and max_tool_tokens > 0:
            argv.extend(["-c", f"tool_output_token_limit={int(max_tool_tokens)}"])
        if route == "openrouter":
            argv.extend(["-c", 'model_providers.openrouter.http_headers={ "X-Title" = "subq-orchestrator" }'])
        if ephemeral:
            argv.append("--ephemeral")
        if worktree:
            argv.append("--worktree")
        if search:
            argv.extend(["--web-search", "live"])
        if schema_path is not None:
            argv.extend(["--output-schema", str(schema_path)])

        safe_prompt = " - " if prompt.strip() == "-" else prompt
        if resume_session:
            argv.append("resume")
            for img in images or []:
                argv.extend(["-i", str(img)])
            argv.extend(["--", resume_session, safe_prompt])
        else:
            for img in images or []:
                argv.extend(["-i", str(img)])
            # Terminate options before prompt so variadic `-i` never consumes the prompt.
            # Avoid bare "-" which Codex CLI interprets as "read prompt from stdin".
            argv.extend(["--", safe_prompt])

        child_env = dict(os.environ)
        child_env[env_key_name] = api_key

        # Use direct `pty.openpty()` (instead of `script(1)`) so `codex` itself is the process-group
        # leader (`pgid == proc.pid`) and `os.killpg` cleanly stops `codex` + all child tools.
        use_pty = (os.environ.get("SUBQ_ORCH_NO_PTY") != "1") and (pty_mod is not None)
        master_fd: int | None = None
        slave_fd: int | None = None
        if use_pty:
            try:
                master_fd, slave_fd = pty_mod.openpty()
            except OSError:
                use_pty = False
                master_fd = slave_fd = None

        started = time.monotonic()
        try:
            proc = subprocess.Popen(
                argv,
                env=child_env,
                stdin=subprocess.DEVNULL,
                stdout=slave_fd if use_pty else subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                cwd=str(workdir),
            )
        except OSError as e:
            if master_fd is not None:
                os.close(master_fd)
            if slave_fd is not None:
                os.close(slave_fd)
            raise sc.ClientError(f"failed to launch Codex CLI: {e}") from e
        finally:
            if slave_fd is not None:
                try:
                    os.close(slave_fd)
                except OSError:
                    pass

        stdout_chunks: list[str] = []
        stderr_chunks: list[str] = []
        live_lock = threading.Lock()
        live_state: dict[str, Any] = {
            "thread_id": resume_session or "",
            "commands": 0,
            "stdout_usage": {
                "input_tokens": 0,
                "cached_input_tokens": 0,
                "output_tokens": 0,
                "reasoning_output_tokens": 0,
            },
        }
        stop_wake = threading.Event()
        signal_received: list[int] = [0]

        def _process_stdout_line(text: str) -> None:
            stdout_chunks.append(text)
            clean = _PTY_PREFIX_RE.sub("", text.replace("\r", "")).strip()
            if not clean.startswith("{"):
                return
            try:
                ev = json.loads(clean)
            except json.JSONDecodeError:
                return
            if not isinstance(ev, dict):
                return
            etype = str(ev.get("type") or "")
            if etype == "thread.started":
                tid = str(ev.get("thread_id") or "")
                if tid:
                    with live_lock:
                        live_state["thread_id"] = tid
            elif etype == "item.completed":
                item = ev.get("item") or {}
                if isinstance(item, dict) and item.get("type") == "command_execution":
                    with live_lock:
                        live_state["commands"] += 1
            elif etype == "turn.completed":
                usage = ev.get("usage") or {}
                if isinstance(usage, dict):
                    with live_lock:
                        su = live_state["stdout_usage"]
                        su["input_tokens"] += _safe_nonneg_int(usage.get("input_tokens"))
                        su["cached_input_tokens"] += _safe_nonneg_int(usage.get("cached_input_tokens"))
                        su["output_tokens"] += _safe_nonneg_int(usage.get("output_tokens"))
                        su["reasoning_output_tokens"] += _safe_nonneg_int(usage.get("reasoning_output_tokens"))
            if on_event is not None:
                try:
                    on_event(ev)
                except Exception:
                    pass

        def _read_stdout() -> None:
            try:
                if use_pty and master_fd is not None:
                    buf = ""
                    while True:
                        try:
                            chunk = os.read(master_fd, 4096)
                        except OSError as e:
                            if e.errno == errno.EIO:
                                break
                            break
                        if not chunk:
                            break
                        buf += chunk.decode("utf-8", "replace")
                        lines = buf.splitlines(keepends=True)
                        if lines and not (lines[-1].endswith("\n") or lines[-1].endswith("\r")):
                            buf = lines.pop()
                        else:
                            buf = ""
                        for ln in lines:
                            _process_stdout_line(ln)
                    if buf:
                        _process_stdout_line(buf)
                elif proc.stdout is not None:
                    for raw in proc.stdout:
                        _process_stdout_line(raw.decode("utf-8", "replace"))
            finally:
                if use_pty and master_fd is not None:
                    try:
                        os.close(master_fd)
                    except OSError:
                        pass
                elif proc.stdout is not None:
                    try:
                        proc.stdout.close()
                    except OSError:
                        pass
                stop_wake.set()

        def _read_stderr() -> None:
            assert proc.stderr is not None
            try:
                for raw in proc.stderr:
                    stderr_chunks.append(raw.decode("utf-8", "replace"))
            finally:
                try:
                    proc.stderr.close()
                except OSError:
                    pass

        t_out = threading.Thread(target=_read_stdout, daemon=True)
        t_err = threading.Thread(target=_read_stderr, daemon=True)
        t_out.start()
        t_err.start()

        prev_sigint = None
        prev_sigterm = None
        can_trap = install_signal_handlers and threading.current_thread() is threading.main_thread()
        if can_trap:
            def _handle_sig(signum: int, _frame: Any) -> None:
                signal_received[0] = signum
                stop_wake.set()

            prev_sigint = signal.signal(signal.SIGINT, _handle_sig)
            prev_sigterm = signal.signal(signal.SIGTERM, _handle_sig)

        tracker: SessionUsageTracker | None = SessionUsageTracker(existing_log) if existing_log is not None else None
        tracker_tid = resume_session or ""
        if tracker is not None:
            tracker.poll()
        stopped_reason = ""
        stop_sig = 0
        last_delta_cost = 0.0
        poll_interval = _cap_poll_interval()
        last_log_scan = 0.0
        warned_missing_log = False

        try:
            while proc.poll() is None:
                if signal_received[0]:
                    stop_sig = signal_received[0]
                    stopped_reason = "signal"
                    _terminate_pg(proc)
                    break
                if external_stop is not None and external_stop.is_set():
                    stopped_reason = "external_stop"
                    _terminate_pg(proc)
                    break

                elapsed_now = time.monotonic() - started
                if timeout is not None and elapsed_now >= timeout:
                    stopped_reason = "timeout"
                    _terminate_pg(proc)
                    break

                with live_lock:
                    cur_tid = live_state["thread_id"]
                    cur_cmds = live_state["commands"]
                    su_snap = dict(live_state["stdout_usage"])

                # Discover or re-resolve session log if thread_id changed (e.g. resume alias -> UUID).
                if not ephemeral and cur_tid and (tracker is None or (tracker_tid and cur_tid != tracker_tid)):
                    now_m = time.monotonic()
                    if now_m - last_log_scan >= min(poll_interval, 1.0):
                        last_log_scan = now_m
                        found = find_session_log(cur_tid)
                        if found is not None:
                            tracker = SessionUsageTracker(found)
                            tracker_tid = cur_tid
                        elif max_usd is not None and not warned_missing_log and elapsed_now > max(poll_interval * 3, 10.0):
                            warned_missing_log = True
                            print(
                                f"Warning: no Codex session log found yet for thread {cur_tid} under {codex_sessions_dir()}; "
                                "falling back to turn.completed metering until log appears.",
                                file=sys.stderr,
                            )

                if pricing is not None:
                    if tracker is not None:
                        cur_usage = tracker.poll()
                        delta = subtract_usage(cur_usage, before_usage)
                        live_calls = max(tracker.api_calls - before_calls, 0)
                        live_peak = tracker.peak_context_tokens
                        live_log = str(tracker.path)
                    else:
                        # Fallback to stdout `turn.completed` totals when ephemeral or before session log appears.
                        delta = su_snap
                        live_calls = 0
                        live_peak = 0
                        live_log = ""
                    last_delta_cost = compute_usage_cost(
                        delta,
                        price_in=pricing["price_in"],
                        price_cached=pricing["price_cached"],
                        price_out=pricing["price_out"],
                    )
                    if on_progress is not None and (tracker is not None or delta["input_tokens"] > 0 or cur_cmds > 0):
                        try:
                            on_progress({
                                "thread_id": cur_tid,
                                "session_log": live_log,
                                "commands": cur_cmds,
                                "api_calls": live_calls,
                                "peak_context_tokens": live_peak,
                                "cost_usd": last_delta_cost,
                                "elapsed_s": round(elapsed_now, 1),
                            })
                        except Exception:
                            pass
                    if max_usd is not None and last_delta_cost >= max_usd:
                        stopped_reason = "cap"
                        _terminate_pg(proc)
                        break
                    if daily_remaining_usd is not None and last_delta_cost >= daily_remaining_usd:
                        stopped_reason = "daily_cap"
                        _terminate_pg(proc)
                        break

                wait_target = poll_interval
                if timeout is not None:
                    wait_target = min(wait_target, max(timeout - (time.monotonic() - started), 0.02))
                if external_stop is not None:
                    # Slice wait so batch `shared_stop` wakes worker promptly instead of sleeping full poll_interval.
                    deadline_wait = time.monotonic() + wait_target
                    while time.monotonic() < deadline_wait:
                        if external_stop.is_set() or signal_received[0] or proc.poll() is not None:
                            break
                        if stop_wake.wait(timeout=min(0.15, max(deadline_wait - time.monotonic(), 0.01))):
                            break
                else:
                    stop_wake.wait(timeout=wait_target)
                if not signal_received[0] and (external_stop is None or not external_stop.is_set()):
                    stop_wake.clear()
        finally:
            if proc.poll() is None:
                _terminate_pg(proc)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                _terminate_pg(proc, grace=0.5)
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            t_out.join(timeout=5)
            t_err.join(timeout=5)
            if can_trap:
                if prev_sigint is not None:
                    signal.signal(signal.SIGINT, prev_sigint)
                if prev_sigterm is not None:
                    signal.signal(signal.SIGTERM, prev_sigterm)

        # Catch signals that arrived right at process-exit boundary before handlers were restored.
        if not stopped_reason and signal_received[0]:
            stopped_reason = "signal"
            stop_sig = signal_received[0]

        elapsed = round(time.monotonic() - started, 2)
        out_txt = "".join(stdout_chunks)
        err_txt = "".join(stderr_chunks)
        res, last_agent = _parse_jsonl_output(out_txt, api_key)
        if not res.thread_id and resume_session:
            res.thread_id = resume_session
        res.seconds = elapsed
        res.stopped_reason = stopped_reason
        res.stop_signal = stop_sig

        if err_txt:
            for line in err_txt.splitlines():
                s = line.strip()
                if s:
                    res.diagnostics.append(sc._scrub_secrets(s, api_key))

        # Reconcile final usage from persisted session JSONL (captures mid-turn stops, failed turns, & reasoning tokens).
        final_log = (
            tracker.path
            if (tracker is not None and (not res.thread_id or tracker_tid == res.thread_id))
            else (find_session_log(res.thread_id) if (not ephemeral and res.thread_id) else None)
        )
        if final_log is not None and final_log.exists():
            res.session_log = str(final_log)
            after_usage, after_calls, peak_ctx = read_session_usage(final_log)
            delta = subtract_usage(after_usage, before_usage)
            res.api_calls = max(after_calls - before_calls, 0)
            res.peak_context_tokens = peak_ctx
            if (
                (res.input_tokens == 0 and res.output_tokens == 0)
                or delta["input_tokens"] > res.input_tokens
                or delta["output_tokens"] > res.output_tokens
            ):
                res.input_tokens = delta["input_tokens"]
                res.cached_input_tokens = delta["cached_input_tokens"]
                res.output_tokens = delta["output_tokens"]
                res.reasoning_tokens = max(res.reasoning_tokens, delta["reasoning_output_tokens"])
            else:
                res.reasoning_tokens = max(res.reasoning_tokens, delta["reasoning_output_tokens"])
        res.cached_input_tokens = min(res.cached_input_tokens, res.input_tokens)

        file_text = ""
        try:
            if last_msg_path.exists():
                file_text = last_msg_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            pass
        res.content = file_text or last_agent.strip()

        final_cost = (
            compute_usage_cost(
                {
                    "input_tokens": res.input_tokens,
                    "cached_input_tokens": res.cached_input_tokens,
                    "output_tokens": res.output_tokens,
                },
                price_in=pricing["price_in"],
                price_cached=pricing["price_cached"],
                price_out=pricing["price_out"],
            )
            if pricing is not None
            else last_delta_cost
        )

        if stopped_reason == "timeout":
            res.returncode = 124
            res.error = f"codex exec timed out after {timeout:g}s"
        elif stopped_reason == "cap":
            res.returncode = 125
            res.error = f"stopped at --max-usd cap (${final_cost:.4f} >= ${max_usd:.2f})"
        elif stopped_reason == "daily_cap":
            res.returncode = 125
            res.error = f"stopped at daily spend ceiling (+${final_cost:.4f} >= remaining ${daily_remaining_usd:.2f})"
        elif stopped_reason == "signal":
            res.returncode = 128 + stop_sig
            res.error = f"stopped by signal {stop_sig}"
        elif stopped_reason == "external_stop":
            res.returncode = 125
            res.error = "stopped by batch budget controller"
        else:
            res.returncode = proc.returncode if proc.returncode is not None else 1
            if res.returncode != 0 and not res.error:
                tail = " | ".join(res.diagnostics[-3:]) if res.diagnostics else f"exit code {res.returncode}"
                res.error = sc._scrub_secrets(f"codex exec failed ({res.returncode}): {tail}", api_key)
        return res
    finally:
        try:
            last_msg_path.unlink(missing_ok=True)
        except OSError:
            pass
