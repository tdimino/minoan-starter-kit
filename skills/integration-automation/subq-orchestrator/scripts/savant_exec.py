#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""subq-orchestrator CLI: delegate 4M-context tasks to SubQ Savant, 384K typed decisions to SubQ Snap,
or stateful Open Souls cognitive turns (`Artifex Maximus` or custom blueprints) combining Snap + Savant.

  savant_exec.py estimate    <profile> "<brief>" [--context PATH ...] [--attach FILE ...] [--reasoning low|high|max]
  savant_exec.py run         <profile> "<brief>" [--context PATH ...] [--attach FILE ...] [--approved-usd N]
  savant_exec.py snap        ["<question>"] [--type noul|choice|score] [--context PATH ...] [--questions-file FILE]
  savant_exec.py soul        "<perception>" [--soul-id ID] [--blueprint FILE.py] [--context PATH ...] [--scene ...]
  savant_exec.py soul-status [--soul-id ID] | soul-reset [--soul-id ID]
  savant_exec.py status | models | spend | failures | verify <output.md>

Exit codes:
  0 done
  1 API or stream failure
  2 CLI usage / invalid parameter
  3 cost gate (.claude/rules/paid-api-spend.md $0 gate, gate_usd $0.50, or daily_ceiling_usd $10.00)
  4 empty or truncated answer (finish_reason == "length")
  5 egress guard (API key, credentials file, or denied email address)
  6 served by a different model family
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import math
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import citations as ct  # noqa: E402
import context_pack as cp  # noqa: E402
import savant_client as sc  # noqa: E402
import soul_engine as se_mod  # noqa: E402
from souls import artifex_maximus as am_mod  # noqa: E402

SKILL_DIR = Path(__file__).resolve().parent.parent
EXIT_OK, EXIT_API, EXIT_USAGE, EXIT_GATE, EXIT_EMPTY, EXIT_EGRESS, EXIT_MODEL = 0, 1, 2, 3, 4, 5, 6

PROFILE_ALIASES = {
    "default": "reader",
    "repo-reader": "reader",
    "researcher": "reader",
    "corpus-synthesizer": "synthesizer",
}

DEFAULTS = {
    "gate_usd": 0.50,
    "daily_ceiling_usd": 10.00,
    "input_margin": 1.15,
    "egress_denylist": [],
    "answer_tokens": 8000,
    "max_file_mb": 8.0,
    "provider_priority": ["subq", "baseten", "anyrouter"],
    "profiles": {
        "reader": {"model": "savant", "effort": "high", "answer_tokens": 8000},
        "synthesizer": {"model": "savant", "effort": "high", "answer_tokens": 12000},
        "reviewer": {"model": "savant", "effort": "high", "answer_tokens": 8000},
        "adjudicator": {"model": "savant", "effort": "max", "answer_tokens": 8000},
        "architect": {"model": "savant", "effort": "high", "answer_tokens": 10000},
        "builder": {"model": "savant", "effort": "high", "answer_tokens": 16000},
        "extractor": {"model": "savant", "effort": "low", "answer_tokens": 16000},
        "seer": {"model": "savant", "effort": "high", "answer_tokens": 8000},
        "chat": {"model": "savant", "effort": "low", "answer_tokens": 8000},
        "raw": {"model": "savant", "effort": "high", "answer_tokens": 8000},
    },
}


class Usage(Exception):
    """CLI or argument error; exit 2."""


class Egress(Exception):
    def __init__(self, findings: list[cp.Finding]):
        super().__init__("egress guard")
        self.findings = findings


def load_config() -> dict:
    config = json.loads(json.dumps(DEFAULTS))
    path = Path(os.environ.get("SUBQ_ORCH_CONFIG", SKILL_DIR / "config.json"))
    try:
        if path.exists():
            user = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(user, dict):
                raise Usage(f"config file {path} must contain a JSON object")
            for k, v in (user.pop("profiles", None) or {}).items():
                if isinstance(v, dict):
                    config["profiles"].setdefault(k, {"model": "savant", "effort": "high", "answer_tokens": 8000}).update(v)
            config.update(user)
    except json.JSONDecodeError as e:
        raise Usage(f"invalid JSON in {path}: {e}") from e
    except OSError:
        pass
    return config


def agents_dir() -> Path:
    return Path(os.environ.get("SUBQ_ORCH_AGENTS", SKILL_DIR / "agents"))


def find_spend_rule(*roots: Path | str | None) -> Path | None:
    """Check CWD and all target/context/output directories for `.claude/rules/paid-api-spend.md`."""
    checked: set[Path] = set()
    candidates: list[Path] = [Path.cwd()]
    for raw in roots:
        if not raw:
            continue
        try:
            p = Path(raw)
            base = p if p.is_dir() else p.parent
            candidates.append(base.resolve())
        except OSError:
            continue

    for start in candidates:
        for d in (start, *start.parents):
            if d in checked:
                continue
            checked.add(d)
            rule = d / ".claude/rules/paid-api-spend.md"
            try:
                if rule.exists():
                    return rule
            except OSError:
                continue
    return None


def ledger_path() -> Path:
    return sc.data_dir() / "ledger.jsonl"


def failures_path() -> Path:
    return sc.data_dir() / "failures.jsonl"


def _append_jsonl(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, line)
    finally:
        os.close(fd)


def append_ledger(entry: dict) -> None:
    _append_jsonl(ledger_path(), entry)


def append_failure(entry: dict) -> None:
    _append_jsonl(failures_path(), entry)


def _read_jsonl(path: Path) -> list[dict]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: list[dict] = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def read_ledger() -> list[dict]:
    return _read_jsonl(ledger_path())


def read_failures() -> list[dict]:
    return _read_jsonl(failures_path())


def spent(entries: list[dict], prefix: str) -> float:
    total = 0.0
    for e in entries:
        if not str(e.get("time", "")).startswith(prefix):
            continue
        try:
            c = float(e.get("cost") or 0.0)
            if math.isfinite(c) and c > 0:
                total += c
        except (TypeError, ValueError):
            continue
    return total


def check_daily_ceiling(ceiling: float, config: dict) -> str | None:
    """Serialize daily spend check under an advisory lockfile so concurrent launches see consistent totals."""
    lock_file = sc.data_dir() / ".spend.lock"
    fd = os.open(lock_file, os.O_WRONLY | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        today = spent(read_ledger(), dt.datetime.now().strftime("%Y-%m-%d"))
        daily_cap = float(config["daily_ceiling_usd"])
        if today + ceiling > daily_cap:
            return (
                f"Daily ceiling: ${today:.4f} spent today plus ceiling ${ceiling:.4f} exceeds "
                f"${daily_cap:.2f} (daily_ceiling_usd in config.json)."
            )
        return None
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _validate_numeric_flags(args) -> None:
    approved = getattr(args, "approved_usd", None)
    if approved is not None and (not math.isfinite(approved) or approved < 0):
        raise Usage("--approved-usd must be a finite non-negative number")

    ans_tok = getattr(args, "answer_tokens", None)
    if ans_tok is not None and ans_tok < 1:
        raise Usage("--answer-tokens must be >= 1")

    reas_tok = getattr(args, "reasoning_tokens", None)
    if reas_tok is not None and reas_tok < 0:
        raise Usage("--reasoning-tokens must be >= 0")

    max_mb = getattr(args, "max_file_mb", None)
    if max_mb is not None and (not math.isfinite(max_mb) or max_mb <= 0):
        raise Usage("--max-file-mb must be a positive finite number")

    timeout = getattr(args, "timeout", None)
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise Usage("--timeout must be a positive finite number")


def canonical_profile(name: str, config: dict) -> tuple[str, dict]:
    low = name.strip().lower()
    if low == "snap":
        raise Usage("use `savant_exec.py snap ... --estimate` to quote SubQ Snap calls, or `savant_exec.py snap ...` to run them")
    if low == "soul":
        raise Usage("use `savant_exec.py soul ... --estimate` to quote Open Souls turns, or `savant_exec.py soul ...` to run them")
    canon = PROFILE_ALIASES.get(low, low)
    profile = config["profiles"].get(canon)
    if profile is None:
        known = ", ".join(sorted(set(config["profiles"]) | set(PROFILE_ALIASES)))
        raise Usage(f"unknown profile '{name}'; available profiles: {known}")
    return canon, profile


def _validate_schema(schema_path: str | None, addresses: list[str], exempt: set[str]) -> tuple[dict | None, int]:
    if not schema_path:
        return None, 0
    sp = Path(schema_path)
    if cp.is_forbidden_path(schema_path):
        raise Egress([cp.Finding(schema_path, 0, "credentials file")])
    if not sp.is_file():
        raise Usage(f"schema file not found: {schema_path}")
    real = sp.resolve()
    shown = cp._display(real)
    if cp.is_forbidden_path(schema_path, shown, real):
        raise Egress([cp.Finding(shown, 0, "credentials file")])
    try:
        raw_text = real.read_text(encoding="utf-8")
        obj = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise Usage(f"invalid JSON schema in {schema_path}: {e}") from e
    if not isinstance(obj, dict):
        raise Usage(f"invalid JSON schema in {schema_path}: top-level value must be a JSON object")
    decoded_text = json.dumps(obj, ensure_ascii=False)
    findings = cp.scan(
        [(shown, raw_text), (shown, decoded_text), ("<schema path>", str(real))],
        addresses,
        exempt=exempt,
    )
    if findings:
        raise Egress(findings)
    return obj, len(decoded_text.encode("utf-8"))


def _load_and_validate_session(session_path: str | None, *, route: str) -> list[dict]:
    if not session_path:
        return []
    sp = Path(session_path)
    if cp.is_forbidden_path(session_path, cp._display(sp), sp.resolve() if sp.exists() else sp):
        raise Egress([cp.Finding(session_path, 0, "credentials file")])
    if not sp.exists():
        return []
    try:
        raw = json.loads(sp.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise Usage(f"cannot read session file {session_path}: {e}") from e
    if not isinstance(raw, list):
        raise Usage(f"session file {session_path} must contain a JSON array of messages")
    validated: list[dict] = []
    for idx, item in enumerate(raw):
        if not isinstance(item, dict) or item.get("role") not in ("system", "user", "assistant"):
            raise Usage(f"invalid message at index {idx} in session file {session_path}")
        content = item.get("content")
        if not isinstance(content, (str, list)):
            raise Usage(f"invalid content at index {idx} in session file {session_path}")
        if isinstance(content, list) and route != "subq":
            for part in content:
                if isinstance(part, dict) and part.get("type") == "file":
                    raise Usage(f"session {session_path} contains a PDF file attachment, which requires --via subq")
        validated.append(dict(item))
    return validated


def _session_texts_for_scan(history: list[dict]) -> list[tuple[str, str]]:
    chunks: list[str] = []
    for m in history:
        c = m.get("content")
        if isinstance(c, str):
            chunks.append(c)
        elif isinstance(c, list):
            for part in c:
                if isinstance(part, dict) and part.get("type") == "text":
                    chunks.append(str(part.get("text") or ""))
    return [("<session>", "\n".join(chunks))] if chunks else []


def _redact_history(history: list[dict], addresses: list[str]) -> list[dict]:
    out: list[dict] = []
    for m in history:
        c = m.get("content")
        if isinstance(c, str):
            out.append({**m, "content": cp.redact(c, addresses)})
        elif isinstance(c, list):
            new_parts = []
            for part in c:
                if isinstance(part, dict) and part.get("type") == "text":
                    new_parts.append({**part, "text": cp.redact(str(part.get("text") or ""), addresses)})
                else:
                    new_parts.append(part)
            out.append({**m, "content": new_parts})
        else:
            out.append(dict(m))
    return out


def approval_needed(ceiling: float, gate: float, rule: Path | None, quote: str, approved: float | None) -> str | None:
    need = math.ceil(ceiling * 100) / 100
    if ceiling > gate and (approved is None or not (approved + 1e-9 >= need)):
        why = f"spend rule at {rule}" if rule else f"gate ${gate:.2f}"
        return f"{quote}. Needs --approved-usd {need:.2f} ({why})."
    return None


def prepare_savant(args, config: dict) -> dict:
    _validate_numeric_flags(args)
    canon_prof, profile = canonical_profile(args.profile, config)
    route = sc.select_route(args.via, config.get("provider_priority"))
    model = sc.resolve_model(args.model or profile["model"], route, family="savant")
    effort = sc.check_effort(args.reasoning or profile.get("effort"))
    answer_tokens = args.answer_tokens if args.answer_tokens is not None else (profile.get("answer_tokens") or config["answer_tokens"])
    explicit_budget = (args.answer_tokens is not None) or (args.reasoning_tokens is not None)
    max_tokens = sc.max_tokens_for(answer_tokens, effort, model, args.reasoning_tokens, explicit_budget=explicit_budget)

    addresses = cp.deny_addresses(config.get("egress_denylist"))
    exempt = cp.normalize_exempt(args.allow)
    schema_obj, schema_bytes = _validate_schema(args.schema, addresses, exempt)
    structured_json = (canon_prof == "extractor") or (schema_obj is not None)

    system = ""
    if canon_prof != "raw":
        persona = agents_dir() / f"{canon_prof}.md"
        if not persona.exists():
            raise Usage(f"profile '{canon_prof}' has no persona file at {persona}")
        system = persona.read_text(encoding="utf-8")
        if canon_prof != "extractor" and schema_obj is None:
            shared = agents_dir() / "_shared.md"
            if shared.exists():
                system = f"{shared.read_text(encoding='utf-8')}\n\n{system}"
        elif schema_obj is not None and canon_prof != "extractor":
            system = (
                "You are SubQ Savant operating over `<context_pack>` with strict JSON schema output enabled.\n"
                "Rely solely on the packed material and return ONLY valid JSON conforming to the provided schema "
                "(override any Markdown Output template below).\n\n"
                + system
            )

    max_mb = args.max_file_mb if args.max_file_mb is not None else float(config.get("max_file_mb", cp.DEFAULT_MAX_FILE_MB))
    pack_order = getattr(args, "pack_order", "path") or "path"
    allow_pdf = route == "subq"
    try:
        files, skipped = cp.collect(args.context or [], allow_large=args.allow_large, max_file_mb=max_mb, order=pack_order)
        attachments = [
            cp.attachment(a, allow_pdf=allow_pdf, allow_large=args.allow_large, max_file_mb=max_mb)
            for a in (args.attach or [])
        ]
    except cp.ForbiddenFileError as e:
        raise Egress([cp.Finding(e.shown_path, 0, "credentials file")]) from e
    except (FileNotFoundError, PermissionError, ValueError) as e:
        raise Usage(str(e)) from e

    if args.context and not files and not attachments:
        raise Usage("all candidate files under --context were skipped; nothing left to pack")

    history = _load_and_validate_session(args.session, route=route)

    # Render unnumbered lines for pure JSON extraction so `12| ` never leaks into extracted JSON fields.
    pack = cp.render(files, numbered=not structured_json)
    brief = args.brief

    redacted_labels = {"<brief>", "<persona>", "<session>"} | {f.path for f in files}
    texts: list[tuple[str, str]] = [("<brief>", brief), ("<persona>", system)]
    texts.extend(_session_texts_for_scan(history))
    texts.extend((f.path, f.text) for f in files)
    for att in attachments:
        texts.append((att.shown, att.scan_text))
        texts.append(("<attach paths>", att.shown))

    findings = cp.scan(texts, addresses, exempt=exempt)
    if args.redact:
        pack = cp.redact(pack, addresses)
        brief = cp.redact(brief, addresses)
        system = cp.redact(system, addresses)
        history = _redact_history(history, addresses)
        # Binary attachment bytes and filenames cannot be rewritten in-place: keep any email finding on them!
        findings = [f for f in findings if not (f.kind == "denied email address" and f.path in redacted_labels)]
    if findings:
        raise Egress(findings)

    messages = list(history)
    if system:
        if messages and messages[0].get("role") == "system":
            messages[0] = {"role": "system", "content": system}
        elif not any(m.get("role") == "system" for m in messages):
            messages.insert(0, {"role": "system", "content": system})

    task = f"<task>\n{brief}\n</task>"
    if attachments:
        content: list[dict] = []
        if pack:
            content.append({"type": "text", "text": pack})
        content.extend(att.part for att in attachments)
        content.append({"type": "text", "text": task})
        messages.append({"role": "user", "content": content})
    else:
        messages.append({"role": "user", "content": f"{pack}\n\n{task}" if pack else task})

    # Estimate directly across constructed `messages` (never double-counting `system` or base64 blobs).
    msg_tokens = sum(cp.estimate_message_tokens(m) for m in messages[:-1])
    last_tokens = (
        cp.estimate_tokens(task)
        + sum(cp.estimate_tokens(cp.render([f], numbered=not structured_json)) for f in files)
        + sum(att.tokens for att in attachments)
    )
    input_tokens = math.ceil((msg_tokens + last_tokens + schema_bytes) * float(config["input_margin"]))

    window = int(model["context_length"])
    if input_tokens + max_tokens > window:
        sizes = sorted(((cp.estimate_tokens(f.text), f.path) for f in files), reverse=True)[:10]
        listing = "\n".join(f"  {tok:>10,}  {path}" for tok, path in sizes)
        raise Usage(
            f"estimated {input_tokens:,} input tokens + max_tokens {max_tokens:,} exceeds {model['id']}'s "
            f"{window:,}-token window. Largest packed files:\n{listing}"
        )

    ceiling = input_tokens * model["price_in"] + max_tokens * model["price_out"]
    warm_input_cost = input_tokens * model["price_cached"]
    rule = find_spend_rule(*(args.context or []), *(args.attach or []), args.schema, args.session, args.out)
    gate = 0.0 if rule else float(config["gate_usd"])
    quote = (
        f"1 call via {route} ({model['id']}), {len(files)} file{'s' if len(files) != 1 else ''} "
        f"(~{input_tokens:,} in tokens, +{round((config['input_margin'] - 1) * 100)}% margin), "
        f"max_tokens {max_tokens:,} at effort={effort}, "
        f"ceiling ${ceiling:.4f} (warm-cache input ~${warm_input_cost:.4f})"
    )
    return {
        "profile": canon_prof,
        "route": route,
        "model": model,
        "effort": effort,
        "max_tokens": max_tokens,
        "messages": messages,
        "files": files,
        "skipped": skipped,
        "schema": schema_obj,
        "structured_json": structured_json,
        "has_attachments": bool(attachments),
        "input_tokens": input_tokens,
        "ceiling": ceiling,
        "gate": gate,
        "rule": rule,
        "quote": quote,
    }


def _proxy_ceiling_warnings(route: str, input_tokens: int, effort: str, timeout: float | None) -> list[str]:
    """Warn about api.subq.ai's hard ~1,800s (30m) SSE proxy ceiling on multi-million-token packs."""
    warnings: list[str] = []
    if route == "subq":
        if input_tokens >= 1_500_000 and effort in ("high", "max"):
            warnings.append(
                f"Warning: ~{input_tokens:,} estimated input tokens at effort={effort} risks hitting api.subq.ai's "
                f"hard ~1,800s (30m) SSE proxy ceiling (~12–16 tok/s decode caps total reasoning+answer output at ~23K tokens). "
                f"SubQ's API has no separate reasoning-token cap; prefer --reasoning low (and --pack-order size-desc if small files change)."
            )
        if timeout is not None and timeout > 1800:
            warnings.append(
                f"Warning: --timeout {timeout:g}s only bounds per-read socket idle gaps; "
                f"api.subq.ai's reverse proxy still closes SSE streams at ~1,800s (30m)."
            )
    return warnings


def cmd_estimate(args, config: dict) -> int:
    prep = prepare_savant(args, config)
    for path, why in prep["skipped"]:
        print(f"left out: {path} ({why})")
    for warn in _proxy_ceiling_warnings(prep["route"], prep["input_tokens"], prep["effort"], args.timeout):
        print(warn, file=sys.stderr)
    blocked = approval_needed(prep["ceiling"], prep["gate"], prep["rule"], prep["quote"], args.approved_usd)
    print(blocked if blocked else f"{prep['quote']}. Within the gate (${prep['gate']:.2f}); would be sent.")
    return EXIT_OK


def _strip_json_fences(raw: str) -> str:
    s = raw.strip()
    m = re.match(r"^```(?:json)?\s*\n(.*)\n```\s*$", s, flags=re.S)
    return m.group(1).strip() if m else s


def cmd_run(args, config: dict) -> int:
    args.timeout = args.timeout if args.timeout is not None else 900.0
    prep = prepare_savant(args, config)
    blocked = approval_needed(prep["ceiling"], prep["gate"], prep["rule"], prep["quote"], args.approved_usd)
    if blocked:
        print(blocked, file=sys.stderr)
        return EXIT_GATE

    daily_err = check_daily_ceiling(prep["ceiling"], config)
    if daily_err:
        print(daily_err, file=sys.stderr)
        return EXIT_GATE

    now = dt.datetime.now()
    model = prep["model"]
    route = prep["route"]
    api_key = sc.load_api_key(route)
    body = sc.build_savant_body(
        model["id"],
        prep["messages"],
        effort=prep["effort"],
        max_tokens=prep["max_tokens"],
        schema=prep["schema"],
    )

    for path, why in prep["skipped"]:
        print(f"left out: {path} ({why})", file=sys.stderr)
    for warn in _proxy_ceiling_warnings(route, prep["input_tokens"], prep["effort"], args.timeout):
        print(warn, file=sys.stderr)
    print(f"Sending: {prep['quote']}", file=sys.stderr)

    request_meta = {
        "time": now.isoformat(timespec="seconds"),
        "cwd": str(Path.cwd()),
        "profile": prep["profile"],
        "route": route,
        "model": model["id"],
        "effort": prep["effort"],
        "max_tokens": prep["max_tokens"],
        "estimated_input_tokens": prep["input_tokens"],
        "ceiling": round(prep["ceiling"], 6),
        "timeout": args.timeout,
        "attachments": prep["has_attachments"],
        "schema": bool(prep["schema"]),
    }

    sent_at = time.monotonic()
    try:
        result = sc.chat(body, api_key, route=route, timeout=args.timeout)
    except sc.ClientError as e:
        append_failure({
            **request_meta,
            "stage": "before the stream",
            "status": str(e),
            "http_status": e.status,
            "exit_code": EXIT_API,
            "timing": {"total_s": round(time.monotonic() - sent_at, 2)},
        })
        print(f"FAILURE_LOG={failures_path()}", file=sys.stderr)
        raise

    usage = result.usage
    cost = sc.compute_savant_cost(usage, model)
    details = usage.get("completion_tokens_details") or {}
    cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    served = result.model
    family_ok = sc.served_family_ok(served, model["id"], route, family="savant")

    content_out = result.content
    json_err = ""
    if prep["structured_json"] and content_out.strip():
        content_out = _strip_json_fences(content_out)
        try:
            json.loads(content_out)
        except json.JSONDecodeError as e:
            json_err = f"invalid JSON output: {e}"

    if result.partial:
        status, code = f"partial ({result.error})", EXIT_API
    elif not family_ok:
        status, code = f"served by unexpected model ({served})", EXIT_MODEL
    elif not content_out.strip() or result.finish_reason == "length":
        status, code = f"empty or truncated (finish={result.finish_reason})", EXIT_EMPTY
    elif result.finish_reason != "stop":
        status, code = f"abnormal finish_reason ({result.finish_reason})", EXIT_API
    elif json_err:
        status, code = json_err, EXIT_API
    else:
        status, code = "ok", EXIT_OK

    stamp = now.strftime("%Y%m%d-%H%M%S")
    ext = ".json" if prep["structured_json"] else ".md"
    out = (
        Path(args.out)
        if args.out
        else Path.cwd() / ".subdaimon-output" / f"savant-{prep['profile']}-{stamp}-{os.getpid()}{ext}"
    )
    manifest_path = out.with_suffix(".manifest.json")

    if prep["structured_json"]:
        cited, problems = "n/a", []
    else:
        temp_man = cp.manifest(prep["files"])
        # Verify against the exact in-memory packed snapshot Savant read so mid-run workspace edits don't cause false file_changed errors.
        cited, problems = ct.summarise(ct.check_answer(content_out, temp_man, packed_files=prep["files"]))

    # Conservative fallback cost for daily-ceiling safety if a third-party proxy omitted `usage`.
    ledger_cost = (
        round(cost, 6)
        if cost is not None
        else round(prep["input_tokens"] * model["price_in"] + cp.estimate_tokens(content_out) * model["price_out"], 6)
    )
    cost_text = f"${cost:.6f}" if cost is not None else f"~${ledger_cost:.6f}(est)"
    trailer = (
        f"<!-- savant-exec: status={status} route={route} requested={model['id']} "
        f"served={served or 'unreported'} effort={prep['effort']} "
        f"in={usage.get('prompt_tokens', '?')} out={usage.get('completion_tokens', '?')} "
        f"reasoning={details.get('reasoning_tokens', '?')} cached={cached} cost={cost_text} "
        f"finish={result.finish_reason or 'none'} citations={cited} "
        f"request_id={result.request_id or result.generation_id or 'none'} manifest={manifest_path.name} -->"
    )
    manifest = cp.manifest(
        prep["files"],
        extra_meta={
            "status": status,
            "route": route,
            "requested_model": model["id"],
            "served_model": served,
            "effort": prep["effort"],
            "usage": usage,
            "cost": ledger_cost,
            "citations": cited,
            "request_id": result.request_id or result.generation_id,
        },
    )
    sc.write_private_file(manifest_path, json.dumps(manifest, indent=1, ensure_ascii=False))

    if prep["structured_json"]:
        sc.write_private_file(out, content_out + ("\n" if not content_out.endswith("\n") else ""))
    else:
        sc.write_private_file(out, f"{content_out}\n\n{trailer}\n")

    append_ledger({
        "time": now.isoformat(timespec="seconds"),
        "cwd": str(Path.cwd()),
        "kind": "savant",
        "profile": prep["profile"],
        "route": route,
        "model": model["id"],
        "served": served,
        "effort": prep["effort"],
        "status": status,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "reasoning_tokens": details.get("reasoning_tokens"),
        "cached_tokens": cached,
        "cost": ledger_cost,
        "ceiling": round(prep["ceiling"], 6),
        "estimated_input_tokens": prep["input_tokens"],
        "request_id": result.request_id or result.generation_id,
        "output": str(out),
        "citations": cited,
        "seconds": result.timing.get("total_s"),
        "first_text_seconds": result.timing.get("first_text_s"),
        "longest_gap_seconds": result.timing.get("longest_gap_s"),
    })

    if code != EXIT_OK:
        append_failure({
            **request_meta,
            "stage": "during the stream" if result.partial else "after the stream",
            "status": status,
            "exit_code": code,
            "error": result.error or json_err,
            "finish": result.finish_reason,
            "served": served,
            "request_id": result.request_id or result.generation_id,
            "timing": result.timing,
            "answer_chars": len(content_out),
            "usage": usage,
            "cost": cost,
            "output": str(out),
        })

    if code == EXIT_OK and args.session:
        updated_history = prep["messages"] + [{"role": "assistant", "content": content_out}]
        sc.write_private_file(Path(args.session), json.dumps(updated_history, ensure_ascii=False, indent=1))

    if not args.quiet and content_out:
        print(content_out)
    print(f"{trailer}\nOUTPUT_FILE={out}", file=sys.stderr)
    if code != EXIT_OK:
        print(f"FAILURE_LOG={failures_path()}", file=sys.stderr)
    if problems and not prep["structured_json"]:
        print(f"Citations that did not verify ({len(problems)}):", file=sys.stderr)
        for line in problems:
            print(f"  {line}", file=sys.stderr)
    if code == EXIT_EMPTY:
        used = details.get("reasoning_tokens") or prep["max_tokens"]
        print(
            f"Answer is empty or truncated at finish_reason={result.finish_reason} ({cost_text} spent). "
            f"Reasoning shares max_tokens ({prep['max_tokens']:,}) with the answer and used {used:,}. "
            f"Narrow the brief or pass --reasoning-tokens {min(2 * int(used), 110000):,}. Not retried automatically.",
            file=sys.stderr,
        )
    return code


# --- SubQ Snap (`/v1/systemone`) ---

def _validate_snap_question_entry(key: str, entry: Any) -> dict:
    if not isinstance(entry, dict):
        raise Usage(f"Snap question '{key}' must be a JSON object")
    raw_type = str(entry.get("type") or "").strip().lower()
    q_type = "noul" if raw_type in ("noul", "yesno") else raw_type
    if q_type not in ("noul", "choice", "score"):
        raise Usage(f"Snap question '{key}' has unsupported type '{raw_type}' (expected noul, yesno, choice, or score)")
    instr = str(entry.get("instructions") or "").strip()
    if not instr:
        raise Usage(f"Snap question '{key}' is missing non-empty 'instructions'")

    out: dict[str, Any] = {"type": q_type, "instructions": instr}
    crit = entry.get("criteria")
    if q_type == "noul":
        if crit is not None:
            if not isinstance(crit, dict):
                raise Usage(f"Snap noul question '{key}' criteria must be a JSON object mapping 'true'/'false'")
            out["criteria"] = crit
    elif q_type == "choice":
        if not isinstance(crit, dict) or len(crit) < 2:
            raise Usage(f"Snap choice question '{key}' requires 'criteria' object with at least 2 distinct options")
        out["criteria"] = crit
    elif q_type == "score":
        if not isinstance(crit, list) or len(crit) < 2 or not all(isinstance(x, str) and x.strip() for x in crit):
            raise Usage(f"Snap score question '{key}' requires 'criteria' array of at least 2 non-empty level strings")
        out["criteria"] = crit
    return out


def _build_snap_questions(args, addresses: list[str], exempt: set[str]) -> tuple[dict[str, dict], list[tuple[str, str]]]:
    extra_scan: list[tuple[str, str]] = []
    if args.questions_file and args.question:
        raise Usage("pass either a positional <question> or --questions-file, not both")

    if args.questions_file:
        qp = Path(args.questions_file)
        if cp.is_forbidden_path(args.questions_file):
            raise Egress([cp.Finding(args.questions_file, 0, "credentials file")])
        if not qp.is_file():
            raise Usage(f"questions file not found: {args.questions_file}")
        real = qp.resolve()
        shown = cp._display(real)
        if cp.is_forbidden_path(args.questions_file, shown, real):
            raise Egress([cp.Finding(shown, 0, "credentials file")])
        try:
            raw_text = real.read_text(encoding="utf-8")
            q_obj = json.loads(raw_text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise Usage(f"invalid JSON in {args.questions_file}: {e}") from e
        if not isinstance(q_obj, dict) or not q_obj:
            raise Usage(f"{args.questions_file} must contain a non-empty JSON object of named questions")
        extra_scan.append((shown, raw_text))
        extra_scan.append(("<questions path>", str(real)))
        validated = {str(k): _validate_snap_question_entry(str(k), v) for k, v in q_obj.items()}
        return validated, extra_scan

    if not args.question:
        raise Usage("provide a <question> string or --questions-file <file.json>")

    q_type = "noul" if args.type in (None, "noul", "yesno") else args.type
    entry: dict[str, Any] = {"type": q_type, "instructions": args.question}

    if args.criteria:
        try:
            entry["criteria"] = json.loads(args.criteria)
        except json.JSONDecodeError as e:
            raise Usage(f"--criteria must be valid JSON: {e}") from e
    elif q_type == "choice":
        if not args.choices:
            raise Usage("--type choice requires --choices 'opt1,opt2,...' or --criteria '{...}'")
        opts = list(dict.fromkeys(c.strip() for c in args.choices.split(",") if c.strip()))
        if len(opts) < 2:
            raise Usage("--choices requires at least 2 distinct comma-separated options")
        entry["criteria"] = {opt: None for opt in opts}
    elif q_type == "score":
        if not args.rubric:
            raise Usage("--type score requires --rubric 'level0|level1|level2' or --criteria '[...]'")
        levels = [lvl.strip() for lvl in args.rubric.split("|") if lvl.strip()]
        if len(levels) < 2:
            raise Usage("--rubric requires at least 2 '|'-separated ordered levels")
        entry["criteria"] = levels

    key_name = args.name or "decision"
    return {key_name: _validate_snap_question_entry(key_name, entry)}, extra_scan


def prepare_snap(args, config: dict) -> dict:
    _validate_numeric_flags(args)
    route = sc.select_route(args.via, config.get("provider_priority"), need_snap=True)
    model = sc.resolve_model(args.model or "snap", route, family="snap")

    addresses = cp.deny_addresses(config.get("egress_denylist"))
    exempt = cp.normalize_exempt(args.allow)
    questions, q_scan = _build_snap_questions(args, addresses, exempt)
    if not (1 <= len(questions) <= 128):
        raise Usage(f"SubQ Snap accepts 1 to 128 questions per request (got {len(questions)})")

    max_mb = args.max_file_mb if args.max_file_mb is not None else float(config.get("max_file_mb", cp.DEFAULT_MAX_FILE_MB))
    pack_order = getattr(args, "pack_order", "path") or "path"
    try:
        files, skipped = cp.collect(args.context or [], allow_large=args.allow_large, max_file_mb=max_mb, order=pack_order)
    except cp.ForbiddenFileError as e:
        raise Egress([cp.Finding(e.shown_path, 0, "credentials file")]) from e
    except (FileNotFoundError, PermissionError, ValueError) as e:
        raise Usage(str(e)) from e

    if args.context and not files and not args.state:
        raise Usage("all candidate files under --context were skipped; nothing left to evaluate")

    pack = cp.render(files, numbered=True)
    state_parts = [s for s in (pack, args.state or "") if s]
    if not state_parts:
        raise Usage("Snap requires state to evaluate: pass --context <paths> and/or --state '<text>'")
    state_text = "\n\n".join(state_parts)

    q_serialized = json.dumps(questions, ensure_ascii=False)
    redacted_labels = {"<questions>", "<state>"} | {f.path for f in files} | {lbl for lbl, _ in q_scan if not lbl.startswith("<")}
    texts: list[tuple[str, str]] = [("<questions>", q_serialized), *q_scan]
    if args.state:
        texts.append(("<state>", args.state))
    texts.extend((f.path, f.text) for f in files)
    findings = cp.scan(texts, addresses, exempt=exempt)
    if args.redact:
        state_text = cp.redact(state_text, addresses)
        questions = json.loads(cp.redact(q_serialized, addresses))
        findings = [f for f in findings if not (f.kind == "denied email address" and f.path in redacted_labels)]
    if findings:
        raise Egress(findings)

    per_file_tokens = sum(cp.estimate_tokens(cp.render([f], numbered=True)) for f in files)
    est_tokens = math.ceil(
        (per_file_tokens + cp.estimate_tokens(args.state or "") + cp.estimate_tokens(q_serialized))
        * float(config["input_margin"])
    )
    window = int(model["context_length"])
    if est_tokens > window:
        raise Usage(
            f"estimated {est_tokens:,} input tokens exceeds {model['id']}'s {window:,}-token window "
            f"(use Savant `run` for >384K packs)"
        )

    ceiling = est_tokens * model["price_in"]
    rule = find_spend_rule(*(args.context or []), args.questions_file, args.out)
    gate = 0.0 if rule else float(config["gate_usd"])
    quote = (
        f"1 Snap decision call via {route} ({model['id']}), {len(questions)} question{'s' if len(questions) != 1 else ''}, "
        f"{len(files)} file{'s' if len(files) != 1 else ''} (~{est_tokens:,} in tokens, $0 output), "
        f"ceiling ${ceiling:.5f}"
    )
    return {
        "route": route,
        "model": model,
        "state": state_text,
        "questions": questions,
        "files": files,
        "skipped": skipped,
        "input_tokens": est_tokens,
        "ceiling": ceiling,
        "gate": gate,
        "rule": rule,
        "quote": quote,
    }


def _format_snap_human(answers: dict) -> str:
    lines: list[str] = []
    for k, ans in answers.items():
        if not isinstance(ans, dict):
            lines.append(f"{k}: {json.dumps(ans)}")
            continue
        kind = ans.get("type")
        if kind == "noul":
            p = float(ans.get("noul") or 0.0)
            verdict = "YES" if p >= 0.5 else "NO"
            lines.append(f"{k}: {verdict} (noul={p:.4f})")
        elif kind == "choice":
            ch = ans.get("choice")
            conf = float(ans.get("confidence") or 0.0)
            probs = ans.get("probabilities") or {}
            top = ", ".join(
                f"{opt}={float(val or 0.0):.3f}"
                for opt, val in sorted(probs.items(), key=lambda kv: -float(kv[1] or 0.0))
            )
            lines.append(f"{k}: {ch} (confidence={conf:.4f}; {top})")
        elif kind == "score":
            sc_val = float(ans.get("score") or 0.0)
            conf = float(ans.get("confidence") or 0.0)
            legend = ans.get("legend") or {}
            nearest = str(round(sc_val))
            label = f" [{legend[nearest]}]" if nearest in legend else ""
            lines.append(f"{k}: {sc_val:.3f}{label} (confidence={conf:.4f})")
        else:
            lines.append(f"{k}: {json.dumps(ans)}")
    return "\n".join(lines)


def cmd_snap(args, config: dict) -> int:
    prep = prepare_snap(args, config)
    for path, why in prep["skipped"]:
        print(f"left out: {path} ({why})", file=sys.stderr if not args.estimate else sys.stdout)
    blocked = approval_needed(prep["ceiling"], prep["gate"], prep["rule"], prep["quote"], args.approved_usd)
    if args.estimate:
        print(blocked if blocked else f"{prep['quote']}. Within the gate (${prep['gate']:.2f}); would be sent.")
        return EXIT_OK
    if blocked:
        print(blocked, file=sys.stderr)
        return EXIT_GATE

    daily_err = check_daily_ceiling(prep["ceiling"], config)
    if daily_err:
        print(daily_err, file=sys.stderr)
        return EXIT_GATE

    now = dt.datetime.now()
    api_key = sc.load_api_key(prep["route"])
    print(f"Sending: {prep['quote']}", file=sys.stderr)

    request_meta = {
        "time": now.isoformat(timespec="seconds"),
        "cwd": str(Path.cwd()),
        "profile": "snap",
        "route": prep["route"],
        "model": prep["model"]["id"],
        "questions": len(prep["questions"]),
        "estimated_input_tokens": prep["input_tokens"],
        "ceiling": round(prep["ceiling"], 6),
    }

    sent_at = time.monotonic()
    try:
        res = sc.snap(
            prep["model"]["id"],
            prep["state"],
            prep["questions"],
            api_key,
            route=prep["route"],
            timeout=args.timeout if args.timeout is not None else 120.0,
        )
    except sc.ClientError as e:
        append_failure({
            **request_meta,
            "stage": "before the response",
            "status": str(e),
            "http_status": e.status,
            "exit_code": EXIT_API,
            "timing": {"total_s": round(time.monotonic() - sent_at, 2)},
        })
        print(f"FAILURE_LOG={failures_path()}", file=sys.stderr)
        raise

    family_ok = sc.served_family_ok(res.model, prep["model"]["id"], prep["route"], family="snap")
    missing_qs = [q for q in prep["questions"] if q not in res.answers]
    if not family_ok:
        status, code = f"served by unexpected model ({res.model})", EXIT_MODEL
    elif not res.answers or missing_qs:
        status, code = f"empty or incomplete answers (missing={missing_qs})", EXIT_EMPTY
    else:
        status, code = "ok", EXIT_OK

    cost = sc.compute_snap_cost(res.usage, prep["model"])
    ledger_cost = round(cost, 6) if cost is not None else round(prep["input_tokens"] * prep["model"]["price_in"], 6)
    stamp = now.strftime("%Y%m%d-%H%M%S")
    out = Path(args.out) if args.out else Path.cwd() / ".subdaimon-output" / f"snap-{stamp}-{os.getpid()}.json"
    payload = {
        "status": status,
        "model": res.model,
        "answers": res.answers,
        "usage": res.usage,
        "cost": ledger_cost,
        "request_id": res.request_id,
    }
    sc.write_private_file(out, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    append_ledger({
        "time": now.isoformat(timespec="seconds"),
        "cwd": str(Path.cwd()),
        "kind": "snap",
        "profile": "snap",
        "route": prep["route"],
        "model": prep["model"]["id"],
        "served": res.model,
        "status": status,
        "prompt_tokens": res.usage.get("input_tokens"),
        "completion_tokens": res.usage.get("output_tokens", 0),
        "cached_tokens": 0,
        "questions": len(prep["questions"]),
        "cost": ledger_cost,
        "ceiling": round(prep["ceiling"], 6),
        "request_id": res.request_id,
        "output": str(out),
        "seconds": res.seconds,
    })

    if code != EXIT_OK:
        append_failure({
            **request_meta,
            "stage": "after the response",
            "status": status,
            "exit_code": code,
            "served": res.model,
            "request_id": res.request_id,
            "timing": {"total_s": res.seconds},
            "usage": res.usage,
            "cost": ledger_cost,
            "output": str(out),
        })
        print(f"FAILURE_LOG={failures_path()}", file=sys.stderr)

    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    elif res.answers:
        print(_format_snap_human(res.answers))
    cost_str = f"${ledger_cost:.6f}"
    print(
        f"<!-- snap-exec: status={status} model={res.model} questions={len(prep['questions'])} "
        f"in={res.usage.get('input_tokens', '?')} cost={cost_str} seconds={res.seconds} -->\nOUTPUT_FILE={out}",
        file=sys.stderr,
    )
    return code


# --- Open Souls Cognitive Mode (`soul`, `soul-status`, `soul-reset`) ---

def _soul_state_path(soul_id: str, session_override: str | None = None) -> Path:
    if session_override:
        p = Path(session_override)
        if cp.is_forbidden_path(session_override, cp._display(p)):
            raise Egress([cp.Finding(session_override, 0, "credentials file")])
        return p
    safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "-", soul_id.strip()) or "artifex-maximus"
    return sc.data_dir() / "souls" / f"{safe_id}.json"


def _load_soul_blueprint(args) -> se_mod.SoulBlueprint:
    if args.blueprint:
        bp_p = Path(args.blueprint)
        if cp.is_forbidden_path(args.blueprint, cp._display(bp_p)):
            raise Egress([cp.Finding(args.blueprint, 0, "credentials file")])
        try:
            return se_mod.load_custom_blueprint(args.blueprint)
        except (FileNotFoundError, ValueError) as e:
            raise Usage(str(e)) from e
    soul_md = Path(args.soul_file).resolve() if args.soul_file else (agents_dir() / "souls/Artifex.md")
    if args.soul_file and not soul_md.is_file():
        raise Usage(f"soul personality file not found: {args.soul_file}")
    return am_mod.build_blueprint(soul_md)


def prepare_soul(args, config: dict) -> dict:
    _validate_numeric_flags(args)
    # Soul mode requires both Snap (`mental_query`/`decision`/`mental_batch`) and Savant (`internal_monologue`/`external_dialog`)!
    route = sc.select_route(args.via, config.get("provider_priority"), need_snap=True)
    savant_model = sc.resolve_model(args.model or "savant", route, family="savant")
    snap_model = sc.resolve_model(args.snap_model or "snap", route, family="snap")
    blueprint = _load_soul_blueprint(args)
    state_path = _soul_state_path(args.soul_id, args.soul_session)

    saved_state: dict[str, Any] = {}
    if state_path.exists():
        try:
            loaded = json.loads(state_path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                raise Usage(f"soul session {state_path} must contain a JSON object")
            saved_state = loaded
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
            raise Usage(f"cannot read soul session {state_path}: {e}") from e

    if args.process:
        if args.process not in blueprint.processes:
            raise Usage(f"unknown MentalProcess '{args.process}' in '{blueprint.name}'; available: {', '.join(blueprint.processes)}")
        saved_state["current_process"] = args.process
    if args.scene:
        saved_state["scene_override"] = args.scene

    max_mb = args.max_file_mb if args.max_file_mb is not None else float(config.get("max_file_mb", cp.DEFAULT_MAX_FILE_MB))
    pack_order = getattr(args, "pack_order", "path") or "path"
    try:
        files, skipped = cp.collect(args.context or [], allow_large=args.allow_large, max_file_mb=max_mb, order=pack_order)
    except cp.ForbiddenFileError as e:
        raise Egress([cp.Finding(e.shown_path, 0, "credentials file")]) from e
    except (FileNotFoundError, PermissionError, ValueError) as e:
        raise Usage(str(e)) from e

    if args.context and not files:
        raise Usage("all candidate files under --context were skipped; nothing left to pack")

    pack = cp.render(files, numbered=True)
    perception_text = args.perception

    addresses = cp.deny_addresses(config.get("egress_denylist"))
    exempt = cp.normalize_exempt(args.allow)
    state_serialized = json.dumps(saved_state, ensure_ascii=False)
    texts: list[tuple[str, str]] = [
        ("<perception>", perception_text),
        ("<soul_personality>", blueprint.personality_markdown),
        ("<soul_state>", state_serialized),
    ]
    texts.extend((f.path, f.text) for f in files)
    findings = cp.scan(texts, addresses, exempt=exempt)
    if args.redact:
        pack = cp.redact(pack, addresses)
        perception_text = cp.redact(perception_text, addresses)
        blueprint.personality_markdown = cp.redact(blueprint.personality_markdown, addresses)
        saved_state = json.loads(cp.redact(state_serialized, addresses))
        findings = [f for f in findings if f.kind != "denied email address"]
    if findings:
        raise Egress(findings)

    pack_tokens = sum(cp.estimate_tokens(cp.render([f], numbered=True)) for f in files)
    base_tokens = cp.estimate_tokens(blueprint.personality_markdown) + cp.estimate_tokens(perception_text) + cp.estimate_tokens(state_serialized)
    in_tokens = math.ceil((pack_tokens + base_tokens) * float(config["input_margin"]))
    if in_tokens + 104_000 > int(savant_model["context_length"]):
        raise Usage(f"estimated {in_tokens:,} input tokens exceeds {savant_model['id']}'s 4M context window")

    # Conservative multi-step turn ceiling: 1 main Snap batch + up to 5 subprocess Snap gates + 2 Savant steps (monologue + dialog) + 1 optional Savant note step.
    snap_in = min(in_tokens, 340_000)
    n_snap = 1 if args.no_subprocesses else (1 + min(len(blueprint.subprocesses), 5))
    savant_max_out = 72_000  # monologue (18K) + externalDialog (54K)
    ceiling = (
        n_snap * snap_in * snap_model["price_in"]
        + in_tokens * savant_model["price_in"]
        + (2 * in_tokens * savant_model["price_cached"])
        + savant_max_out * savant_model["price_out"]
    )
    rule = find_spend_rule(*(args.context or []), args.blueprint, args.soul_session, args.out)
    gate = 0.0 if rule else float(config["gate_usd"])
    active_proc = saved_state.get("current_process") or blueprint.initial_process
    quote = (
        f"1 Open Souls turn ({blueprint.name}, state={active_proc}, subprocs={'off' if args.no_subprocesses else len(blueprint.subprocesses)}) "
        f"via {route} ({savant_model['id']} + {snap_model['id']}), {len(files)} file{'s' if len(files) != 1 else ''} "
        f"(~{in_tokens:,} in tokens), ceiling ${ceiling:.4f}"
    )
    return {
        "blueprint": blueprint,
        "route": route,
        "savant_model": savant_model,
        "snap_model": snap_model,
        "state_path": state_path,
        "saved_state": saved_state,
        "files": files,
        "skipped": skipped,
        "pack": pack,
        "perception": se_mod.Perception(
            action=args.perception_action,
            content=perception_text,
            name=args.speaker,
        ),
        "input_tokens": in_tokens,
        "ceiling": ceiling,
        "gate": gate,
        "rule": rule,
        "quote": quote,
    }


def cmd_soul(args, config: dict) -> int:
    prep = prepare_soul(args, config)
    for path, why in prep["skipped"]:
        print(f"left out: {path} ({why})", file=sys.stderr if not args.estimate else sys.stdout)
    blocked = approval_needed(prep["ceiling"], prep["gate"], prep["rule"], prep["quote"], args.approved_usd)
    if args.estimate:
        print(blocked if blocked else f"{prep['quote']}. Within the gate (${prep['gate']:.2f}); would be sent.")
        return EXIT_OK
    if blocked:
        print(blocked, file=sys.stderr)
        return EXIT_GATE

    daily_err = check_daily_ceiling(prep["ceiling"], config)
    if daily_err:
        print(daily_err, file=sys.stderr)
        return EXIT_GATE

    now = dt.datetime.now()
    api_key = sc.load_api_key(prep["route"])
    print(f"Sending: {prep['quote']}", file=sys.stderr)

    sent_at = time.monotonic()
    try:
        turn = se_mod.run_soul_turn(
            prep["blueprint"],
            perception=prep["perception"],
            pack_text=prep["pack"],
            state=prep["saved_state"],
            api_key=api_key,
            route=prep["route"],
            savant_model=prep["savant_model"],
            snap_model=prep["snap_model"],
            timeout=args.timeout if args.timeout is not None else 900.0,
            run_subprocesses=not args.no_subprocesses,
        )
    except sc.ClientError as e:
        append_failure({
            "time": now.isoformat(timespec="seconds"),
            "cwd": str(Path.cwd()),
            "profile": f"soul:{prep['blueprint'].name}",
            "route": prep["route"],
            "model": prep["savant_model"]["id"],
            "stage": "during soul turn",
            "status": str(e),
            "http_status": e.status,
            "exit_code": EXIT_API,
            "timing": {"total_s": round(time.monotonic() - sent_at, 2)},
        })
        print(f"FAILURE_LOG={failures_path()}", file=sys.stderr)
        raise

    sc.write_private_file(prep["state_path"], json.dumps(turn.state, indent=1, ensure_ascii=False) + "\n")

    stamp = now.strftime("%Y%m%d-%H%M%S")
    out = (
        Path(args.out)
        if args.out
        else Path.cwd() / ".subdaimon-output" / f"soul-{args.soul_id}-{stamp}-{os.getpid()}.md"
    )
    manifest_path = out.with_suffix(".manifest.json")
    reply = turn.response_text
    if not reply.strip():
        return EXIT_EMPTY

    temp_man = cp.manifest(prep["files"])
    cited, problems = ct.summarise(ct.check_answer(reply, temp_man, packed_files=prep["files"])) if prep["files"] else ("n/a", [])

    snap_calls = [c for c in turn.telemetry if c.kind == "snap"]
    savant_calls = [c for c in turn.telemetry if c.kind == "savant"]
    cached_tok = sum(c.cached_tokens for c in savant_calls)
    total_cost = round(turn.total_cost, 6)
    chain_str = "->".join(turn.transitions)
    emotion_now = (turn.state.get("soul_memory") or {}).get("emotionalState", {}).get("emotion", "-")

    trailer = (
        f"<!-- soul-exec: status=ok soul=\"{turn.soul_name}\" process={chain_str} emotion={emotion_now} "
        f"snap_calls={len(snap_calls)} savant_calls={len(savant_calls)} cached={cached_tok} "
        f"cost=${total_cost:.6f} citations={cited} state={prep['state_path'].name} manifest={manifest_path.name} -->"
    )
    manifest = cp.manifest(
        prep["files"],
        extra_meta={
            "soul": turn.soul_name,
            "transitions": turn.transitions,
            "subprocesses_run": turn.subprocesses_run,
            "emotion": emotion_now,
            "dispatched": [{"action": d.action, "content": d.content, "metadata": d.metadata} for d in turn.dispatched],
            "logs": turn.logs,
            "telemetry": [se_mod.dataclasses.asdict(c) for c in turn.telemetry],
            "cost": total_cost,
            "citations": cited,
            "state_file": str(prep["state_path"]),
        },
    )
    sc.write_private_file(manifest_path, json.dumps(manifest, indent=1, ensure_ascii=False))
    sc.write_private_file(out, f"{reply}\n\n{trailer}\n")

    append_ledger({
        "time": now.isoformat(timespec="seconds"),
        "cwd": str(Path.cwd()),
        "kind": "soul",
        "profile": f"soul:{turn.soul_name}",
        "route": prep["route"],
        "model": prep["savant_model"]["id"],
        "served": savant_calls[-1].model if savant_calls else prep["savant_model"]["id"],
        "status": "ok",
        "transitions": turn.transitions,
        "snap_calls": len(snap_calls),
        "savant_calls": len(savant_calls),
        "prompt_tokens": sum(c.prompt_tokens for c in turn.telemetry),
        "completion_tokens": sum(c.completion_tokens for c in savant_calls),
        "reasoning_tokens": sum(c.reasoning_tokens for c in savant_calls),
        "cached_tokens": cached_tok,
        "cost": total_cost,
        "ceiling": round(prep["ceiling"], 6),
        "output": str(out),
        "citations": cited,
        "seconds": round(sum(c.seconds for c in turn.telemetry), 2),
    })

    if args.json:
        print(
            json.dumps(
                {
                    "soul": turn.soul_name,
                    "response": reply,
                    "transitions": turn.transitions,
                    "final_process": turn.final_process,
                    "emotion": emotion_now,
                    "dispatched": [{"action": d.action, "content": d.content} for d in turn.dispatched],
                    "logs": turn.logs,
                    "snap_calls": len(snap_calls),
                    "savant_calls": len(savant_calls),
                    "cost": total_cost,
                    "state_file": str(prep["state_path"]),
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    elif not args.quiet:
        if args.trace:
            for d in turn.dispatched:
                if d.action in ("thinks", "evaluates", "decides", "daimonicWhisper"):
                    print(f"[{d.action}] {d.content}", file=sys.stderr)
        print(reply)

    print(f"{trailer}\nSOUL_STATE={prep['state_path']}\nOUTPUT_FILE={out}", file=sys.stderr)
    if problems:
        print(f"Citations that did not verify ({len(problems)}):", file=sys.stderr)
        for line in problems:
            print(f"  {line}", file=sys.stderr)
    return EXIT_OK


def cmd_soul_status(args, config: dict) -> int:
    state_path = _soul_state_path(args.soul_id, args.soul_session)
    if not state_path.exists():
        print(f"Soul '{args.soul_id}': uninitialized (will start at initial_process; path {state_path})")
        return EXIT_OK
    st = json.loads(state_path.read_text(encoding="utf-8"))
    sm = st.get("soul_memory") or {}
    wm_mems = (st.get("working_memory") or {}).get("memories") or []
    if args.json:
        print(json.dumps(st, indent=2, ensure_ascii=False))
        return EXIT_OK
    print(f"Soul ID          : {args.soul_id} ({state_path})")
    print(f"Invocation count : {st.get('invocation_count', 0)}")
    print(f"Current process  : {st.get('current_process', 'initial_process')}")
    print(f"Emotional state  : {sm.get('emotionalState', am_mod.DEFAULT_EMOTION)}")
    print(f"User name        : {sm.get('userName', '-')}")
    print(f"Stored memories  : {len(wm_mems)} conversational entries")
    if sm.get("daimonicWhispers"):
        print(f"Daimonic whisper : {sm['daimonicWhispers']}")
    if sm.get("synappFeed"):
        print(f"SynApp feed      : {sm['synappFeed']}")
    return EXIT_OK


def cmd_soul_reset(args, config: dict) -> int:
    state_path = _soul_state_path(args.soul_id, args.soul_session)
    if state_path.exists():
        state_path.unlink()
        print(f"Reset soul '{args.soul_id}' (removed {state_path})")
    else:
        print(f"Soul '{args.soul_id}' had no saved state at {state_path}")
    return EXIT_OK


# --- Verify, Models, Status, Spend, Failures ---

def cmd_verify(args, config: dict) -> int:
    output = Path(args.output)
    try:
        answer, manifest = output.read_text(encoding="utf-8"), ct.manifest_for(output)
    except OSError as e:
        raise Usage(f"cannot read output or its manifest: {e}") from e
    checks = ct.check_answer(answer, manifest)
    cited, problems = ct.summarise(checks)
    print(f"citations verified: {cited}")
    if cited == "0/0":
        print("note: 0 quoted [path:Lx-Ly] citations found in output; inspect source lines directly if claims rely on files.", file=sys.stderr)
    for line in problems:
        print(f"  {line}")
    return EXIT_OK if not problems else EXIT_API


def cmd_models(args, config: dict) -> int:
    route = sc.select_route(args.via, config.get("provider_priority"))
    live_ids: set[str] = set()
    try:
        live = sc.fetch_models(route, force=args.refresh)
        live_ids = {m.get("id", "") for m in live if isinstance(m, dict)}
    except sc.ClientError as e:
        print(f"note: showing static catalog ({e})", file=sys.stderr)

    alias_of: dict[str, list[str]] = {}
    for alias, target in sc.ALIASES.items():
        alias_of.setdefault(target, []).append(alias)

    print(f"{'model':<30} {'family':<7} {'routes':<10} {'in/M':>7} {'cache/M':>8} {'out/M':>7} {'context':>10} {'live':>5}  aliases")
    shown_ids: set[str] = set()
    for mid, spec in sc.MODEL_CATALOG.items():
        if args.via and args.via not in spec["routes"]:
            continue
        shown_ids.add(mid)
        aliases = ",".join(alias_of.get(mid, [])) or "-"
        live_mark = "yes" if mid in live_ids else ("-" if not live_ids else "no")
        routes_str = ",".join(spec["routes"])
        print(
            f"{mid:<30} {spec['family']:<7} {routes_str:<10} "
            f"${spec['price_in'] * 1e6:>6.2f} ${spec['price_cached'] * 1e6:>7.2f} ${spec['price_out'] * 1e6:>6.2f} "
            f"{spec['context_length']:>10,} {live_mark:>5}  {aliases}"
        )
    for extra in sorted(live_ids - shown_ids):
        print(f"{extra:<30} {'live':<7} {route:<10} {'?':>7} {'?':>8} {'?':>7} {'?':>10} {'yes':>5}  -")
    return EXIT_OK


def cmd_status(args, config: dict) -> int:
    avail = sc.available_routes()
    active = sc.select_route(args.via, config.get("provider_priority"))
    print("Configured routes (key presence only):")
    for r, meta in sc.PROVIDERS.items():
        mark = "configured" if avail[r] else "not set"
        snap_note = " (Savant + Snap + Soul)" if meta["supports_snap"] else " (Savant)"
        print(f"  {r:<10} {mark:<12} {sc.base_url_for(r)}{snap_note}")
    print(f"Selected route: {active}")
    if not any(avail.values()):
        print("No API keys configured yet. Set SUBQ_API_KEY or BASETEN_API_KEY in ~/.config/env/secrets.env.", file=sys.stderr)
        return EXIT_API
    if avail.get(active):
        try:
            models = sc.fetch_models(active, force=True)
            ids = [m.get("id") for m in models if isinstance(m, dict)]
            print(f"Live /models check ({active}): OK ({len(ids)} models: {', '.join(str(i) for i in ids)})")
            return EXIT_OK
        except sc.ClientError as e:
            print(f"Live /models check ({active}): FAILED ({e})", file=sys.stderr)
            return EXIT_API
    return EXIT_API


def cmd_spend(args, config: dict) -> int:
    entries = read_ledger()
    now = dt.datetime.now()
    print(f"today   ${spent(entries, now.strftime('%Y-%m-%d')):.6f}")
    print(f"month   ${spent(entries, now.strftime('%Y-%m')):.6f}")
    print(f"all     ${spent(entries, ''):.6f}  ({len(entries)} calls; ledger {ledger_path()})")
    savant_calls = [e for e in entries if e.get("kind") == "savant"]
    snap_calls = [e for e in entries if e.get("kind") == "snap"]
    soul_calls = [e for e in entries if e.get("kind") == "soul"]
    cached_tok = sum(int(e.get("cached_tokens") or 0) for e in entries)
    saved_usd = cached_tok * (0.10 - 0.01) / 1e6
    print(f"savant  {len(savant_calls)} direct calls")
    print(f"snap    {len(snap_calls)} direct decision calls ({sum(int(e.get('questions') or 1) for e in snap_calls)} questions)")
    print(f"soul    {len(soul_calls)} Open Souls turns")
    print(f"cache   {cached_tok:,} cached tokens (saved ${saved_usd:.6f} via prefix cache)")
    failed = read_failures()
    print(f"failed  {len(failed)} calls recorded ({failures_path()})")
    return EXIT_OK


def cmd_failures(args, config: dict) -> int:
    if args.last < 0:
        raise Usage("--last must be >= 0")
    all_entries = read_failures()
    entries = all_entries[-args.last:] if args.last > 0 else []
    if args.json:
        for e in entries:
            print(json.dumps(e, ensure_ascii=False))
        return EXIT_OK
    if not entries:
        print(f"no failures shown ({len(all_entries)} total in {failures_path()})")
        return EXIT_OK
    for e in entries:
        t = e.get("timing") or {}
        cost = e.get("cost")
        print(
            f"{e.get('time')}  {e.get('profile')}  {e.get('model')}  route={e.get('route')}  "
            f"effort={e.get('effort', '-')}  max_tokens={e.get('max_tokens', '-')}"
        )
        print(f"    {e.get('stage')}: {e.get('status')}")
        print(
            f"    {t.get('total_s')} s total; first_text={t.get('first_text_s')} s; "
            f"keepalives={t.get('keepalives')}; chunks={t.get('data_chunks')}; "
            f"cost={'$' + format(cost, '.6f') if isinstance(cost, (int, float)) and math.isfinite(cost) else 'unreported'}"
        )
    print(f"{len(entries)} shown; log {failures_path()}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="savant_exec.py", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("run", "estimate"):
        p = sub.add_parser(name)
        p.add_argument("profile", help="reader, synthesizer, reviewer, adjudicator, architect, builder, extractor, seer, chat, raw")
        p.add_argument("brief", help="task instructions for SubQ Savant")
        p.add_argument("--model", help="savant (1.4), savant-latest, or route model ID")
        p.add_argument("--reasoning", help="minimal, low, medium, high (default), xhigh, or max")
        p.add_argument("--answer-tokens", type=int, help="visible answer token target (>= 1)")
        p.add_argument(
            "--reasoning-tokens",
            type=int,
            help="add to total max_tokens budget (>= 0; SubQ API has no separate reasoning cap—use --reasoning low on >1.5M-token packs)",
        )
        p.add_argument("--context", nargs="+", action="extend", help="files, directories, or globs to pack (up to 4M tokens)")
        p.add_argument(
            "--pack-order",
            choices=["path", "size-desc"],
            default="path",
            help="file order inside <context_pack>: path (default) or size-desc (largest static files first for prefix caching)",
        )
        p.add_argument("--attach", nargs="+", action="extend", help="images or PDFs to attach (PDFs require --via subq)")
        p.add_argument("--schema", help="JSON schema file for strict structured output")
        p.add_argument("--session", help="JSON session file for multi-turn / MISSING: follow-ups")
        p.add_argument("--approved-usd", type=float, help="approved ceiling in USD when above gate")
        p.add_argument("--allow", nargs="+", action="extend", help="packed file paths exempt from secret regexes")
        p.add_argument("--redact", action="store_true", help="replace denied email addresses with [email]")
        p.add_argument("--allow-large", action="store_true", help="pack files larger than --max-file-mb")
        p.add_argument("--max-file-mb", type=float, help="per-file size limit in MB (default 8)")
        p.add_argument("--via", choices=list(sc.PROVIDERS), help="force route: subq, baseten, or anyrouter")
        p.add_argument("--out", help="output path (default .subdaimon-output/savant-<profile>-<stamp>.md|.json)")
        p.add_argument("--quiet", action="store_true", help="suppress answer on stdout; print trailer to stderr")
        p.add_argument("--timeout", type=float, help="per-read socket idle timeout in seconds (default 900; api.subq.ai closes streams at ~1800s)")

    sp = sub.add_parser("snap", help="run SubQ Snap (/v1/systemone) structured decisions over up to 384K tokens")
    sp.add_argument("question", nargs="?", help="single question instruction (omit when using --questions-file)")
    sp.add_argument("--type", choices=["noul", "yesno", "choice", "score"], default="noul", help="question type (default: noul)")
    sp.add_argument("--name", default="decision", help="question key name in output answers (default: decision)")
    sp.add_argument("--choices", help="comma-separated distinct options for --type choice")
    sp.add_argument("--rubric", help="'|'-separated ordered levels for --type score")
    sp.add_argument("--criteria", help="raw JSON object or array for question criteria")
    sp.add_argument("--questions-file", help="JSON file defining 1 to 128 named questions")
    sp.add_argument("--state", help="inline text state to evaluate (combined with --context if both given)")
    sp.add_argument("--context", nargs="+", action="extend", help="files, folders, or globs to evaluate (up to 384K tokens)")
    sp.add_argument("--pack-order", choices=["path", "size-desc"], default="path", help="file order inside <context_pack>")
    sp.add_argument("--model", help="snap (subq-snap-latest), snap-1.2, snap-1.1, or snap-preview")
    sp.add_argument("--estimate", action="store_true", help="quote tokens and cost without sending")
    sp.add_argument("--approved-usd", type=float, help="approved ceiling in USD when above gate")
    sp.add_argument("--allow", nargs="+", action="extend", help="packed file paths exempt from secret regexes")
    sp.add_argument("--redact", action="store_true", help="replace denied email addresses with [email]")
    sp.add_argument("--allow-large", action="store_true", help="pack text files larger than --max-file-mb")
    sp.add_argument("--max-file-mb", type=float, help="per-file size limit in MB (default 8)")
    sp.add_argument("--via", choices=list(sc.PROVIDERS), help="provider route (Snap requires subq)")
    sp.add_argument("--out", help="output JSON path (default .subdaimon-output/snap-<stamp>.json)")
    sp.add_argument("--json", action="store_true", help="print full JSON response to stdout")
    sp.add_argument("--timeout", type=float, help="timeout in seconds (default 120)")

    sl = sub.add_parser("soul", help="run an extensible Open Souls cognitive turn (default soul: Artifex Maximus)")
    sl.add_argument("perception", help="incoming utterance, task, or event perceived by the soul")
    sl.add_argument("--soul-id", default="artifex-maximus", help="persistent soul instance ID (default: artifex-maximus)")
    sl.add_argument("--soul-session", help="explicit JSON path for persistent WorkingMemory & useSoulMemory state")
    sl.add_argument("--blueprint", help="custom Python blueprint file exporting BLUEPRINT or build_blueprint()")
    sl.add_argument("--soul-file", help="override personality markdown file for default Artifex Maximus blueprint")
    sl.add_argument("--process", help="force entry into a named MentalProcess (e.g. initial_process, brainstorms, awkward)")
    sl.add_argument("--scene", choices=["auto", "workspace_craft", "bazaar_synapp", "philology_sacred"], default="auto")
    sl.add_argument("--speaker", default="Tom", help="speaker name attached to the incoming Perception")
    sl.add_argument("--perception-action", default="said", help="Perception action verb (e.g. said, honked, whispered)")
    sl.add_argument("--no-subprocesses", action="store_true", help="skip background Open Souls subprocesses after main process")
    sl.add_argument("--trace", action="store_true", help="print internalMonologue, Snap mentalQuery/decision, and daimonic whispers to stderr")
    sl.add_argument("--context", nargs="+", action="extend", help="files, folders, or globs placed in WorkingMemory's `pack` region")
    sl.add_argument("--pack-order", choices=["path", "size-desc"], default="path", help="file order inside <context_pack>")
    sl.add_argument("--model", help="Savant model alias/ID for generative steps (default: savant)")
    sl.add_argument("--snap-model", help="Snap model alias/ID for mentalQuery/decision/score steps (default: snap)")
    sl.add_argument("--estimate", action="store_true", help="quote tokens and multi-step ceiling without sending")
    sl.add_argument("--approved-usd", type=float, help="approved ceiling in USD when above gate")
    sl.add_argument("--allow", nargs="+", action="extend", help="packed file paths exempt from secret regexes")
    sl.add_argument("--redact", action="store_true", help="replace denied email addresses with [email]")
    sl.add_argument("--allow-large", action="store_true", help="pack text files larger than --max-file-mb")
    sl.add_argument("--max-file-mb", type=float, help="per-file size limit in MB (default 8)")
    sl.add_argument("--via", choices=list(sc.PROVIDERS), help="provider route (soul mode requires subq for Snap)")
    sl.add_argument("--out", help="output markdown path (default .subdaimon-output/soul-<id>-<stamp>.md)")
    sl.add_argument("--json", action="store_true", help="emit structured JSON cognitive trace + response")
    sl.add_argument("--quiet", action="store_true", help="suppress response on stdout; print trailer to stderr")
    sl.add_argument("--timeout", type=float, help="HTTP timeout in seconds (default 900)")

    ss = sub.add_parser("soul-status", help="inspect persistent state, active MentalProcess, and memories of a soul")
    ss.add_argument("--soul-id", default="artifex-maximus")
    ss.add_argument("--soul-session")
    ss.add_argument("--json", action="store_true")

    sr = sub.add_parser("soul-reset", help="clear persistent WorkingMemory and useSoulMemory for a soul ID")
    sr.add_argument("--soul-id", default="artifex-maximus")
    sr.add_argument("--soul-session")

    st = sub.add_parser("status", help="check API key configuration and live /v1/models reachability")
    st.add_argument("--via", choices=list(sc.PROVIDERS))

    m = sub.add_parser("models", help="list Savant & Snap models, pricing, and context windows")
    m.add_argument("--via", choices=list(sc.PROVIDERS))
    m.add_argument("--refresh", action="store_true")

    sub.add_parser("spend", help="report daily/monthly/total spend, soul turns, and prefix-cache savings")

    f = sub.add_parser("failures", help="show recent failed calls and stream diagnostics")
    f.add_argument("--last", type=int, default=10)
    f.add_argument("--json", action="store_true")

    v = sub.add_parser("verify", help="re-verify exact quoted citations in an output markdown file")
    v.add_argument("output")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config()
        dispatch = {
            "estimate": cmd_estimate,
            "run": cmd_run,
            "snap": cmd_snap,
            "soul": cmd_soul,
            "soul-status": cmd_soul_status,
            "soul-reset": cmd_soul_reset,
            "status": cmd_status,
            "models": cmd_models,
            "spend": cmd_spend,
            "failures": cmd_failures,
            "verify": cmd_verify,
        }
        return dispatch[args.command](args, config)
    except Usage as e:
        print(f"Usage: {e}", file=sys.stderr)
        return EXIT_USAGE
    except Egress as e:
        print("Egress guard: this request would carry material that may not leave the machine.", file=sys.stderr)
        for f in e.findings:
            print(f"  {f.path}:{f.line}  {f.kind}", file=sys.stderr)
        print(
            "Remove the file, pass --redact for email addresses, or --allow <path> for a verified false-positive secret pattern.",
            file=sys.stderr,
        )
        return EXIT_EGRESS
    except sc.ClientError as e:
        print(f"SubQ client: {e}", file=sys.stderr)
        return EXIT_USAGE if e.usage else EXIT_API


if __name__ == "__main__":
    sys.exit(main())
