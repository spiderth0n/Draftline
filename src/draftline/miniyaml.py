"""A tiny YAML-subset reader so Draftline has zero runtime dependencies.

Supported: nested mappings, block lists (including lists of mappings), flow lists
(`[a, b]`), quoted and plain scalars, booleans, null, numbers and `#` comments.
Not supported: anchors, multi-line block scalars (`|` / `>`), flow mappings.
"""

from __future__ import annotations

import json
import re
from typing import Any


class YamlError(ValueError):
    """Raised for YAML that is outside the supported subset."""


_KEY = re.compile(r"""^("[^"]*"|'[^']*'|[^:#"'\[\s][^:#]*?)\s*:(?:\s+(.*))?$""")
_INT = re.compile(r"^[-+]?\d+$")
_FLOAT = re.compile(r"^[-+]?(\d+\.\d*|\.\d+)([eE][-+]?\d+)?$")


def _strip_comment(line: str) -> str:
    quote: str | None = None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'" and (not line[:i].strip() or line[:i].rstrip()[-1] in ":-[,"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
    return line


def _split_flow(inner: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    for ch in inner:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if "".join(buf).strip():
        parts.append("".join(buf))
    return parts


def _scalar(s: str) -> Any:
    s = s.strip()
    if s == "":
        return None
    if s[0] == '"':
        try:
            return json.loads(s)
        except json.JSONDecodeError:
            return s.strip('"')
    if s[0] == "'":
        return s[1:-1].replace("''", "'") if s.endswith("'") and len(s) > 1 else s
    if s[0] == "[":
        if not s.endswith("]"):
            raise YamlError("unterminated flow list: " + s)
        return [_scalar(p) for p in _split_flow(s[1:-1])]
    if s[0] in "|>" and len(s) <= 2:
        raise YamlError("block scalars (| and >) are not supported; use a quoted string")
    if s[0] in "{&*!":
        raise YamlError("unsupported YAML syntax: " + s)
    low = s.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~"):
        return None
    if _INT.match(s):
        return int(s)
    if _FLOAT.match(s):
        return float(s)
    return s


def _unkey(k: str) -> str:
    if len(k) >= 2 and k[0] == k[-1] and k[0] in "\"'":
        return k[1:-1]
    return k


def _is_item(text: str) -> bool:
    return text == "-" or text.startswith("- ")


def _block(lines: list[list], i: int, indent: int) -> tuple[Any, int]:
    if _is_item(lines[i][1]):
        return _list(lines, i, indent)
    return _map(lines, i, indent)


def _map(lines: list[list], i: int, indent: int) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while i < len(lines) and lines[i][0] == indent and not _is_item(lines[i][1]):
        _, text, n = lines[i]
        m = _KEY.match(text)
        if not m:
            raise YamlError(f"line {n}: expected 'key: value', got {text!r}")
        key = _unkey(m.group(1))
        rest = (m.group(2) or "").strip()
        i += 1
        value: Any
        if rest == "":
            if i < len(lines) and lines[i][0] > indent:
                value, i = _block(lines, i, lines[i][0])
            elif i < len(lines) and lines[i][0] == indent and _is_item(lines[i][1]):
                value, i = _list(lines, i, indent)
            else:
                value = None
        else:
            value = _scalar(rest)
        result[key] = value
    return result, i


def _list(lines: list[list], i: int, indent: int) -> tuple[list[Any], int]:
    items: list[Any] = []
    while i < len(lines) and lines[i][0] == indent and _is_item(lines[i][1]):
        rest = lines[i][1][1:].strip()
        value: Any
        if rest == "":
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                value, i = _block(lines, i, lines[i][0])
            else:
                value = None
        elif _KEY.match(rest):
            lines[i][0] = indent + 2
            lines[i][1] = rest
            value, i = _map(lines, i, indent + 2)
        else:
            value = _scalar(rest)
            i += 1
        items.append(value)
    return items, i


def loads(text: str) -> Any:
    """Parse a YAML-subset document into dicts, lists and scalars."""
    lines: list[list] = []
    for n, raw in enumerate(text.splitlines(), 1):
        stripped = _strip_comment(raw).rstrip()
        if not stripped.strip() or stripped.strip() == "---":
            continue
        lead = stripped[: len(stripped) - len(stripped.lstrip())]
        if "\t" in lead:
            raise YamlError(f"line {n}: tabs are not allowed for indentation")
        lines.append([len(lead), stripped.strip(), n])
    if not lines:
        return {}
    value, i = _block(lines, 0, lines[0][0])
    if i != len(lines):
        raise YamlError(f"line {lines[i][2]}: unexpected indentation")
    return value
