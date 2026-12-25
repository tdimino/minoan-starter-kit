"""Context packing for subq-orchestrator. Standard library only; knows files and nothing about the network.

Built for SubQ Savant's 4M-token sparse-attention window and SubQ Snap's 384K decision window:
- Gathers files, directories, and globs (honouring .gitignore inside git repos, confining symlinks to their root).
- Orders files deterministically (conventions/docs first, then alphabetical by path) so SubQ's automatic
  prefix cache ($0.01/1M cached vs $0.10/1M uncached) hits at 99%+ across consecutive calls.
- Numbers every line (`12| text`) consistently and records SHA-256 hashes in a manifest for citation checks.
- Scans outgoing text, briefs, sessions, schemas, attachments, and paths for secrets and denied email addresses.
"""
from __future__ import annotations

import base64
import glob
import hashlib
import html
import importlib.util
import json
import math
import os
import re
import subprocess
import zlib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MAX_FILE_MB = 8.0
ALWAYS_SKIP_DIRS = {".git", ".subdaimon-output", ".subq"}
SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".subdaimon-output",
    ".beans", ".next", ".turbo", "dist", "build", "coverage", ".subq",
}
EGRESS_HOOK = Path.home() / ".claude/hooks/block-email-egress.py"

FORBIDDEN_NAME = re.compile(
    r"(^|/)"
    r"("
    r"\.env(\..+)?|[^/]*\.env|\.envrc|\.git-credentials|\.pgpass|"
    r"secrets\.[^/]+|auth\.json|credentials\.json|credentials|"
    r"id_(rsa|dsa|ecdsa|ed25519)(?:_[^./]+)?|"
    r"[^/]*\.(pem|p12|pfx|key)|"
    r"\.netrc|\.npmrc|\.pypirc"
    r")$",
    re.IGNORECASE,
)

SECRET_PATTERNS = [
    ("OpenRouter key", re.compile(r"sk-or-v1-[A-Za-z0-9_-]{20,}")),
    ("Anthropic key", re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")),
    ("API key (sk-)", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}")),
    ("SubQ key", re.compile(r"\b(?:subq|sqk)_[A-Za-z0-9_-]{20,}", re.I)),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("assigned secret", re.compile(
        r"\b[A-Za-z0-9_]*(API_KEY|SECRET|TOKEN|PASSWORD)\b\s*[=:]\s*['\"]?[A-Za-z0-9_\-/+]{16,}", re.I)),
]

IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

TOKENS_PER_IMAGE = 1300
TOKENS_PER_PDF_PAGE = 1100
BYTES_PER_TOKEN = {"prose": 2.9, "code": 2.5, "dense": 1.95, "mixed": 2.0}

DOC_PRIORITY_NAMES = {"claude.md", "agents.md", "gemini.md", "architecture.md", "readme.md"}


class ForbiddenFileError(PermissionError):
    """Raised when a caller explicitly names a credentials or secret file."""

    def __init__(self, shown_path: str):
        super().__init__(f"{shown_path} looks like a credentials file and is never sent")
        self.shown_path = shown_path


@dataclass
class PackedFile:
    path: str
    abs: Path
    text: str
    sha256: str
    bytes: int
    lines: int


@dataclass
class Finding:
    path: str
    line: int
    kind: str


def split_lines(text: str) -> list[str]:
    """Split purely on LF/CRLF/CR so form-feeds (\\x0c) and Unicode separators never shift line numbers."""
    if not text:
        return []
    norm = text.replace("\r\n", "\n").replace("\r", "\n")
    if norm.endswith("\n"):
        norm = norm[:-1]
    return norm.split("\n")


def _display(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(p.resolve())


def is_forbidden_path(*candidates: str | Path) -> bool:
    for c in candidates:
        s = str(c).replace(os.sep, "/")
        if s.lower().endswith(".pub"):
            continue
        if FORBIDDEN_NAME.search(s):
            return True
    return False


def _clean_git_env() -> dict[str, str]:
    env = dict(os.environ)
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY"):
        env.pop(k, None)
    return env


def _files_under(d: Path) -> list[Path]:
    """Files of a directory, honouring .gitignore when inside a git repository and skipping symlinked dirs."""
    try:
        out = subprocess.run(
            ["git", "-C", str(d), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
            timeout=60,
            env=_clean_git_env(),
        )
        if out.returncode == 0:
            entries = [d / name for name in out.stdout.decode("utf-8", "replace").split("\0") if name]
            if entries:
                return sorted(entries)
    except (OSError, subprocess.SubprocessError):
        pass
    found: list[Path] = []
    for root, dirs, names in os.walk(d, followlinks=False):
        root_p = Path(root)
        dirs[:] = sorted(
            x for x in dirs
            if x not in SKIP_DIRS and not x.startswith(".") and not (root_p / x).is_symlink()
        )
        found.extend(root_p / n for n in sorted(names))
    return found


def _cache_sort_key(f: PackedFile) -> tuple[int, str]:
    base = Path(f.path).name.lower()
    depth = f.path.count("/")
    if depth == 0 and base in DOC_PRIORITY_NAMES:
        return (0, f.path)
    if base in DOC_PRIORITY_NAMES:
        return (1, f.path)
    return (2, f.path)


def _size_desc_sort_key(f: PackedFile) -> tuple[int, int, str]:
    """Place docs first, then largest static corpora ahead of small frequently-edited files for prefix caching."""
    base = Path(f.path).name.lower()
    depth = f.path.count("/")
    if depth == 0 and base in DOC_PRIORITY_NAMES:
        return (0, -f.bytes, f.path)
    if base in DOC_PRIORITY_NAMES:
        return (1, -f.bytes, f.path)
    return (2, -f.bytes, f.path)


def _glob_root(pattern: str) -> Path:
    parts = Path(pattern).parts
    prefix: list[str] = []
    for part in parts:
        if glob.has_magic(part):
            break
        prefix.append(part)
    base = Path(*prefix) if prefix else Path(".")
    return base.resolve()


def collect(
    paths: list[str],
    *,
    allow_large: bool = False,
    max_file_mb: float = DEFAULT_MAX_FILE_MB,
    order: str = "path",
) -> tuple[list[PackedFile], list[tuple[str, str]]]:
    """Paths, directories and globs -> (files to pack, [(path, why left out)])."""
    if order not in ("path", "size-desc"):
        raise ValueError(f"unsupported pack order '{order}'; expected 'path' or 'size-desc'")
    if not math.isfinite(max_file_mb) or max_file_mb <= 0:
        raise ValueError("--max-file-mb must be a positive finite number")
    max_bytes = int(max_file_mb * 1024 * 1024)

    candidates: list[tuple[Path, Path | None, bool]] = []
    for raw in paths:
        if glob.has_magic(raw):
            root_real = _glob_root(raw)
            matches = [Path(m) for m in sorted(glob.glob(raw, recursive=True))]
            if not matches:
                raise FileNotFoundError(f"glob matched no files: {raw}")
            for p in matches:
                if p.is_dir():
                    if not p.is_symlink():
                        for child in _files_under(p):
                            candidates.append((child, root_real, False))
                else:
                    candidates.append((p, root_real, False))
        else:
            p = Path(raw)
            if not p.exists() and not p.is_symlink():
                raise FileNotFoundError(f"no such file or directory: {raw}")
            if p.is_dir():
                root_real = p.resolve()
                for child in _files_under(p):
                    candidates.append((child, root_real, False))
            else:
                candidates.append((p, None, True))

    files: list[PackedFile] = []
    skipped: list[tuple[str, str]] = []
    seen: set[Path] = set()

    for p, root_real, was_explicit in candidates:
        shown_raw = str(p)
        if is_forbidden_path(shown_raw):
            if was_explicit:
                raise ForbiddenFileError(shown_raw)
            skipped.append((shown_raw, "credentials file"))
            continue

        try:
            real = p.resolve(strict=True)
        except OSError:
            if was_explicit:
                raise FileNotFoundError(f"broken or inaccessible path: {p}")
            skipped.append((shown_raw, "broken symlink or inaccessible"))
            continue

        if root_real is not None and not real.is_relative_to(root_real):
            skipped.append((_display(p), "symlink outside context root"))
            continue

        if real in seen or not real.is_file():
            continue
        seen.add(real)
        shown = _display(real)

        # Always forbid .git / .subdaimon-output / .subq even if explicitly requested.
        rel_to_cwd_parts = Path(shown).parts if not Path(shown).is_absolute() else real.parts
        if any(part in ALWAYS_SKIP_DIRS for part in rel_to_cwd_parts):
            if was_explicit:
                raise ForbiddenFileError(shown)
            skipped.append((shown, "protected internal directory"))
            continue

        if not was_explicit and root_real is not None:
            rel_under_root = real.relative_to(root_real).parts[:-1]
            if any(part in SKIP_DIRS for part in rel_under_root):
                skipped.append((shown, "inside a skipped folder"))
                continue

        if is_forbidden_path(shown_raw, shown, real):
            if was_explicit:
                raise ForbiddenFileError(shown)
            skipped.append((shown, "credentials file"))
            continue

        suffix = real.suffix.lower()
        if suffix in IMAGE_TYPES or suffix == ".pdf":
            if was_explicit:
                raise ValueError(f"{shown} is a binary media/PDF file; pass it via --attach instead of --context")
            skipped.append((shown, "media/PDF (use --attach)"))
            continue

        size = real.stat().st_size
        if size > max_bytes and not allow_large:
            skipped.append((shown, f"{size:,} bytes, over the {max_file_mb:g} MB limit (--allow-large or --max-file-mb)"))
            continue
        data = real.read_bytes()
        if b"\0" in data[:8192]:
            skipped.append((shown, "binary"))
            continue
        text = data.decode("utf-8", "replace")
        lines_list = split_lines(text)
        files.append(PackedFile(shown, real, text, hashlib.sha256(data).hexdigest(), size, len(lines_list)))

    files.sort(key=_size_desc_sort_key if order == "size-desc" else _cache_sort_key)
    return files, skipped


def render(files: list[PackedFile], *, numbered: bool = True) -> str:
    """Render packed files with XML boundaries and optional 1-based line numbers."""
    if not files:
        return ""
    out = [f'<context_pack files="{len(files)}">']
    for f in files:
        safe_path = html.escape(f.path, quote=True)
        out.append(f'<file path="{safe_path}" lines="{f.lines}">')
        if numbered:
            out.extend(f"{n}| {line}" for n, line in enumerate(split_lines(f.text), 1))
        else:
            out.append("\n".join(split_lines(f.text)))
        out.append("</file>")
    out.append("</context_pack>")
    return "\n".join(out)


def manifest(files: list[PackedFile], *, extra_meta: dict | None = None) -> dict:
    doc = {
        "cwd": str(Path.cwd()),
        "files": [
            {"path": f.path, "abs": str(f.abs), "sha256": f.sha256, "bytes": f.bytes, "lines": f.lines}
            for f in files
        ],
    }
    if extra_meta:
        doc["meta"] = extra_meta
    return doc


def deny_addresses(extra: list[str] | None = None) -> list[str]:
    """Addresses that may not leave this machine: egress hook list, git user.email, and config extras."""
    found: set[str] = {a.lower() for a in (extra or []) if a}
    try:
        if EGRESS_HOOK.exists():
            spec = importlib.util.spec_from_file_location("block_email_egress", EGRESS_HOOK)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                found.update(a.lower() for a in getattr(module, "ADDRESSES", ()))
    except Exception:
        pass
    for scope in (["--global"], []):
        try:
            out = subprocess.run(
                ["git", "config", *scope, "--get", "user.email"],
                capture_output=True,
                text=True,
                timeout=10,
                env=_clean_git_env(),
            )
            if out.returncode == 0 and "@" in out.stdout:
                found.add(out.stdout.strip().lower())
        except (OSError, subprocess.SubprocessError):
            pass
    return sorted(found)


def normalize_exempt(allow_args: list[str] | None) -> set[str]:
    """Normalize `--allow` file paths while forbidding synthetic `<...>` labels."""
    out: set[str] = set()
    for raw in allow_args or []:
        clean = raw.strip()
        if not clean or clean.startswith("<"):
            continue
        out.add(clean)
        try:
            p = Path(clean)
            out.add(_display(p))
            if p.exists():
                out.add(_display(p.resolve()))
        except OSError:
            pass
    return out


def scan(texts: list[tuple[str, str]], addresses: list[str], *, exempt: set[str] | None = None) -> list[Finding]:
    """Secrets and denied addresses in outgoing text. `exempt` skips secret regexes on real files only (never addresses)."""
    safe_exempt = {x for x in (exempt or set()) if not x.startswith("<")}
    needles = [a for a in addresses] + [a.replace("@", "%40") for a in addresses]
    findings: list[Finding] = []
    for label, text in texts:
        for n, line in enumerate(split_lines(text), 1):
            low = line.lower()
            if any(needle in low for needle in needles):
                findings.append(Finding(label, n, "denied email address"))
            if label in safe_exempt:
                continue
            for kind, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    findings.append(Finding(label, n, kind))
                    break
    return findings


def redact(text: str, addresses: list[str]) -> str:
    for a in addresses:
        for needle in (a, a.replace("@", "%40")):
            text = re.sub(re.escape(needle), "[email]", text, flags=re.I)
    return text


def _inflate_pdf_streams(data: bytes, max_streams: int = 200) -> list[bytes]:
    inflated: list[bytes] = []
    for idx, m in enumerate(re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, flags=re.S)):
        if idx >= max_streams:
            break
        chunk = m.group(1)
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                inflated.append(zlib.decompress(chunk, wbits, 4 * 1024 * 1024))
                break
            except zlib.error:
                continue
    return inflated


def text_for_scan(data: bytes) -> str:
    """Extract readable UTF-8, UTF-16LE, and Flate-compressed PDF stream text so attachments undergo egress checks."""
    parts = [data.decode("utf-8", "replace")]
    if b"\x00" in data:
        try:
            parts.append(data.decode("utf-16-le", "ignore"))
        except Exception:
            pass
    if data.startswith(b"%PDF"):
        for dec in _inflate_pdf_streams(data):
            parts.append(dec.decode("utf-8", "replace"))
    return "\n".join(parts)


def _estimate_pdf_pages(data: bytes) -> int:
    direct = len(re.findall(rb"/Type\s*/Page(?![s\w])", data))
    counts = [int(c) for c in re.findall(rb"/Count\s+(\d+)", data) if int(c) < 50_000]
    inflated_pages = sum(len(re.findall(rb"/Type\s*/Page(?![s\w])", dec)) for dec in _inflate_pdf_streams(data))
    return max([direct, inflated_pages, *(counts or [0]), 1])


def _ratios() -> dict[str, float]:
    ratios = dict(BYTES_PER_TOKEN)
    cal_dir = Path(os.environ.get("SUBQ_ORCH_DATA_DIR", Path.home() / ".claude/data/subq-orchestrator"))
    try:
        ratios.update(json.loads((cal_dir / "calibration.json").read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        pass
    return ratios


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    data = text.encode("utf-8")
    non_ascii = sum(1 for b in data if b > 127)
    if non_ascii / len(data) > 0.05:
        kind = "mixed"
    else:
        wordy = sum(1 for ch in text if ch.isalpha() or ch == " ")
        share = wordy / len(text)
        kind = "prose" if share >= 0.80 else "code" if share >= 0.62 else "dense"
    return math.ceil(len(data) / _ratios()[kind])


def estimate_message_tokens(msg: dict) -> int:
    """Estimate tokens of an OpenAI message without miscounting base64 images/PDFs as multi-million-token prose."""
    content = msg.get("content")
    if isinstance(content, str):
        return estimate_tokens(content)
    if isinstance(content, list):
        total = 0
        for part in content:
            if not isinstance(part, dict):
                continue
            ptype = part.get("type")
            if ptype == "text":
                total += estimate_tokens(str(part.get("text") or ""))
            elif ptype == "image_url":
                total += TOKENS_PER_IMAGE
            elif ptype == "file":
                fdata = str((part.get("file") or {}).get("file_data") or "")
                if "," in fdata:
                    try:
                        raw = base64.b64decode(fdata.split(",", 1)[1])
                        total += _estimate_pdf_pages(raw) * TOKENS_PER_PDF_PAGE
                        continue
                    except Exception:
                        pass
                total += TOKENS_PER_PDF_PAGE
        return total
    return 0


@dataclass
class AttachmentItem:
    part: dict
    tokens: int
    kind: str
    shown: str
    scan_text: str


def attachment(
    path: str,
    *,
    allow_pdf: bool = True,
    allow_large: bool = False,
    max_file_mb: float = DEFAULT_MAX_FILE_MB,
) -> AttachmentItem:
    """Local image or PDF -> AttachmentItem (with size guard, compressed-PDF page count, and scan_text)."""
    p = Path(path)
    if is_forbidden_path(path):
        raise ForbiddenFileError(path)
    if not p.is_file():
        raise FileNotFoundError(f"no such attachment: {path}")
    real = p.resolve()
    shown = _display(real)
    if is_forbidden_path(path, shown, real):
        raise ForbiddenFileError(shown)

    max_bytes = int(max_file_mb * 1024 * 1024)
    size = real.stat().st_size
    if size > max_bytes and not allow_large:
        raise ValueError(
            f"{shown}: attachment is {size:,} bytes, over the {max_file_mb:g} MB limit (--allow-large or --max-file-mb)"
        )

    data = real.read_bytes()
    scan_str = text_for_scan(data)
    encoded = base64.b64encode(data).decode("ascii")
    suffix = real.suffix.lower()
    if suffix in IMAGE_TYPES:
        part = {"type": "image_url", "image_url": {"url": f"data:{IMAGE_TYPES[suffix]};base64,{encoded}"}}
        return AttachmentItem(part, TOKENS_PER_IMAGE, "image", shown, scan_str)
    if suffix == ".pdf" and allow_pdf:
        pages = _estimate_pdf_pages(data)
        part = {"type": "file", "file": {"filename": real.name, "file_data": f"data:application/pdf;base64,{encoded}"}}
        return AttachmentItem(part, pages * TOKENS_PER_PDF_PAGE, "pdf", shown, scan_str)
    allowed = "images and PDFs" if allow_pdf else "images (PDF attachments require --via openrouter or --via subq)"
    raise ValueError(f"{p.name}: only {allowed} can be attached on this route")
