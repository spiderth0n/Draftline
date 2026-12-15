"""A small, safe Markdown subset renderer that emits XHTML-compatible markup.

Supports headings, paragraphs, emphasis, strong, inline code, links, ordered and
unordered (nested) lists, block quotes, fenced code and horizontal rules. Raw HTML in the
source is always escaped.
"""

from __future__ import annotations

import html
import re

_FENCE = re.compile(r"^(```|~~~)\s*([\w+-]*)\s*$")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+#+)?\s*$")
_HR = re.compile(r"^\s{0,3}((\*\s*){3,}|(-\s*){3,}|(_\s*){3,})$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$")
_SAFE_URL = re.compile(r"^(https?:|mailto:|#|/|\.{1,2}/|[\w./~-]+$)", re.I)


def slugify(text: str) -> str:
    s = re.sub(r"[^\w\s-]", "", text.lower()).strip()
    return re.sub(r"[\s_-]+", "-", s) or "section"


def _emphasis(t: str) -> str:
    t = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w])__(?=\S)(.+?)(?<=\S)__(?![\w])", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])", r"<em>\1</em>", t)
    t = re.sub(r"(?<![\w])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![\w])", r"<em>\1</em>", t)
    return t


def inline(text: str) -> str:
    tokens: list[str] = []

    def stash(markup: str) -> str:
        tokens.append(markup)
        return f"\x00{len(tokens) - 1}\x00"

    t = html.escape(text, quote=False)
    t = re.sub(r"`([^`]+)`", lambda m: stash(f"<code>{m.group(1)}</code>"), t)

    def link(m: re.Match[str]) -> str:
        url = html.unescape(m.group(2))
        if not _SAFE_URL.match(url):
            url = "#"
        href = html.escape(url, quote=True)
        return stash(f'<a href="{href}">{_emphasis(m.group(1))}</a>')

    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)
    t = _emphasis(t)
    while "\x00" in t:
        t = re.sub(r"\x00(\d+)\x00", lambda m: tokens[int(m.group(1))], t)
    return t


def _starts_block(line: str) -> bool:
    s = line.strip()
    if _FENCE.match(s) or _HEADING.match(s) or _HR.match(line) or s.startswith(">"):
        return True
    m = _ITEM.match(line)
    return bool(m and m.group(2) in "-*+")


def render(md: str, id_prefix: str = "", _seen: dict[str, int] | None = None) -> str:
    seen = _seen if _seen is not None else {}
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        fence = _FENCE.match(s)
        if fence:
            lang = fence.group(2)
            body: list[str] = []
            i += 1
            while i < len(lines) and lines[i].strip() != fence.group(1):
                body.append(lines[i])
                i += 1
            i += 1
            cls = f' class="language-{html.escape(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{html.escape(chr(10).join(body), quote=False)}</code></pre>")
            continue
        if _HR.match(line):
            out.append('<hr class="scene-break"/>')
            i += 1
            continue
        h = _HEADING.match(s)
        if h:
            level = len(h.group(1))
            base = id_prefix + slugify(h.group(2))
            n = seen.get(base, 0)
            seen[base] = n + 1
            hid = base if n == 0 else f"{base}-{n}"
            out.append(f'<h{level} id="{html.escape(hid)}">{inline(h.group(2))}</h{level}>')
            i += 1
            continue
        if s.startswith(">"):
            quote: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(re.sub(r"^\s*> ?", "", lines[i]))
                i += 1
            out.append("<blockquote>\n" + render("\n".join(quote), id_prefix, seen) + "\n</blockquote>")
            continue
        m = _ITEM.match(line)
        if m:
            i = _list(lines, i, out, id_prefix, seen)
            continue
        para: list[str] = []
        while i < len(lines) and lines[i].strip() and (not para or not _starts_block(lines[i])):
            para.append(lines[i])
            i += 1
        parts: list[str] = []
        for k, pl in enumerate(para):
            hard = pl.endswith("  ") or pl.endswith("\\")
            piece = inline(pl.strip().rstrip("\\").strip())
            parts.append(piece + ("<br/>" if hard and k < len(para) - 1 else ""))
        out.append("<p>" + "\n".join(parts) + "</p>")
    return "\n".join(out)


def _list(lines: list[str], i: int, out: list[str], prefix: str, seen: dict[str, int]) -> int:
    first = _ITEM.match(lines[i])
    assert first
    base = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    items: list[list[str]] = []
    while i < len(lines):
        line = lines[i]
        m = _ITEM.match(line)
        if m and len(m.group(1)) == base and m.group(2)[0].isdigit() == ordered:
            items.append([m.group(3)])
            i += 1
            continue
        if not line.strip():
            j = i
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and items:
                nxt = _ITEM.match(lines[j])
                indent = len(lines[j]) - len(lines[j].lstrip())
                if (nxt and len(nxt.group(1)) == base and nxt.group(2)[0].isdigit() == ordered) or (
                    indent > base
                ):
                    items[-1].extend([""] * (j - i))
                    i = j
                    continue
            break
        indent = len(line) - len(line.lstrip())
        if items and indent > base:
            items[-1].append(line[min(indent, base + 2) :])
            i += 1
            continue
        if items and not _starts_block(line):
            items[-1].append(line.strip())  # lazy continuation
            i += 1
            continue
        break
    tag = "ol" if ordered else "ul"
    rendered = []
    for it in items:
        body = render("\n".join(it), prefix, seen)
        if body.count("<p>") == 1 and body.startswith("<p>") and body.endswith("</p>"):
            body = body[3:-4]
        rendered.append(f"<li>{body}</li>")
    out.append(f"<{tag}>\n" + "\n".join(rendered) + f"\n</{tag}>")
    return i
