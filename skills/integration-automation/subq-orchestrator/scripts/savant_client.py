"""SubQ Savant & SubQ Snap client for subq-orchestrator. Standard library only.

Supports OpenRouter (default) and direct OpenAI-compatible routes for SubQ Savant 1.5 (4M context reasoning)
plus SubQ Snap 1.3 (384K context structured decisions):
  - openrouter  https://openrouter.ai/api/v1     (OPENROUTER_API_KEY)                  — Savant 1.5 + Snap 1.3 (/decisions)
  - subq        https://api.subq.ai/v1           (SUBQ_API_KEY / SUBQUADRATIC_API_KEY) — Savant 1.5/1.4 + Snap 1.3 (/systemone)
  - baseten     https://inference.baseten.co/v1  (BASETEN_API_KEY)                     — Savant
  - anyrouter   https://anyrouter.dev/api/v1     (ANYROUTER_API_KEY)                   — Savant
"""
from __future__ import annotations

import http.client
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import context_pack as cp

USER_AGENT = "subq-orchestrator/0.3"
MODELS_MAX_AGE = 24 * 3600
RETRYABLE = {408, 429, 500, 502, 503, 504, 529}
_UNRECORDED_REASONING_RE = re.compile(r"\n*No reasoning for this answer was recorded\.\s*$")
SNAP_MAX_QUESTIONS = 256

PROVIDERS = {
    "openrouter": {
        "name": "OpenRouter",
        "base_url_env": "OPENROUTER_BASE_URL",
        "default_base_url": "https://openrouter.ai/api/v1",
        "key_envs": ("OPENROUTER_API_KEY",),
        "savant_default": "subquadratic/subq-savant-1.5",
        "snap_default": "subquadratic/subq-snap-1.3",
        "snap_endpoint": "/decisions",
        "served_prefixes": ("subquadratic/subq-savant", "subq-savant"),
        "supports_snap": True,
        "supports_pdf": True,
    },
    "subq": {
        "name": "SubQ",
        "base_url_env": "SUBQ_BASE_URL",
        "default_base_url": "https://api.subq.ai/v1",
        "key_envs": ("SUBQ_API_KEY", "SUBQUADRATIC_API_KEY"),
        "savant_default": "subq-savant-1.5",
        "snap_default": "subq-snap-latest",
        "snap_endpoint": "/systemone",
        "served_prefixes": ("subq-savant",),
        "supports_snap": True,
        "supports_pdf": True,
    },
    "baseten": {
        "name": "Baseten",
        "base_url_env": "BASETEN_BASE_URL",
        "default_base_url": "https://inference.baseten.co/v1",
        "key_envs": ("BASETEN_API_KEY",),
        "savant_default": "subq-savant",
        "snap_default": None,
        "snap_endpoint": None,
        "served_prefixes": ("subq-savant", "subquadratic/subq-savant"),
        "supports_snap": False,
        "supports_pdf": False,
    },
    "anyrouter": {
        "name": "AnyRouter",
        "base_url_env": "ANYROUTER_BASE_URL",
        "default_base_url": "https://anyrouter.dev/api/v1",
        "key_envs": ("ANYROUTER_API_KEY",),
        "savant_default": "subquadratic/subq-savant-1.5",
        "snap_default": None,
        "snap_endpoint": None,
        "served_prefixes": ("subq-savant", "subquadratic/subq-savant"),
        "supports_snap": False,
        "supports_pdf": False,
    },
}

MODEL_CATALOG = {
    "subquadratic/subq-savant-1.5": {
        "family": "savant",
        "routes": ("openrouter", "anyrouter"),
        "context_length": 4_194_304,
        "max_completion_tokens": 32_768,
        "price_in": 0.10 / 1e6,
        "price_cached": 0.01 / 1e6,
        "price_out": 0.50 / 1e6,
    },
    "subq-savant-1.5": {
        "family": "savant",
        "routes": ("subq",),
        "context_length": 4_194_304,
        "max_completion_tokens": 131_072,
        "price_in": 0.10 / 1e6,
        "price_cached": 0.01 / 1e6,
        "price_out": 0.50 / 1e6,
    },
    "subq-savant-1.4": {
        "family": "savant",
        "routes": ("subq",),
        "context_length": 4_194_304,
        "max_completion_tokens": 131_072,
        "price_in": 0.10 / 1e6,
        "price_cached": 0.01 / 1e6,
        "price_out": 0.50 / 1e6,
    },
    "subq-savant-latest": {
        "family": "savant",
        "routes": ("subq",),
        "context_length": 4_194_304,
        "max_completion_tokens": 131_072,
        "price_in": 0.10 / 1e6,
        "price_cached": 0.01 / 1e6,
        "price_out": 0.50 / 1e6,
    },
    "subq-savant": {
        "family": "savant",
        "routes": ("baseten",),
        "context_length": 4_194_304,
        "max_completion_tokens": 131_072,
        "price_in": 0.10 / 1e6,
        "price_cached": 0.01 / 1e6,
        "price_out": 0.50 / 1e6,
    },
    "subquadratic/subq-savant-1.4": {
        "family": "savant",
        "routes": ("anyrouter",),
        "context_length": 4_194_304,
        "max_completion_tokens": 131_072,
        "price_in": 0.10 / 1e6,
        "price_cached": 0.01 / 1e6,
        "price_out": 0.50 / 1e6,
    },
    "subquadratic/subq-snap-1.3": {
        "family": "snap",
        "routes": ("openrouter",),
        "context_length": 393_216,
        "max_completion_tokens": 0,
        "price_in": 0.04 / 1e6,
        "price_cached": 0.04 / 1e6,
        "price_out": 0.0,
    },
    "subq-snap-1.3": {
        "family": "snap",
        "routes": ("subq",),
        "context_length": 393_216,
        "max_completion_tokens": 0,
        "price_in": 0.04 / 1e6,
        "price_cached": 0.04 / 1e6,
        "price_out": 0.0,
    },
    "subq-snap-latest": {
        "family": "snap",
        "routes": ("subq",),
        "context_length": 393_216,
        "max_completion_tokens": 0,
        "price_in": 0.04 / 1e6,
        "price_cached": 0.04 / 1e6,
        "price_out": 0.0,
    },
    "subq-snap-1.2": {
        "family": "snap",
        "routes": ("subq",),
        "context_length": 393_216,
        "max_completion_tokens": 0,
        "price_in": 0.04 / 1e6,
        "price_cached": 0.04 / 1e6,
        "price_out": 0.0,
    },
    "subq-snap-1.1": {
        "family": "snap",
        "routes": ("subq",),
        "context_length": 393_216,
        "max_completion_tokens": 0,
        "price_in": 0.04 / 1e6,
        "price_cached": 0.04 / 1e6,
        "price_out": 0.0,
    },
    "subq-snap-preview": {
        "family": "snap",
        "routes": ("subq",),
        "context_length": 393_216,
        "max_completion_tokens": 0,
        "price_in": 0.04 / 1e6,
        "price_cached": 0.04 / 1e6,
        "price_out": 0.0,
    },
}

ALIASES = {
    "savant": "subquadratic/subq-savant-1.5",
    "savant-1.5": "subquadratic/subq-savant-1.5",
    "savant-latest": "subquadratic/subq-savant-1.5",
    "latest": "subquadratic/subq-savant-1.5",
    "savant-1.4": "subq-savant-1.4",
    "snap": "subquadratic/subq-snap-1.3",
    "snap-1.3": "subquadratic/subq-snap-1.3",
    "snap-latest": "subquadratic/subq-snap-1.3",
    "snap-1.2": "subq-snap-1.2",
    "snap-1.1": "subq-snap-1.1",
    "snap-preview": "subq-snap-preview",
}

EFFORT_MAP = {
    "minimal": "low",
    "low": "low",
    "medium": "high",
    "high": "high",
    "xhigh": "max",
    "max": "max",
}

OPENROUTER_EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")

REASONING_ALLOWANCE = {
    "minimal": 4_000,
    "low": 16_000,
    "medium": 24_000,
    "high": 48_000,
    "xhigh": 64_000,
    "max": 96_000,
}


class ClientError(Exception):
    def __init__(self, message: str, *, status: int | None = None, usage: bool = False):
        super().__init__(message)
        self.status = status
        self.usage = usage


@dataclass
class ChatResult:
    content: str = ""
    model: str = ""
    provider: str = ""
    finish_reason: str = ""
    usage: dict = field(default_factory=dict)
    generation_id: str = ""
    request_id: str = ""
    error: str = ""
    partial: bool = False
    timing: dict = field(default_factory=dict)


@dataclass
class SnapResult:
    model: str = ""
    answers: dict = field(default_factory=dict)
    usage: dict = field(default_factory=dict)
    request_id: str = ""
    seconds: float = 0.0


def data_dir() -> Path:
    d = Path(os.environ.get("SUBQ_ORCH_DATA_DIR", Path.home() / ".claude/data/subq-orchestrator"))
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def write_private_file(path: Path, content: str) -> None:
    """Atomically write `content` to `path` with 0o600 permissions (and 0o700 parent dir)."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    data = content.encode("utf-8")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)
            view = memoryview(data)
            written = 0
            while written < len(view):
                n = os.write(fd, view[written:])
                if n <= 0:
                    raise OSError("short write to private file")
                written += n
        finally:
            os.close(fd)
        os.replace(tmp, path)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def env_files() -> tuple[Path, ...]:
    override = os.environ.get("SUBQ_ORCH_ENV_FILES")
    if override is not None:
        return tuple(Path(p) for p in override.split(os.pathsep) if p)
    return (Path.home() / ".config/env/secrets.env", Path.home() / ".config/env/global.env")


def _parse_dotenv_value(raw_val: str) -> str:
    val = raw_val.strip()
    if not val:
        return ""
    if val[0] in ('"', "'"):
        q = val[0]
        out: list[str] = []
        i = 1
        while i < len(val):
            ch = val[i]
            if ch == "\\" and q == '"' and i + 1 < len(val):
                out.append(val[i + 1])
                i += 2
                continue
            if ch == q:
                return "".join(out)
            out.append(ch)
            i += 1
        return "".join(out)
    # Unquoted: strip inline ` # comment`
    val = re.sub(r"\s+#.*$", "", val).strip()
    return val


def _parse_env_file(path: Path) -> dict[str, str]:
    parsed: dict[str, str] = {}
    try:
        if not path.exists():
            return parsed
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return parsed
    for line in lines:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        s = re.sub(r"^export\s+", "", s)
        if "=" not in s:
            continue
        k, raw_v = s.split("=", 1)
        k = k.strip()
        if k:
            parsed[k] = _parse_dotenv_value(raw_v)
    return parsed


def _read_env_var(names: tuple[str, ...]) -> str:
    for name in names:
        val = os.environ.get(name, "").strip()
        if val:
            return val
    for ef in env_files():
        mapping = _parse_env_file(ef)
        for name in names:
            val = mapping.get(name, "").strip()
            if val:
                return val
    return ""


def _scrub_secrets(msg: str, api_key: str = "") -> str:
    cleaned = msg
    if api_key and len(api_key) >= 8:
        cleaned = cleaned.replace(api_key, "[REDACTED_KEY]")
    for _kind, pat in cp.SECRET_PATTERNS:
        cleaned = pat.sub("[REDACTED_SECRET]", cleaned)
    return cleaned


def base_url_for(route: str) -> str:
    p = PROVIDERS[route]
    url = os.environ.get(p["base_url_env"], p["default_base_url"]).strip().rstrip("/")
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" and host not in ("127.0.0.1", "localhost", "::1"):
        raise ClientError(f"refusing non-HTTPS base URL '{url}' for non-loopback host '{host}'", usage=True)
    return url


def available_routes() -> dict[str, bool]:
    return {r: bool(_read_env_var(meta["key_envs"])) for r, meta in PROVIDERS.items()}


def select_route(requested: str | None, priority: list[str] | None = None, *, need_snap: bool = False) -> str:
    order = priority or ["openrouter", "subq", "baseten", "anyrouter"]
    if requested:
        if requested not in PROVIDERS:
            raise ClientError(f"unknown provider '{requested}'; choose from: {', '.join(PROVIDERS)}", usage=True)
        if need_snap and not PROVIDERS[requested]["supports_snap"]:
            raise ClientError(
                f"SubQ Snap requires --via openrouter (OPENROUTER_API_KEY) or --via subq (SUBQ_API_KEY), not '{requested}'",
                usage=True,
            )
        return requested
    avail = available_routes()
    for r in order:
        if r in PROVIDERS and avail.get(r):
            if need_snap and not PROVIDERS[r]["supports_snap"]:
                continue
            return r
    return "openrouter"


def load_api_key(route: str) -> str:
    meta = PROVIDERS[route]
    key = _read_env_var(meta["key_envs"])
    if not key:
        names = " or ".join(meta["key_envs"])
        raise ClientError(f"{names} is not set in environment or ~/.config/env/secrets.env (for --via {route})")
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in key):
        raise ClientError(f"API key for {route} contains whitespace or control characters; check ~/.config/env/secrets.env")
    return key


def _overlay_cached_openrouter_spec(model_id: str, spec: dict) -> dict:
    """Overlay live pricing and max_completion_tokens from cached OpenRouter /models when fresh."""
    cache = data_dir() / "models-openrouter.json"
    if not cache.exists() or time.time() - cache.stat().st_mtime >= MODELS_MAX_AGE:
        return spec
    try:
        cached = json.loads(cache.read_text(encoding="utf-8"))
        if cached.get("base_url") != base_url_for("openrouter"):
            return spec
        records = cached.get("data") or []
    except (OSError, json.JSONDecodeError, ClientError):
        return spec
    for rec in records:
        if isinstance(rec, dict) and rec.get("id") == model_id:
            out = dict(spec)
            pricing = rec.get("pricing") or {}
            overlaid_in = False
            overlaid_cached = False
            for dst, src in (("price_in", "prompt"), ("price_cached", "input_cache_read"), ("price_out", "completion")):
                raw_p = pricing.get(src)
                if raw_p is not None:
                    try:
                        val = float(raw_p)
                        if math.isfinite(val) and val >= 0:
                            out[dst] = val
                            if dst == "price_in":
                                overlaid_in = True
                            elif dst == "price_cached":
                                overlaid_cached = True
                    except (TypeError, ValueError):
                        pass
            if overlaid_in and not overlaid_cached:
                out["price_cached"] = min(out["price_cached"], out["price_in"])
            ctx_len = rec.get("context_length")
            if isinstance(ctx_len, int) and ctx_len > 0:
                out["context_length"] = ctx_len
            max_comp = (rec.get("top_provider") or {}).get("max_completion_tokens")
            if isinstance(max_comp, int) and max_comp > 0:
                out["max_completion_tokens"] = max_comp
            return out
    return spec


def resolve_model(name: str | None, route: str, *, family: str = "savant") -> dict:
    if not name:
        model_id = PROVIDERS[route]["snap_default"] if family == "snap" else PROVIDERS[route]["savant_default"]
        if not model_id:
            raise ClientError(f"route '{route}' does not support family '{family}'", usage=True)
    else:
        low = name.strip().lower()
        model_id = ALIASES.get(low, name.strip())
        if family == "savant":
            if low in ("savant", "savant-latest", "latest"):
                model_id = "subq-savant-latest" if (route == "subq" and low != "savant") else PROVIDERS[route]["savant_default"]
            elif route == "openrouter":
                if model_id in ("subq-savant-1.5", "subq-savant-latest", "subq-savant"):
                    model_id = "subquadratic/subq-savant-1.5"
            elif route == "subq":
                if model_id in ("subquadratic/subq-savant-1.5", "subq-savant"):
                    model_id = "subq-savant-1.5"
                elif model_id == "subquadratic/subq-savant-1.4":
                    model_id = "subq-savant-1.4"
            elif route == "baseten" and model_id in (
                "subquadratic/subq-savant-1.5", "subq-savant-1.5", "subq-savant-1.4",
                "subq-savant-latest", "subquadratic/subq-savant-1.4",
            ):
                model_id = "subq-savant"
            elif route == "anyrouter":
                if model_id in ("subq-savant-1.5", "subq-savant-latest", "subq-savant"):
                    model_id = "subquadratic/subq-savant-1.5"
                elif model_id == "subq-savant-1.4":
                    model_id = "subquadratic/subq-savant-1.4"
        elif family == "snap":
            if low in ("snap", "snap-latest"):
                model_id = PROVIDERS[route]["snap_default"] or model_id
            elif route == "openrouter" and model_id in ("subq-snap-1.3", "subq-snap-latest"):
                model_id = "subquadratic/subq-snap-1.3"
            elif route == "subq" and model_id == "subquadratic/subq-snap-1.3":
                model_id = "subq-snap-1.3"

    spec = MODEL_CATALOG.get(model_id)
    if spec is None:
        raise ClientError(
            f"unknown model '{name}'; aliases: {', '.join(ALIASES)} (or full model IDs: {', '.join(MODEL_CATALOG)})",
            usage=True,
        )
    if spec["family"] != family:
        raise ClientError(
            f"model '{model_id}' belongs to '{spec['family']}', not '{family}' "
            f"(use `snap` subcommand for Snap models, `run` for Savant models)",
            usage=True,
        )
    if route not in spec["routes"]:
        allowed = ", ".join(spec["routes"])
        raise ClientError(
            f"model '{model_id}' is not served on route '{route}' (available on: {allowed}; "
            f"use '{PROVIDERS[route]['savant_default'] if family == 'savant' else PROVIDERS[route]['snap_default']}' on {route})",
            usage=True,
        )
    resolved = dict(spec)
    if route == "openrouter":
        resolved = _overlay_cached_openrouter_spec(model_id, resolved)
    return {"id": model_id, **resolved}


def served_family_ok(served: str, requested_id: str, route: str, *, family: str = "savant") -> bool:
    if not served:
        return True
    s = served.strip().lower()
    if s == requested_id.lower():
        return True
    if family == "snap":
        return s.startswith("subq-snap") or s.startswith("subquadratic/subq-snap")
    prefixes = PROVIDERS[route]["served_prefixes"]
    return any(s.startswith(pref) for pref in prefixes)


def check_effort(effort: str | None, *, route: str = "openrouter") -> str:
    if effort is None:
        return "high"
    low = effort.strip().lower()
    if low == "none":
        raise ClientError(
            "SubQ Savant always reasons before answering; 'none' is rejected by the API. "
            "Accepted efforts: minimal, low, medium, high, xhigh, max.",
            usage=True,
        )
    if low not in EFFORT_MAP:
        raise ClientError(
            f"unsupported reasoning effort '{effort}'; accepted: minimal, low, medium, high, xhigh, max",
            usage=True,
        )
    if route == "openrouter" and low in OPENROUTER_EFFORTS:
        return low
    return EFFORT_MAP[low]


def max_tokens_for(
    answer_tokens: int,
    canonical_effort: str,
    model: dict,
    reasoning_tokens: int | None = None,
    *,
    explicit_budget: bool = False,
) -> int:
    allowance = reasoning_tokens if reasoning_tokens is not None else REASONING_ALLOWANCE[canonical_effort]
    raw_total = answer_tokens + allowance
    # Enforce SubQ's >16,000 recommendation on default sizing, without overriding an explicit caller token cap.
    total = raw_total if (explicit_budget or reasoning_tokens is not None) else max(raw_total, 16_384)
    return min(max(total, 1), int(model["max_completion_tokens"]))


def compute_savant_cost(usage: dict, model: dict) -> float | None:
    if not usage:
        return None
    raw_cost = usage.get("cost")
    if raw_cost is not None:
        try:
            c = float(raw_cost)
            if math.isfinite(c) and c >= 0:
                return c
        except (TypeError, ValueError):
            pass
    if "prompt_tokens" not in usage:
        return None
    prompt = max(int(usage.get("prompt_tokens") or 0), 0)
    cached = max(int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0), 0)
    uncached = max(prompt - cached, 0)
    completion = max(int(usage.get("completion_tokens") or 0), 0)
    return uncached * model["price_in"] + cached * model["price_cached"] + completion * model["price_out"]


def compute_snap_cost(usage: dict, model: dict) -> float | None:
    if not usage:
        return None
    raw_cost = usage.get("cost")
    if raw_cost is not None:
        try:
            c = float(raw_cost)
            if math.isfinite(c) and c >= 0:
                return c
        except (TypeError, ValueError):
            pass
    if "input_tokens" not in usage:
        return None
    inp = max(int(usage.get("input_tokens") or 0), 0)
    return inp * model["price_in"]


def build_savant_body(
    model_id: str,
    messages: list[dict],
    *,
    effort: str,
    max_tokens: int,
    schema: dict | None = None,
    route: str = "openrouter",
    has_pdf: bool = False,
) -> dict:
    body: dict = {
        "model": model_id,
        "messages": messages,
        "max_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if route == "openrouter":
        body["reasoning"] = {"effort": effort}
        body["provider"] = {"data_collection": "deny"}
        if has_pdf:
            # Pin native PDF handling so OpenRouter never silently routes PDFs through a paid OCR engine.
            body["plugins"] = [{"id": "file-parser", "pdf": {"engine": "native"}}]
    else:
        body["reasoning_effort"] = effort
    if schema is not None:
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "answer", "strict": True, "schema": schema},
        }
    return body


def _error_message(raw: bytes, api_key: str = "") -> str:
    try:
        parsed = json.loads(raw)
        err = parsed.get("error") if isinstance(parsed, dict) else parsed
        if isinstance(err, dict):
            msg = str(err.get("message") or err)
        else:
            msg = str(err or raw[:300].decode("utf-8", "replace"))
    except (json.JSONDecodeError, AttributeError, UnicodeDecodeError):
        msg = raw[:300].decode("utf-8", "replace")
    return _scrub_secrets(msg, api_key)


def _retry_delay(backoff: float, attempt: int, headers) -> float:
    delay = backoff * attempt
    if headers is not None:
        ra = headers.get("Retry-After")
        if ra:
            try:
                delay = max(delay, min(float(ra), 60.0))
            except ValueError:
                pass
    return delay


def fetch_models(route: str, *, force: bool = False) -> list[dict]:
    cache = data_dir() / f"models-{route}.json"
    url = base_url_for(route)
    if not force and cache.exists() and time.time() - cache.stat().st_mtime < MODELS_MAX_AGE:
        try:
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if cached.get("base_url") == url:
                return cached["data"]
        except (OSError, json.JSONDecodeError, KeyError):
            pass
    headers = {"User-Agent": USER_AGENT}
    key = _read_env_var(PROVIDERS[route]["key_envs"])
    if key and all(33 <= ord(ch) <= 126 for ch in key):
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(f"{url}/models", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8")).get("data", [])
    except urllib.error.HTTPError as e:
        with e:
            msg = _error_message(e.read(), key)
        raise ClientError(f"HTTP {e.code} fetching /models from {route}: {msg}", status=e.code) from e
    except (urllib.error.URLError, http.client.HTTPException, json.JSONDecodeError, UnicodeDecodeError, TimeoutError, OSError) as e:
        raise ClientError(f"could not fetch /models from {route}: {_scrub_secrets(str(e), key)}") from e

    write_private_file(cache, json.dumps({"base_url": url, "data": data}))
    return data


def chat(
    body: dict,
    api_key: str,
    *,
    route: str = "openrouter",
    timeout: float = 900,
    retries: int = 2,
    on_text=None,
) -> ChatResult:
    """POST /chat/completions and stream SSE chunks. Never retries once stream headers arrive."""
    url = f"{base_url_for(route)}/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    if route == "openrouter":
        headers["X-Title"] = "subq-orchestrator"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    backoff = float(os.environ.get("SUBQ_ORCH_BACKOFF", "2"))
    attempt = 0
    started = time.monotonic()
    while True:
        try:
            resp = urllib.request.urlopen(req, timeout=timeout)
            break
        except urllib.error.HTTPError as e:
            with e:
                message = _error_message(e.read(), api_key)
                hdrs = e.headers
            if e.code in RETRYABLE and attempt < retries:
                attempt += 1
                time.sleep(_retry_delay(backoff, attempt, hdrs))
                continue
            raise ClientError(f"HTTP {e.code}: {message}", status=e.code) from e
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, ConnectionError, OSError) as e:
            if attempt < retries:
                attempt += 1
                time.sleep(backoff * attempt)
                continue
            raise ClientError(f"connection failed: {_scrub_secrets(str(e), api_key)}") from e

    result = ChatResult(provider=PROVIDERS[route]["name"])
    result.request_id = resp.headers.get("x-request-id") or ""
    ctype = (resp.headers.get("Content-Type") or "").lower()
    parts: list[str] = []
    non_sse_lines: list[str] = []
    t = result.timing
    t.update(
        attempts=attempt + 1,
        headers_s=round(time.monotonic() - started, 2),
        first_line_s=None,
        first_text_s=None,
        last_line_s=None,
        keepalives=0,
        data_chunks=0,
        bytes=0,
        done=False,
        exception="",
        first_reasoning_s=None,
        last_reasoning_s=None,
        reasoning_signature_s=None,
        reasoning_chunks=0,
        longest_gap_s=0.0,
        unrecorded_reasoning_notice=False,
    )
    previous = None
    try:
        with resp:
            if "application/json" in ctype and "event-stream" not in ctype:
                raw_body = resp.read()
                t["bytes"] = len(raw_body)
                result.error = f"unexpected non-SSE JSON response: {_error_message(raw_body, api_key)}"
                result.partial = True
            else:
                for raw in resp:
                    elapsed = round(time.monotonic() - started, 2)
                    t["bytes"] += len(raw)
                    line = raw.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    if t["first_line_s"] is None:
                        t["first_line_s"] = elapsed
                    t["last_line_s"] = elapsed
                    if line.startswith(":"):
                        t["keepalives"] += 1
                        continue
                    if not line.startswith("data:"):
                        non_sse_lines.append(line)
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        t["done"] = True
                        break
                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError as e:
                        result.error = result.error or f"corrupted SSE JSON chunk: {e}"
                        result.partial = True
                        break
                    t["data_chunks"] += 1
                    t["longest_gap_s"] = max(t["longest_gap_s"], round(elapsed - (previous or t["headers_s"]), 2))
                    previous = elapsed
                    if chunk.get("error"):
                        err = chunk["error"]
                        msg = str(err.get("message") if isinstance(err, dict) else err)
                        result.error = _scrub_secrets(msg, api_key)
                        result.partial = True
                    result.generation_id = chunk.get("id") or result.generation_id
                    result.model = chunk.get("model") or result.model
                    result.provider = chunk.get("provider") or result.provider
                    if chunk.get("usage"):
                        result.usage = chunk["usage"]
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        # SubQ Savant redacts chain-of-thought by streaming `{"reasoning": null}` chunks
                        # (~2.5 reasoning tokens/chunk) and one `rt1.0...` signature string on first answer token.
                        # Guard `reasoning is None` with `not delta.get("content")` so normalized OpenRouter content
                        # deltas carrying `"reasoning": null` are not miscounted as reasoning ticks.
                        has_reasoning_tick = (
                            bool(delta.get("reasoning"))
                            or (
                                "reasoning" in delta
                                and delta["reasoning"] is None
                                and not delta.get("content")
                                and not choice.get("finish_reason")
                            )
                            or bool(delta.get("reasoning_content"))
                            or bool(delta.get("reasoning_details"))
                        )
                        if has_reasoning_tick:
                            if t["first_reasoning_s"] is None:
                                t["first_reasoning_s"] = elapsed
                            t["last_reasoning_s"] = elapsed
                            t["reasoning_chunks"] += 1
                            if isinstance(delta.get("reasoning"), str) and delta["reasoning"]:
                                t["reasoning_signature_s"] = elapsed
                        text = delta.get("content")
                        if text:
                            if t["first_text_s"] is None:
                                t["first_text_s"] = elapsed
                            parts.append(text)
                            if on_text:
                                on_text(text)
                        if choice.get("finish_reason"):
                            result.finish_reason = choice["finish_reason"]
    except (OSError, ValueError, http.client.HTTPException) as e:
        result.error = result.error or f"stream broke: {_scrub_secrets(str(e), api_key)}"
        result.partial = True
        t["exception"] = type(e).__name__

    t["total_s"] = round(time.monotonic() - started, 2)
    joined = "".join(parts)
    if _UNRECORDED_REASONING_RE.search(joined):
        t["unrecorded_reasoning_notice"] = True
        joined = _UNRECORDED_REASONING_RE.sub("", joined)
    result.content = joined

    if non_sse_lines and t["data_chunks"] == 0 and not result.error:
        result.error = _error_message("\n".join(non_sse_lines).encode("utf-8"), api_key)
        result.partial = True
    elif not t["done"] and not result.error:
        result.error = "stream ended before [DONE]"
        result.partial = True
    elif not result.finish_reason and not result.error:
        result.error = "stream ended without a finish reason"
        result.partial = True
    return result


def snap(
    model_id: str,
    state: str | dict | list,
    questions: dict,
    api_key: str,
    *,
    route: str = "openrouter",
    timeout: float = 120,
    retries: int = 2,
) -> SnapResult:
    """POST /decisions (OpenRouter) or /systemone (SubQ) for SubQ Snap structured probabilistic decisions (1-256 questions)."""
    if not (1 <= len(questions) <= SNAP_MAX_QUESTIONS):
        raise ClientError(
            f"SubQ Snap accepts 1 to {SNAP_MAX_QUESTIONS} questions per request (got {len(questions)})",
            usage=True,
        )
    endpoint = PROVIDERS[route].get("snap_endpoint")
    if not endpoint:
        raise ClientError(f"route '{route}' does not support SubQ Snap decisions", usage=True)
    url = f"{base_url_for(route)}{endpoint}"
    body: dict = {"model": model_id, "state": state, "questions": questions}
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    if route == "openrouter":
        body["provider"] = {"data_collection": "deny"}
        headers["X-Title"] = "subq-orchestrator"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    backoff = float(os.environ.get("SUBQ_ORCH_BACKOFF", "2"))
    attempt = 0
    started = time.monotonic()
    while True:
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_bytes = resp.read()
                data = json.loads(raw_bytes.decode("utf-8"))
                if not isinstance(data, dict):
                    raise ClientError(f"Snap API returned unexpected non-object JSON: {type(data).__name__}")
                if data.get("error"):
                    raise ClientError(f"Snap API error: {_error_message(raw_bytes, api_key)}")
                return SnapResult(
                    model=str(data.get("model") or model_id),
                    answers=data.get("answers") or {},
                    usage=data.get("usage") or {},
                    request_id=resp.headers.get("x-request-id") or str(data.get("id") or ""),
                    seconds=round(time.monotonic() - started, 2),
                )
        except urllib.error.HTTPError as e:
            with e:
                message = _error_message(e.read(), api_key)
                hdrs = e.headers
            if e.code in RETRYABLE and attempt < retries:
                attempt += 1
                time.sleep(_retry_delay(backoff, attempt, hdrs))
                continue
            raise ClientError(f"HTTP {e.code}: {message}", status=e.code) from e
        except (urllib.error.URLError, http.client.HTTPException, json.JSONDecodeError, UnicodeDecodeError, TimeoutError, ConnectionError, OSError) as e:
            if attempt < retries:
                attempt += 1
                time.sleep(backoff * attempt)
                continue
            raise ClientError(f"connection failed: {_scrub_secrets(str(e), api_key)}") from e
