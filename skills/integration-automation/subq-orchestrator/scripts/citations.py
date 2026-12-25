"""Check an answer's quoted citations against the packed files. Standard library only.

Personas that cite write:
    [path/to/file.md:L12-L14] "the words exactly as they stand in the file"

Verdicts:
  verified     - exact normalized match within cited span (+/- 1 line slack)
  misplaced    - exact match elsewhere in the same file
  not_found    - words do not appear in the file (or unescaped interior quotes truncated the quote)
  unknown_file - cited path was not in the context pack (even by unique path suffix)
  out_of_range - start/end line numbers exceed the file's length
  file_changed - file SHA-256 changed since the run's manifest was recorded
  located      - [path:L12] citation without quotation marks (valid range, not counted in verified/total)
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import context_pack as cp

LINE_SLACK = 1

FENCED_CODE_RE = re.compile(r"(`{3,4})[^\n]*\n.*?\1", re.DOTALL)

# Matches `[path:L12]` or `` `[path:L12-L15]` `` followed on the SAME line by optional quote(s),
# including chained ellipsis segments `"part A" ... "part B"` or backtick quotes.
_DQ_SEG = r'"(?:\\.|[^"\n])+"'
_CQ_SEG = r"“[^”\n]+”"
_BQ_SEG = r"`[^`\n]+`"
CITATION = re.compile(
    r"`?\[(?P<path>[^\[\]\n]+?):L(?P<start>\d+)(?:[ \t]*[-–—][ \t]*L?(?P<end>\d+))?\]`?"
    r"(?:[ \t]*:?[ \t]*(?P<qraw>"
    rf"(?:{_DQ_SEG}(?:[ \t]*(?:\.\.\.|…)[ \t]*{_DQ_SEG})*)|{_CQ_SEG}|{_BQ_SEG}"
    r")(?P<tail>[^\s,.;:!?)\]\-—]*))?"
)
_SEGMENT_EXTRACT_RE = re.compile(rf'"((?:\\.|[^"\n])+)"|“([^”\n]+)”|`([^`\n]+)`')
ELLIPSIS = re.compile(r"\s*(?:\.\.\.|…|\[\.\.\.\]|\[…\])\s*")


@dataclass
class Check:
    path: str
    start: int
    end: int
    quote: str | None
    verdict: str


def normalise(text: str) -> str:
    """NFC, straight quotes, collapsed whitespace."""
    text = unicodedata.normalize("NFC", text)
    text = text.translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x00A0: " "})
    return re.sub(r"\s+", " ", text).strip()


def _unescape_code_quote(quote: str) -> str:
    r"""Single-pass unescape of `\"`, `\\`, and Markdown table `\|` inside quoted source snippets."""
    return re.sub(r'\\(["\\|])', r"\1", quote)


def _contains(haystack: str, quote: str) -> bool:
    position = 0
    for piece in (p for p in ELLIPSIS.split(quote) if p.strip()):
        found = haystack.find(piece.strip(), position)
        if found < 0:
            return False
        position = found + len(piece.strip())
    return True


def _resolve_path(cited: str, files: dict[str, dict]) -> str | None:
    if cited in files:
        return cited
    norm = cited
    while norm.startswith("./"):
        norm = norm[2:]
    if norm in files:
        return norm
    # Match exact absolute path recorded in manifest entries (e.g. Codex citing `/abs/repo/src/app.py`).
    for key, entry in files.items():
        if entry.get("abs") == cited or entry.get("abs") == norm:
            return key
    # Never resolve parent-traversal paths (`..`) by suffix.
    if ".." in Path(norm).parts:
        return None
    suffix = "/" + norm
    matches = [k for k in files if k.endswith(suffix)]
    if len(matches) == 1:
        return matches[0]
    return None


def _extract_quote_text(qraw: str | None) -> str | None:
    if not qraw:
        return None
    segs = [ next(g for g in m.groups() if g is not None) for m in _SEGMENT_EXTRACT_RE.finditer(qraw) ]
    if not segs:
        return None
    return " ... ".join(segs)


def check_answer(
    answer: str,
    manifest: dict,
    *,
    packed_files: list[cp.PackedFile] | None = None,
) -> list[Check]:
    files = {f["path"]: f for f in manifest.get("files", [])}
    in_memory = {f.path: f.text for f in (packed_files or [])}
    cache: dict[str, list[str] | None] = {}

    def lines_of(path: str) -> list[str] | None:
        if path not in cache:
            if path in in_memory:
                cache[path] = cp.split_lines(in_memory[path])
            else:
                entry = files[path]
                try:
                    data = Path(entry["abs"]).read_bytes()
                except OSError:
                    cache[path] = None
                else:
                    same = hashlib.sha256(data).hexdigest() == entry["sha256"]
                    cache[path] = cp.split_lines(data.decode("utf-8", "replace")) if same else None
        return cache[path]

    # Exclude fenced code blocks (`builder` / code examples) so literal `[path:L12]` patterns in code are not judged as prose citations.
    prose = FENCED_CODE_RE.sub("", answer)
    checks: list[Check] = []

    for m in CITATION.finditer(prose):
        raw_path = m["path"].strip().strip("`")
        start = int(m["start"])
        end = int(m["end"] or start)
        qraw = m["qraw"]
        tail = m["tail"] or ""
        quote = _extract_quote_text(qraw)

        resolved = _resolve_path(raw_path, files)
        if resolved is None:
            checks.append(Check(raw_path, start, end, quote, "unknown_file"))
            continue
        lines = lines_of(resolved)
        if lines is None:
            checks.append(Check(resolved, start, end, quote or "", "file_changed"))
            continue
        if start < 1 or end < start or start > len(lines) or end > len(lines):
            checks.append(Check(resolved, start, end, quote, "out_of_range"))
            continue
        if quote is None:
            checks.append(Check(resolved, start, end, None, "located"))
            continue
        # If an unescaped interior quote prematurely closed `"..."`, `tail` carries trailing identifier/quote text.
        if tail:
            checks.append(Check(resolved, start, end, f"{quote}{tail}", "not_found"))
            continue

        candidates = [normalise(quote)]
        unescaped = normalise(_unescape_code_quote(quote))
        if unescaped not in candidates:
            candidates.append(unescaped)

        span = normalise("\n".join(lines[max(start - 1 - LINE_SLACK, 0) : end + LINE_SLACK]))
        whole = normalise("\n".join(lines))
        if any(_contains(span, w) for w in candidates):
            verdict = "verified"
        elif any(_contains(whole, w) for w in candidates):
            verdict = "misplaced"
        else:
            verdict = "not_found"
        checks.append(Check(resolved, start, end, quote, verdict))
    return checks


def summarise(checks: list[Check]) -> tuple[str, list[str]]:
    """Return ('verified/total', list of formatted problem descriptions)."""
    quoted = [
        c for c in checks
        if c.quote is not None or c.verdict in ("unknown_file", "out_of_range", "file_changed")
    ]
    good = sum(1 for c in quoted if c.verdict == "verified")
    problems: list[str] = []
    for c in checks:
        if c.verdict in ("verified", "located"):
            continue
        span = f"L{c.start}" if c.end == c.start else f"L{c.start}-L{c.end}"
        words = f' "{c.quote[:70]}"' if c.quote else ""
        problems.append(f"{c.verdict:<13} [{c.path}:{span}]{words}")
    return f"{good}/{len(quoted)}", problems


def manifest_for(output: Path) -> dict:
    return json.loads(output.with_suffix(".manifest.json").read_text(encoding="utf-8"))
