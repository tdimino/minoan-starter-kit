"""Parallel fan-out runner (`codex-batch`) for subq-orchestrator.

Runs a directory or glob of packets through `codex` workers with:
- A shared live spend cap (`--total-usd`) + optional per-packet cap (`--per-item-usd`) enforced against Codex session logs
- Live progress reporting on stderr
- Atomic `batch-state.json` persistence for idempotent `--resume`
- Post-run tool-use (`--min-commands`) and packet-item coverage verification
- Safe two-stage `--schema` formatting (research in Codex, strict JSON in Stage 2 with egress & budget guards)
"""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import glob as glob_mod
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any

import citations as ct
import codex_runner as cr
import context_pack as cp
import savant_client as sc

PACKET_SUFFIXES = {".json", ".md", ".txt"}
SKIP_PACKET_NAMES = {"batch-state.json", "schema.json", "controls.json"}
DEFAULT_ITEMS_KEYS = ("entries", "items", "results", "records", "names")
DEFAULT_ID_KEYS = ("name", "token", "id", "key", "term", "headword")


def _is_eligible_packet_file(cand: Path, *, root_real: Path | None, explicit: bool) -> tuple[bool, Path | None, str]:
    """Validate candidate packet path against symlink escapes, protected dirs, forbidden names, and suffix rules."""
    if not cand.exists():
        return False, None, "missing"
    if not cand.is_file():
        return False, None, "not a file"
    if cp.is_forbidden_path(cand):
        return False, None, "forbidden"
    try:
        real = cand.resolve(strict=True)
    except OSError:
        return False, None, "unresolvable"
    if cp.is_forbidden_path(real, cp._display(real)):
        return False, None, "forbidden"
    if root_real is not None and not real.is_relative_to(root_real):
        return False, None, "symlink_escape"
    check_parts = real.relative_to(root_real).parts if (root_real is not None and real.is_relative_to(root_real)) else real.parts
    if any(part in cp.ALWAYS_SKIP_DIRS for part in check_parts):
        return False, None, "protected_dir"
    if not explicit:
        name = cand.name
        if (
            name.startswith(".")
            or name in SKIP_PACKET_NAMES
            or name.endswith(".manifest.json")
            or name.endswith(".cost.json")
            or cand.suffix.lower() not in PACKET_SUFFIXES
        ):
            return False, None, "filtered"
    return True, real, ""


def discover_packets(
    specs: list[str],
    *,
    workdir: Path,
    prefer_workdir: bool = False,
) -> list[Path]:
    """Resolve directories, globs, or explicit files into a deterministic, symlink-confined sorted list of packets."""
    seen: set[Path] = set()
    found: list[Path] = []
    for raw in specs:
        if any(ch in raw for ch in ("*", "?", "[")):
            if os.path.isabs(raw):
                pattern = raw
            elif prefer_workdir:
                pattern = str(workdir / raw)
            else:
                wd_pat = str(workdir / raw)
                pattern = wd_pat if glob_mod.glob(wd_pat, recursive=True) else raw
            root_real = cp._glob_root(pattern).resolve()
            matches = sorted(Path(m) for m in glob_mod.glob(pattern, recursive=True))
            for cand in matches:
                ok, real, _why = _is_eligible_packet_file(cand, root_real=root_real, explicit=False)
                if ok and real is not None and real not in seen:
                    seen.add(real)
                    found.append(real)
        else:
            p = Path(raw)
            if not p.is_absolute():
                wd_cand = workdir / p
                if prefer_workdir or (not p.exists() and wd_cand.exists()):
                    p = wd_cand
            if cp.is_forbidden_path(raw, p):
                raise cp.ForbiddenFileError(raw)
            if p.is_dir():
                root_real = p.resolve()
                if cp.is_forbidden_path(root_real, cp._display(root_real)) or any(
                    part in cp.ALWAYS_SKIP_DIRS for part in root_real.parts
                ):
                    raise cp.ForbiddenFileError(cp._display(root_real))
                for child in sorted(p.iterdir()):
                    ok, real, _why = _is_eligible_packet_file(child, root_real=root_real, explicit=False)
                    if ok and real is not None and real not in seen:
                        seen.add(real)
                        found.append(real)
            elif p.is_file():
                ok, real, why = _is_eligible_packet_file(p, root_real=None, explicit=True)
                if why in ("forbidden", "protected_dir"):
                    raise cp.ForbiddenFileError(raw)
                if ok and real is not None and real not in seen:
                    seen.add(real)
                    found.append(real)
            else:
                raise FileNotFoundError(f"packet path not found: {raw}")
    return found


def extract_expected_items(packet_path: Path, coverage_key: str) -> list[str]:
    """Extract deduplicated expected item keys from a JSON packet (e.g. `packet['names']`)."""
    if not coverage_key or packet_path.suffix.lower() != ".json":
        return []
    try:
        obj = json.loads(packet_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    if not isinstance(obj, dict):
        return []
    val = obj.get(coverage_key)
    if isinstance(val, list) and val and all(isinstance(x, str) and x.strip() for x in val):
        return list(dict.fromkeys(x.strip() for x in val))
    return []


def _strip_fences(raw: str) -> str:
    s = raw.strip()
    if s.startswith("```"):
        first_nl = s.find("\n")
        if first_nl != -1 and s.endswith("```"):
            inner = s[first_nl + 1 : -3].strip()
            return inner
        if s.endswith("```") and len(s) > 6:
            body = s[3:-3].strip()
            if body.startswith("json"):
                body = body[4:].strip()
            return body
    return s


def _looks_like_json(text: str) -> bool:
    s = _strip_fences(text)
    return s.startswith("{") or s.startswith("[")


def check_packet_coverage(
    output_text: str,
    expected_items: list[str],
    *,
    items_key: str | None = None,
    id_key: str | None = None,
) -> tuple[bool, dict[str, Any]]:
    """Verify that JSON output covers every expected item for this packet with no extras, duplicates, or unidentified rows."""
    if not expected_items:
        return True, {"checked": False}
    stripped = _strip_fences(output_text)
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError as e:
        return False, {
            "checked": True,
            "error": f"output is not valid JSON: {e}",
            "expected": len(expected_items),
            "missing": expected_items,
            "extra": [],
            "duplicates": [],
            "unidentified": 0,
        }

    records: list[Any] | None = None
    if isinstance(parsed, list):
        records = parsed
    elif isinstance(parsed, dict):
        keys_to_try = [items_key] if items_key else list(DEFAULT_ITEMS_KEYS)
        for k in keys_to_try:
            if k and isinstance(parsed.get(k), list):
                records = parsed[k]
                break
        if records is None and items_key is None:
            list_vals = [v for v in parsed.values() if isinstance(v, list)]
            if len(list_vals) == 1:
                records = list_vals[0]

    if records is None:
        return False, {
            "checked": True,
            "error": f"could not locate item list in JSON output (tried {items_key or DEFAULT_ITEMS_KEYS})",
            "expected": len(expected_items),
            "missing": expected_items,
            "extra": [],
            "duplicates": [],
            "unidentified": 0,
        }

    found_ids: list[str] = []
    unidentified = 0
    id_keys_to_try = [id_key] if id_key else list(DEFAULT_ID_KEYS)
    for rec in records:
        if isinstance(rec, str):
            val = rec.strip()
            if val:
                found_ids.append(val)
            else:
                unidentified += 1
        elif isinstance(rec, dict):
            val = None
            for k in id_keys_to_try:
                if k and isinstance(rec.get(k), str) and rec[k].strip():
                    val = rec[k].strip()
                    break
            if val is not None:
                found_ids.append(val)
            else:
                unidentified += 1
        else:
            unidentified += 1

    expected_set = set(expected_items)
    found_set = set(found_ids)
    missing = [x for x in expected_items if x not in found_set]
    extra = [x for x in found_ids if x not in expected_set]
    seen_once: set[str] = set()
    duplicates: list[str] = []
    for x in found_ids:
        if x in seen_once and x not in duplicates:
            duplicates.append(x)
        seen_once.add(x)

    ok = not missing and not extra and not duplicates and unidentified == 0
    return ok, {
        "checked": True,
        "expected": len(expected_items),
        "found": len(found_ids),
        "missing": missing,
        "extra": extra,
        "duplicates": duplicates,
        "unidentified": unidentified,
    }


def _build_packet_prompt(
    packet_id: str,
    packet_path: Path,
    packet_text: str,
    workdir: Path,
    brief_text: str,
    expected_items: list[str],
    *,
    is_resume: bool = False,
) -> str:
    try:
        shown_path = str(packet_path.relative_to(workdir))
    except ValueError:
        shown_path = str(packet_path)

    if is_resume:
        cov = (
            f"Cover every one of these items and no others: {', '.join(expected_items)}."
            if expected_items
            else f"Complete packet `{packet_id}`."
        )
        return (
            f"You were stopped before finishing packet `{packet_id}` (`{shown_path}`).\n"
            f"Your earlier tool outputs are above. Run only the minimal additional commands still needed, "
            f"with short bounded outputs, then produce your complete final report. {cov}"
        )

    parts = [f'<packet id="{packet_id}" path="{shown_path}">']
    if len(packet_text) <= 65_536:
        parts.append(packet_text.rstrip())
    else:
        parts.append(f"(Packet file is {len(packet_text):,} bytes; inspect `{shown_path}` directly.)")
    parts.append("</packet>")
    if expected_items:
        parts.append(
            f"<coverage_requirement>\nProduce one entry for every item in this packet ({len(expected_items)} total) "
            f"and no items from outside this packet: {', '.join(expected_items)}\n</coverage_requirement>"
        )
    if brief_text.strip():
        parts.append(brief_text.strip())
    return "\n\n".join(parts)


def _load_batch_state(path: Path, *, strict: bool = False) -> dict[str, Any]:
    if not path.exists():
        return {"packets": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        if strict:
            raise ValueError(f"cannot read batch state {path}: {e}") from e
        return {"packets": {}}
    if not isinstance(data, dict) or not isinstance(data.get("packets"), dict):
        if strict:
            raise ValueError(f"invalid batch state schema in {path}")
        return {"packets": {}}
    return data


def _save_batch_state(path: Path, state: dict[str, Any]) -> None:
    sc.write_private_file(path, json.dumps(state, indent=2, ensure_ascii=False) + "\n")


def run_codex_batch(args, config: dict, se: Any) -> int:
    """Execute `savant_exec.py codex-batch` with shared live budget, progress, resume, and coverage checks."""
    se._validate_numeric_flags(args)
    canon_prof, profile = se.canonical_profile(args.profile, config)
    route = se._select_codex_route(args.via, config.get("provider_priority"))
    if args.search and route == "openrouter":
        raise se.Usage("--search requires --via subq (OpenRouter's Savant endpoint does not expose SubQ's Responses web_search tool)")
    if args.resume and not args.out_dir:
        raise se.Usage("--resume requires --out-dir <DIR> pointing to the batch directory containing batch-state.json")

    workdir = Path(args.cd).resolve() if args.cd else Path.cwd().resolve()
    if not workdir.is_dir():
        raise se.Usage(f"--cd directory does not exist: {args.cd}")
    se._check_codex_workdir(args.cd, workdir)

    if args.sandbox == "read-only" and args.worktree:
        raise se.Usage("--worktree requires write access; omit `--sandbox read-only`")
    sandbox = args.sandbox or ("workspace-write" if (args.worktree or canon_prof in cr.WRITE_PROFILES) else "read-only")

    model = sc.resolve_model(args.model or profile["model"], route, family="savant")
    default_eff = profile.get("effort")
    if args.reasoning:
        effort = sc.check_effort(args.reasoning, route=route)
    elif route == "openrouter" and default_eff in ("high", "max"):
        effort = "medium"
    else:
        effort = sc.check_effort(default_eff, route=route)

    addresses = cp.deny_addresses(config.get("egress_denylist"))
    exempt = cp.normalize_exempt(args.allow)
    schema_obj, _ = se._validate_schema(args.schema, addresses, exempt)
    schema_path = Path(args.schema).resolve() if args.schema else None
    raw_codex_schema = bool(getattr(args, "raw_codex_schema", False))
    two_stage_schema = bool(schema_obj is not None and not raw_codex_schema)
    codex_schema_path = schema_path if (schema_path is not None and raw_codex_schema) else None
    structured_json = (canon_prof == "extractor") or (schema_obj is not None)

    try:
        packets = discover_packets(args.packets, workdir=workdir, prefer_workdir=bool(args.cd))
    except cp.ForbiddenFileError as e:
        raise se.Egress([cp.Finding(e.shown_path, 0, "credentials file")]) from e
    except FileNotFoundError as e:
        raise se.Usage(str(e)) from e
    if not packets:
        raise se.Usage(f"no packet files ({', '.join(sorted(PACKET_SUFFIXES))}) found for: {', '.join(args.packets)}")

    packet_entries: list[tuple[str, Path]] = []
    used_ids: set[str] = set()
    for p in packets:
        pid = p.stem
        if pid in used_ids:
            idx = 2
            while f"{pid}-{idx}" in used_ids:
                idx += 1
            pid = f"{pid}-{idx}"
        used_ids.add(pid)
        packet_entries.append((pid, p))

    out_dir = (
        Path(args.out_dir).resolve()
        if args.out_dir
        else (Path.cwd() / ".subdaimon-output" / f"codex-batch-{canon_prof}-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}").resolve()
    )
    expected_ext = ".json" if structured_json else ".md"
    # Never allow output files to overwrite input packet files in place.
    for pid, ppath in packet_entries:
        cand_out = (out_dir / f"{pid}{expected_ext}").resolve()
        if cand_out == ppath.resolve():
            raise se.Usage(
                f"output path {cand_out} would overwrite input packet {ppath}; pass a separate --out-dir"
            )

    brief_file_real: Path | None = None
    brief_file_label: str | None = None
    brief_file_text = ""
    if args.brief_file:
        bf = Path(args.brief_file)
        if not bf.is_absolute():
            wd_bf = workdir / bf
            if args.cd or (not bf.exists() and wd_bf.exists()):
                bf = wd_bf
        if cp.is_forbidden_path(args.brief_file, cp._display(bf)):
            raise se.Egress([cp.Finding(args.brief_file, 0, "credentials file")])
        if not bf.is_file():
            raise se.Usage(f"brief file not found: {args.brief_file}")
        brief_file_real = bf.resolve()
        brief_file_label = cp._display(brief_file_real)
        if cp.is_forbidden_path(brief_file_real, brief_file_label) or any(
            part in cp.ALWAYS_SKIP_DIRS for part in brief_file_real.parts
        ):
            raise se.Egress([cp.Finding(brief_file_label, 0, "credentials file")])
        brief_file_text = brief_file_real.read_text(encoding="utf-8")

    inline_brief = args.brief or ""
    brief_parts = [part.strip() for part in (brief_file_text, inline_brief) if part.strip()]
    brief_text = "\n\n".join(brief_parts)

    max_tool_tokens = (
        int(args.max_tool_tokens)
        if getattr(args, "max_tool_tokens", None) is not None
        else cr.DEFAULT_TOOL_OUTPUT_TOKEN_LIMIT
    )
    explicit_min_cmds = getattr(args, "min_commands", None)
    min_commands = (
        int(explicit_min_cmds)
        if explicit_min_cmds is not None
        else (0 if args.search else (1 if canon_prof in cr.TOOL_REQUIRED_PROFILES else 0))
    )

    persona_text = ""
    if canon_prof != "raw":
        persona_file = se.agents_dir() / f"{canon_prof}.md"
        if not persona_file.exists():
            raise se.Usage(f"profile '{canon_prof}' has no persona file at {persona_file}")
        persona_text = persona_file.read_text(encoding="utf-8")

    schema_hint_str = None
    if two_stage_schema and schema_path is not None:
        try:
            schema_hint_str = str(schema_path.relative_to(workdir))
        except ValueError:
            schema_hint_str = str(schema_path)

    instructions = cr.build_codex_instructions(
        canon_prof,
        persona_text,
        sandbox=sandbox,
        structured_json=(structured_json and not two_stage_schema),
        two_stage_schema=two_stage_schema,
        schema_hint_path=schema_hint_str,
        max_tool_tokens=max_tool_tokens,
    )

    # Egress scan over brief, brief-file, instructions, packet paths & contents, and steering files.
    max_bytes = int(float(config.get("max_file_mb", cp.DEFAULT_MAX_FILE_MB)) * 1024 * 1024)
    texts: list[tuple[str, str]] = [("<brief>", inline_brief), ("<persona>", instructions)]
    if brief_file_label is not None:
        texts.append((brief_file_label, brief_file_text))
        texts.append(("<brief path>", brief_file_label))

    packet_texts: dict[str, str] = {}
    expected_by_pkt: dict[str, list[str]] = {}
    coverage_key = "" if args.no_coverage_check else (args.coverage_key or "names")

    for pid, ppath in packet_entries:
        shown = cp._display(ppath)
        try:
            rel_hint = str(ppath.relative_to(workdir))
        except ValueError:
            rel_hint = str(ppath)
        texts.append(("<packet paths>", f"{pid} {rel_hint}"))
        try:
            size = ppath.stat().st_size
            if size > max_bytes:
                raise se.Usage(f"packet {ppath} ({size:,} bytes) exceeds max_file_mb ({max_bytes:,} bytes)")
            raw_bytes = ppath.read_bytes()
        except OSError as e:
            raise se.Usage(f"cannot read packet {ppath}: {e}") from e
        if b"\0" in raw_bytes[:8192]:
            raise se.Usage(f"packet {ppath} appears to be a binary file")
        ptxt = raw_bytes.decode("utf-8", "replace")
        packet_texts[pid] = ptxt
        texts.append((shown, ptxt))
        expected_by_pkt[pid] = extract_expected_items(ppath, coverage_key) if coverage_key else []

    for steering in ("AGENTS.md", "AGENTS.override.md", "CLAUDE.md"):
        sp = workdir / steering
        if sp.exists() or sp.is_symlink():
            try:
                sp_real = sp.resolve(strict=True)
            except OSError:
                continue
            sp_label = cp._display(sp_real)
            if cp.is_forbidden_path(steering, sp_real, sp_label):
                raise se.Egress([cp.Finding(sp_label, 0, "credentials file")])
            if sp_real.is_file():
                try:
                    texts.append((sp_label, sp_real.read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    pass

    redacted_labels = {"<brief>", "<persona>"}
    findings = cp.scan(texts, addresses, exempt=exempt)
    if args.redact:
        inline_brief = cp.redact(inline_brief, addresses)
        brief_text = "\n\n".join(p.strip() for p in (brief_file_text, inline_brief) if p.strip())
        instructions = cp.redact(instructions, addresses)
        findings = [f for f in findings if not (f.kind == "denied email address" and f.path in redacted_labels)]
    if findings:
        raise se.Egress(findings)

    # Load batch state and compute remaining worklist BEFORE quoting/gating so `--resume` only gates remaining work.
    state_path = out_dir / "batch-state.json"
    if args.resume:
        try:
            state = _load_batch_state(state_path, strict=True)
        except ValueError as e:
            raise se.Usage(str(e)) from e
    else:
        state = {"packets": {}}

    worklist: list[tuple[str, Path, str | None, dict[str, Any]]] = []
    skipped_ok = 0
    for pid, ppath in packet_entries:
        prev = state["packets"].get(pid) or {}
        prev_out = Path(prev["output"]) if prev.get("output") else None
        same_packet = (not prev.get("packet_path")) or (Path(prev["packet_path"]).resolve() == ppath.resolve())
        same_ext = (prev_out is not None) and (prev_out.suffix == expected_ext)
        if (
            args.resume
            and prev.get("status") == "ok"
            and prev.get("coverage_ok", True)
            and prev_out is not None
            and prev_out.exists()
            and same_packet
            and same_ext
        ):
            skipped_ok += 1
            continue
        resume_tid = None
        if (
            args.resume
            and same_packet
            and prev.get("thread_id")
            and prev.get("status") in ("stopped_at_cap", "stopped_by_signal", "timeout")
        ):
            resume_tid = str(prev["thread_id"])
        worklist.append((pid, ppath, resume_tid, dict(prev)))

    if not worklist:
        print(f"[codex-batch] all {len(packet_entries)} packets already completed in {out_dir}", file=sys.stderr)
        return se.EXIT_OK

    est_calls = (
        int(args.est_calls)
        if getattr(args, "est_calls", None) is not None
        else cr.PROFILE_DEFAULT_EST_CALLS.get(canon_prof, 40)
    )
    growth_tok = (
        int(args.est_growth_tokens)
        if getattr(args, "est_growth_tokens", None) is not None
        else cr.DEFAULT_EST_GROWTH_TOKENS
    )
    avg_pkt_tok = sum(cp.estimate_tokens(packet_texts[pid]) for pid, _, _, _ in worklist) // max(len(worklist), 1)
    first_in = cr.CODEX_BASELINE_PROMPT_TOKENS + cp.estimate_tokens(instructions) + cp.estimate_tokens(brief_text) + avg_pkt_tok
    per_pkt_est = cr.estimate_codex_cost(
        first_turn_in=first_in,
        est_calls=est_calls,
        growth_per_call=growth_tok,
        price_in=model["price_in"],
        price_cached=model["price_cached"],
        price_out=model["price_out"],
    )
    if two_stage_schema:
        per_pkt_est["estimated_usd"] += se._estimate_stage2_ceiling(model)
    est_total = per_pkt_est["estimated_usd"] * len(worklist)

    total_cap = (
        float(args.total_usd)
        if args.total_usd is not None
        else (float(args.approved_usd) if (args.approved_usd is not None and args.approved_usd > 0) else None)
    )
    ceiling = float(args.total_usd) if args.total_usd is not None else est_total

    rule = se.find_spend_rule(
        workdir,
        *[p for _, p in packet_entries],
        str(brief_file_real) if brief_file_real else None,
        args.schema,
        str(out_dir),
    )
    gate = 0.0 if rule else float(config["gate_usd"])
    parallel = min(int(args.parallel), len(worklist))
    cap_note = f", shared cap --total-usd ${total_cap:.2f}" if total_cap is not None else ""
    skip_note = f" ({skipped_ok} skipped via --resume)" if skipped_ok else ""
    quote = (
        f"Codex batch ({len(worklist)}/{len(packet_entries)} packets{skip_note}, parallel={parallel}, profile={canon_prof}, sandbox={sandbox}) "
        f"via {route} ({model['id']}) at effort={effort}, "
        f"~${per_pkt_est['estimated_usd']:.4f}/packet (~${est_total:.4f} est total){cap_note}"
    )

    exe = cr.codex_binary()
    if not exe and not args.estimate:
        raise se.Usage("Codex CLI (`codex`) not found on PATH; install with `npm install -g @openai/codex`")

    blocked = se.approval_needed(ceiling, gate, rule, quote, args.approved_usd)
    if args.estimate:
        c_ver = cr.codex_version(exe) if exe else None
        codex_note = f"codex={c_ver}" if c_ver else "codex=NOT INSTALLED"
        print(f"({codex_note}) " + (blocked if blocked else f"{quote}. Within the gate (${gate:.2f}); would be sent."))
        return se.EXIT_OK
    if blocked:
        print(blocked, file=sys.stderr)
        return se.EXIT_GATE

    daily_err = se.check_daily_ceiling(ceiling, config)
    if daily_err:
        print(daily_err, file=sys.stderr)
        return se.EXIT_GATE

    out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    state.setdefault("meta", {})
    state["meta"].update({
        "profile": canon_prof,
        "route": route,
        "model": model["id"],
        "effort": effort,
        "sandbox": sandbox,
        "total_cap_usd": total_cap,
        "per_item_usd": args.per_item_usd,
        "parallel": parallel,
        "started_at": dt.datetime.now().isoformat(timespec="seconds"),
    })

    api_key = sc.load_api_key(route)
    # Pre-warm the cached 4M model catalog once before spawning parallel workers.
    cr.ensure_codex_catalog(model["id"], route, binary=exe)
    now_date = dt.datetime.now().strftime("%Y-%m-%d")
    today_spent = se.spent(se.read_ledger(), now_date)
    daily_remaining = max(float(config["daily_ceiling_usd"]) - today_spent, 0.0)
    pricing = {
        "price_in": model["price_in"],
        "price_cached": model["price_cached"],
        "price_out": model["price_out"],
    }

    print(f"Sending: {quote}\nBATCH_OUT_DIR={out_dir}", file=sys.stderr)

    lock = threading.Lock()
    shared_stop = threading.Event()
    batch_stop_reason = [""]
    batch_stop_sig = [0]
    sig_count = [0]
    completed_cost = [0.0]
    active_info: dict[str, dict[str, Any]] = {}
    done_count = [skipped_ok]
    fail_count = [0]
    started_at = time.monotonic()

    def _check_caps_locked() -> None:
        tot = completed_cost[0] + sum(float(v.get("cost_usd") or 0.0) for v in active_info.values())
        if total_cap is not None and tot >= total_cap:
            if not batch_stop_reason[0]:
                batch_stop_reason[0] = "total_cap"
            shared_stop.set()
        elif tot >= daily_remaining:
            if not batch_stop_reason[0]:
                batch_stop_reason[0] = "daily_cap"
            shared_stop.set()

    def _emit_progress() -> None:
        with lock:
            act_cost = sum(float(v.get("cost_usd") or 0.0) for v in active_info.values())
            tot_spent = completed_cost[0] + act_cost
            cap_str = f"/${total_cap:.2f}" if total_cap is not None else ""
            workers_str = " ".join(
                f"{k}:{v.get('commands', 0)}cmds/${float(v.get('cost_usd') or 0.0):.4f}"
                for k, v in sorted(active_info.items())
            )
            line = (
                f"[codex-batch] done={done_count[0]}/{len(packet_entries)} active={len(active_info)} "
                f"failed={fail_count[0]} spent=${tot_spent:.4f}{cap_str} elapsed={int(time.monotonic() - started_at)}s"
            )
            if workers_str:
                line += f" | {workers_str}"
        print(line, file=sys.stderr)

    prev_sigint = None
    prev_sigterm = None
    in_main = threading.current_thread() is threading.main_thread()
    if in_main:
        def _on_sig(signum: int, _frame: Any) -> None:
            sig_count[0] += 1
            batch_stop_sig[0] = signum
            if not batch_stop_reason[0]:
                batch_stop_reason[0] = "signal"
            shared_stop.set()
            if sig_count[0] >= 2 and signum == signal.SIGINT:
                raise KeyboardInterrupt

        prev_sigint = signal.signal(signal.SIGINT, _on_sig)
        prev_sigterm = signal.signal(signal.SIGTERM, _on_sig)

    progress_stop = threading.Event()
    progress_interval = float(os.environ.get("SUBQ_ORCH_BATCH_PROGRESS_S", "5.0"))

    def _progress_loop() -> None:
        while not progress_stop.wait(timeout=max(progress_interval, 0.2)):
            _emit_progress()

    prog_thread = threading.Thread(target=_progress_loop, daemon=True)
    prog_thread.start()

    def _run_one(pid: str, ppath: Path, resume_tid: str | None, prev_rec: dict[str, Any]) -> dict[str, Any]:
        prior_cost = float(prev_rec.get("cost") or 0.0) if resume_tid else 0.0
        prior_cmds = int(prev_rec.get("commands") or 0) if resume_tid else 0
        with lock:
            if shared_stop.is_set():
                return {"packet": pid, "status": "skipped_budget", "cost": prior_cost, "coverage_ok": False}
            spent_now = completed_cost[0] + sum(float(v.get("cost_usd") or 0.0) for v in active_info.values())
            remaining = (total_cap - spent_now) if total_cap is not None else None
            daily_rem = daily_remaining - spent_now
            if (remaining is not None and remaining <= 0.0) or daily_rem <= 0.0:
                if not batch_stop_reason[0]:
                    batch_stop_reason[0] = "total_cap" if (remaining is not None and remaining <= 0.0) else "daily_cap"
                shared_stop.set()
                return {"packet": pid, "status": "skipped_budget", "cost": prior_cost, "coverage_ok": False}
            worker_cap = args.per_item_usd
            if remaining is not None:
                worker_cap = min(worker_cap, remaining) if worker_cap is not None else remaining
            active_info[pid] = {"commands": 0, "cost_usd": 0.0, "thread_id": resume_tid or ""}

        try:
            expected = expected_by_pkt[pid]
            prompt = _build_packet_prompt(
                pid,
                ppath,
                packet_texts[pid],
                workdir,
                brief_text,
                expected,
                is_resume=bool(resume_tid),
            )
            now = dt.datetime.now()
            out_path = out_dir / f"{pid}{expected_ext}"
            manifest_path = out_path.with_suffix(".manifest.json")

            def _on_prog(info: dict[str, Any]) -> None:
                with lock:
                    active_info[pid] = info
                    _check_caps_locked()

            try:
                res = cr.run_codex_savant(
                    prompt=prompt,
                    model_id=model["id"],
                    route=route,
                    effort=effort,
                    api_key=api_key,
                    developer_instructions=instructions,
                    workdir=workdir,
                    sandbox=sandbox,
                    schema_path=codex_schema_path,
                    worktree=bool(args.worktree),
                    ephemeral=False,
                    resume_session=resume_tid,
                    search=bool(args.search),
                    timeout=args.timeout if args.timeout is not None else 900.0,
                    max_usd=worker_cap,
                    daily_remaining_usd=max(daily_rem, 0.0),
                    pricing=pricing,
                    max_tool_tokens=max_tool_tokens,
                    on_progress=_on_prog,
                    external_stop=shared_stop,
                    install_signal_handlers=False,
                    binary=exe,
                )
            except sc.ClientError as e:
                rec = {
                    **prev_rec,
                    "packet": pid,
                    "packet_path": str(ppath),
                    "status": f"launch_error: {e}",
                    "thread_id": resume_tid or prev_rec.get("thread_id") or "",
                    "cost": round(prior_cost, 6),
                    "coverage_ok": False,
                }
                with lock:
                    active_info.pop(pid, None)
                    fail_count[0] += 1
                    state["packets"][pid] = rec
                    _save_batch_state(state_path, state)
                return rec

            uncached_in = max(res.input_tokens - res.cached_input_tokens, 0)
            stage1_cost = round(
                uncached_in * model["price_in"]
                + res.cached_input_tokens * model["price_cached"]
                + res.output_tokens * model["price_out"],
                6,
            )
            cache_saved = round(res.cached_input_tokens * max(model["price_in"] - model["price_cached"], 0.0), 6)

            # Update live tracker with reconciled Stage 1 cost immediately so queued workers see accurate spend.
            with lock:
                if pid in active_info:
                    active_info[pid]["cost_usd"] = stage1_cost
                    active_info[pid]["commands"] = len(res.commands)
                _check_caps_locked()
                remaining_after_s1 = (
                    total_cap - (completed_cost[0] + sum(float(v.get("cost_usd") or 0.0) for v in active_info.values()))
                    if total_cap is not None
                    else None
                )
                stop_now = shared_stop.is_set()

            cum_cmds = prior_cmds + len(res.commands)
            content_out = res.content
            stage1_path: Path | None = None
            stage2_cost = 0.0

            if res.stopped_reason in ("cap", "daily_cap"):
                status = "stopped_at_cap"
            elif res.stopped_reason == "external_stop":
                status = "stopped_by_signal" if batch_stop_reason[0] == "signal" else "stopped_at_cap"
            elif res.stopped_reason == "signal":
                status = "stopped_by_signal"
            elif res.stopped_reason == "timeout":
                status = "timeout"
            elif res.returncode != 0 or res.error:
                status = res.error or f"codex exited {res.returncode}"
            elif cum_cmds < min_commands:
                status = f"insufficient tool use (commands={cum_cmds} < min_commands={min_commands})"
            elif not content_out.strip():
                status = "empty response from codex"
            else:
                status = "ok"

            # Record Stage 1 spend immediately before Stage 2 or output writes.
            se.append_ledger({
                "time": now.isoformat(timespec="seconds"),
                "cwd": str(workdir),
                "kind": "codex",
                "profile": f"{canon_prof}:batch:{pid}",
                "route": route,
                "model": model["id"],
                "served": model["id"],
                "effort": effort,
                "sandbox": sandbox,
                "status": status,
                "stopped_reason": res.stopped_reason or None,
                "resumed_from": resume_tid,
                "turns": res.turns,
                "api_calls": res.api_calls,
                "peak_context_tokens": res.peak_context_tokens,
                "commands": len(res.commands),
                "prompt_tokens": res.input_tokens,
                "completion_tokens": res.output_tokens,
                "reasoning_tokens": res.reasoning_tokens,
                "cached_tokens": res.cached_input_tokens,
                "cache_saved_usd": cache_saved,
                "cost": stage1_cost,
                "request_id": res.thread_id,
                "session_log": res.session_log or None,
                "output": str(out_path),
                "seconds": res.seconds,
            })

            if status == "ok" and two_stage_schema:
                stage1_path = out_path.with_suffix(".stage1.md")
                sc.write_private_file(stage1_path, content_out + ("\n" if not content_out.endswith("\n") else ""))
                if stop_now:
                    status = "stopped_by_signal" if batch_stop_reason[0] == "signal" else "stopped_at_cap"
                    content_out = ""
                else:
                    formatted, stage2_cost, _s2u, stage2_err, _s2c = se._format_codex_stage2_schema(
                        stage1_text=content_out,
                        schema_obj=schema_obj,
                        route=route,
                        model=model,
                        api_key=api_key,
                        timeout=args.timeout if args.timeout is not None else 900.0,
                        workdir=workdir,
                        now=now,
                        out_path=out_path,
                        config=config,
                        addresses=addresses,
                        exempt=exempt,
                        redact=bool(args.redact),
                        remaining_budget=remaining_after_s1,
                    )
                    if stage2_err:
                        status = stage2_err
                        content_out = ""
                    else:
                        content_out = formatted
            elif status == "ok" and structured_json and content_out.strip():
                content_out = se._strip_json_fences(content_out)
                try:
                    json.loads(content_out)
                except json.JSONDecodeError as e:
                    status = f"invalid JSON output: {e}"

            coverage_ok = True
            coverage_info: dict[str, Any] = {"checked": False}
            if status == "ok" and expected:
                if structured_json or _looks_like_json(content_out):
                    coverage_ok, coverage_info = check_packet_coverage(
                        content_out,
                        expected,
                        items_key=args.output_items_key,
                        id_key=args.output_item_id_key,
                    )
                    if not coverage_ok:
                        parts_cov = [
                            f"missing={len(coverage_info.get('missing') or [])}",
                            f"extra={len(coverage_info.get('extra') or [])}",
                        ]
                        if coverage_info.get("duplicates"):
                            parts_cov.append(f"duplicates={len(coverage_info['duplicates'])}")
                        if coverage_info.get("unidentified"):
                            parts_cov.append(f"unidentified={coverage_info['unidentified']}")
                        if coverage_info.get("error"):
                            parts_cov.append(str(coverage_info["error"]))
                        status = f"coverage_failed ({', '.join(parts_cov)})"
                else:
                    coverage_info = {"checked": False, "reason": "non-JSON markdown output"}

            run_pkt_cost = round(stage1_cost + stage2_cost, 6)
            cum_pkt_cost = round(prior_cost + run_pkt_cost, 6)
            if structured_json:
                cited = "n/a"
                ws_manifest = cp.manifest([])
                if content_out:
                    sc.write_private_file(out_path, content_out + ("\n" if not content_out.endswith("\n") else ""))
            else:
                ws_manifest = se._workspace_manifest_for_citations(content_out, workdir)
                cited, _probs = ct.summarise(ct.check_answer(content_out, ws_manifest))
                if content_out or not out_path.exists():
                    trailer = (
                        f"<!-- codex-exec: status={status} packet={pid} route={route} model={model['id']} "
                        f"turns={res.turns} commands={len(res.commands)} cost=${run_pkt_cost:.6f} "
                        f"citations={cited} thread_id={res.thread_id or 'none'} manifest={manifest_path.name} -->"
                    )
                    sc.write_private_file(out_path, f"{content_out}\n\n{trailer}\n")

            ws_manifest["meta"] = {
                "packet": pid,
                "packet_path": str(ppath),
                "status": status,
                "route": route,
                "model": model["id"],
                "effort": effort,
                "sandbox": sandbox,
                "resumed_from": resume_tid,
                "two_stage_schema": two_stage_schema,
                "stage1_output": str(stage1_path) if stage1_path else None,
                "turns": res.turns,
                "api_calls": res.api_calls,
                "peak_context_tokens": res.peak_context_tokens,
                "commands": res.commands,
                "cumulative_commands": cum_cmds,
                "thread_id": res.thread_id,
                "session_log": res.session_log or None,
                "stopped_reason": res.stopped_reason or None,
                "input_tokens": res.input_tokens,
                "cached_input_tokens": res.cached_input_tokens,
                "output_tokens": res.output_tokens,
                "reasoning_tokens": res.reasoning_tokens,
                "cost": stage1_cost,
                "stage2_cost": stage2_cost,
                "run_cost": run_pkt_cost,
                "cumulative_cost": cum_pkt_cost,
                "coverage_ok": coverage_ok,
                "coverage": coverage_info,
                "citations": cited,
                "seconds": res.seconds,
            }
            sc.write_private_file(manifest_path, json.dumps(ws_manifest, indent=1, ensure_ascii=False))

            if status != "ok":
                se.append_failure({
                    "time": now.isoformat(timespec="seconds"),
                    "cwd": str(workdir),
                    "profile": f"codex-batch:{canon_prof}:{pid}",
                    "route": route,
                    "model": model["id"],
                    "stage": "during codex-batch worker",
                    "status": status,
                    "stopped_reason": res.stopped_reason or None,
                    "thread_id": res.thread_id,
                    "session_log": res.session_log or None,
                    "commands": cum_cmds,
                    "coverage": coverage_info if coverage_info.get("checked") else None,
                    "cost": run_pkt_cost,
                    "timing": {"total_s": res.seconds},
                    "output": str(out_path if (content_out or not stage1_path) else stage1_path),
                })

            rec = {
                "packet": pid,
                "packet_path": str(ppath),
                "status": status,
                "thread_id": res.thread_id or resume_tid or "",
                "session_log": res.session_log or prev_rec.get("session_log"),
                "output": str(out_path),
                "commands": cum_cmds,
                "api_calls": res.api_calls,
                "peak_context_tokens": res.peak_context_tokens,
                "cost": cum_pkt_cost,
                "last_run_cost": run_pkt_cost,
                "coverage_ok": coverage_ok,
                "coverage": coverage_info,
                "seconds": res.seconds,
            }
            with lock:
                active_info.pop(pid, None)
                completed_cost[0] += run_pkt_cost
                if status == "ok":
                    done_count[0] += 1
                else:
                    fail_count[0] += 1
                state["packets"][pid] = rec
                _save_batch_state(state_path, state)
                _check_caps_locked()
            _emit_progress()
            return rec
        except Exception as exc:
            rec = {
                **prev_rec,
                "packet": pid,
                "packet_path": str(ppath),
                "status": f"worker_error: {exc}",
                "thread_id": resume_tid or prev_rec.get("thread_id") or "",
                "cost": round(prior_cost, 6),
                "coverage_ok": False,
            }
            with lock:
                active_info.pop(pid, None)
                fail_count[0] += 1
                state["packets"][pid] = rec
                try:
                    _save_batch_state(state_path, state)
                except OSError:
                    pass
            return rec

    pool = concurrent.futures.ThreadPoolExecutor(max_workers=parallel)
    try:
        futs = [pool.submit(_run_one, pid, ppath, rtid, prev_rec) for pid, ppath, rtid, prev_rec in worklist]
        for fut in concurrent.futures.as_completed(futs):
            fut.result()
    except BaseException:
        shared_stop.set()
        pool.shutdown(wait=True, cancel_futures=True)
        raise
    finally:
        pool.shutdown(wait=True, cancel_futures=False)
        progress_stop.set()
        prog_thread.join(timeout=2)
        if in_main:
            if prev_sigint is not None:
                signal.signal(signal.SIGINT, prev_sigint)
            if prev_sigterm is not None:
                signal.signal(signal.SIGTERM, prev_sigterm)

    current_ids = {pid for pid, _ in packet_entries}
    state["meta"]["finished_at"] = dt.datetime.now().isoformat(timespec="seconds")
    state["meta"]["last_run_spent_usd"] = round(completed_cost[0], 6)
    state["meta"]["total_spent_usd"] = round(
        sum(float((state["packets"].get(pid) or {}).get("cost") or 0.0) for pid in current_ids), 6
    )
    state["meta"]["stop_reason"] = batch_stop_reason[0] or None
    _save_batch_state(state_path, state)

    ok_total = sum(
        1
        for pid in current_ids
        if (state["packets"].get(pid) or {}).get("status") == "ok"
        and (state["packets"].get(pid) or {}).get("coverage_ok", True)
    )
    summary = {
        "out_dir": str(out_dir),
        "state_file": str(state_path),
        "packets_total": len(packet_entries),
        "packets_ok": ok_total,
        "packets_failed": len(packet_entries) - ok_total,
        "run_spent_usd": round(completed_cost[0], 6),
        "total_spent_usd": state["meta"]["total_spent_usd"],
        "stop_reason": batch_stop_reason[0] or None,
    }
    if not args.quiet:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"BATCH_STATE={state_path}", file=sys.stderr)

    if batch_stop_reason[0] == "signal":
        return 128 + batch_stop_sig[0]
    if batch_stop_reason[0] in ("total_cap", "daily_cap"):
        return se.EXIT_GATE
    if ok_total < len(packet_entries):
        return se.EXIT_API
    return se.EXIT_OK
