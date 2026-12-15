"""Readable redlines between two versions of a project (git refs, tags or directories)."""

from __future__ import annotations

import difflib
import html
import re
from dataclasses import dataclass, field

from .project import Project
from .stats import word_count

_TOKEN = re.compile(r"\s+|[^\W_]+|[^\w\s]|_")


@dataclass
class Change:
    kind: str  # "eq" | "ins" | "del" | "mod"
    html: str  # redline markup for the block
    text: str  # plain-text markup ([-del-]{+ins+})
    heading: bool = False


@dataclass
class SectionDiff:
    id: str
    title: str
    status: str  # added | removed | modified | unchanged
    changes: list[Change] = field(default_factory=list)
    added_words: int = 0
    removed_words: int = 0


@dataclass
class DiffResult:
    old_ref: str
    new_ref: str
    old_title: str
    new_title: str
    sections: list[SectionDiff]

    @property
    def changed(self) -> list[SectionDiff]:
        return [s for s in self.sections if s.status != "unchanged"]

    def summary(self) -> dict:
        return {
            "from": self.old_ref,
            "to": self.new_ref,
            "sections_changed": len(self.changed),
            "words_added": sum(s.added_words for s in self.sections),
            "words_removed": sum(s.removed_words for s in self.sections),
            "sections": [
                {
                    "id": s.id,
                    "title": s.title,
                    "status": s.status,
                    "words_added": s.added_words,
                    "words_removed": s.removed_words,
                }
                for s in self.sections
                if s.status != "unchanged"
            ],
        }


def _blocks(text: str) -> list[str]:
    """Split into paragraphs, headings and list items; whitespace inside a block is normalised."""
    blocks: list[str] = []
    cur: list[str] = []

    def flush() -> None:
        if cur:
            blocks.append(" ".join(cur))
            cur.clear()

    for line in text.replace("\r\n", "\n").split("\n"):
        s = line.strip()
        if not s:
            flush()
        elif re.match(r"^(#{1,6}\s|[-*+]\s|\d+[.)]\s)", s):
            flush()
            cur.append(s)
            if s.startswith("#"):
                flush()
        else:
            cur.append(s)
    flush()
    return blocks


def _is_heading(block: str) -> bool:
    return bool(re.match(r"^#{1,6}\s", block))


def _plain(block: str) -> str:
    return re.sub(r"^#{1,6}\s+", "", block) if _is_heading(block) else block


def _word_diff(old: str, new: str) -> tuple[str, str, int, int]:
    a, b = _TOKEN.findall(old), _TOKEN.findall(new)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    h: list[str] = []
    t: list[str] = []
    added = removed = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        old_s, new_s = "".join(a[i1:i2]), "".join(b[j1:j2])
        if tag == "equal":
            h.append(html.escape(old_s, quote=False))
            t.append(old_s)
            continue
        if old_s:
            h.append(f"<del>{html.escape(old_s, quote=False)}</del>")
            t.append(f"[-{old_s}-]")
            removed += sum(1 for x in a[i1:i2] if x.strip() and re.match(r"\w", x))
        if new_s:
            h.append(f"<ins>{html.escape(new_s, quote=False)}</ins>")
            t.append(f"{{+{new_s}+}}")
            added += sum(1 for x in b[j1:j2] if x.strip() and re.match(r"\w", x))
    return "".join(h), "".join(t), added, removed


def _block_changes(old: str, new: str) -> tuple[list[Change], int, int]:
    a, b = _blocks(old), _blocks(new)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    out: list[Change] = []
    added = removed = 0

    def whole(kind: str, block: str) -> None:
        nonlocal added, removed
        esc = html.escape(_plain(block), quote=False)
        n = word_count(block)
        if kind == "ins":
            out.append(Change("ins", f"<ins>{esc}</ins>", "{+" + _plain(block) + "+}", _is_heading(block)))
            added += n
        else:
            out.append(Change("del", f"<del>{esc}</del>", "[-" + _plain(block) + "-]", _is_heading(block)))
            removed += n

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for blk in a[i1:i2]:
                out.append(Change("eq", html.escape(_plain(blk), quote=False), _plain(blk), _is_heading(blk)))
        elif tag == "delete":
            for blk in a[i1:i2]:
                whole("del", blk)
        elif tag == "insert":
            for blk in b[j1:j2]:
                whole("ins", blk)
        else:
            olds, news = a[i1:i2], b[j1:j2]
            for k in range(max(len(olds), len(news))):
                if k < len(olds) and k < len(news):
                    h, t, ad, rm = _word_diff(_plain(olds[k]), _plain(news[k]))
                    out.append(Change("mod", h, t, _is_heading(news[k])))
                    added += ad
                    removed += rm
                elif k < len(olds):
                    whole("del", olds[k])
                else:
                    whole("ins", news[k])
    return out, added, removed


def diff_projects(old: Project, new: Project) -> DiffResult:
    old_by = {s.id: s for s in old.sections}
    new_by = {s.id: s for s in new.sections}
    order = [s.id for s in new.sections] + [s.id for s in old.sections if s.id not in new_by]
    results: list[SectionDiff] = []
    for sid in order:
        o, n = old_by.get(sid), new_by.get(sid)
        title = (n or o).title  # type: ignore[union-attr]
        if o is None and n is not None:
            ch, ad, rm = _block_changes("", n.text)
            results.append(SectionDiff(sid, title, "added", ch, ad, rm))
        elif n is None and o is not None:
            ch, ad, rm = _block_changes(o.text, "")
            results.append(SectionDiff(sid, title, "removed", ch, ad, rm))
        elif o is not None and n is not None:
            if o.text.strip() == n.text.strip():
                results.append(SectionDiff(sid, title, "unchanged"))
            else:
                ch, ad, rm = _block_changes(o.text, n.text)
                results.append(SectionDiff(sid, title, "modified", ch, ad, rm))
    return DiffResult(old.ref, new.ref, old.title, new.title, results)


def render_text(result: DiffResult) -> str:
    """Plain-text redline using git's word-diff markers: [-deleted-] {+inserted+}."""
    lines = [f"Redline {result.old_ref} -> {result.new_ref}", ""]
    if not result.changed:
        lines.append("No changes.")
    for s in result.changed:
        lines.append(f"== {s.title} [{s.id}] {s.status} (+{s.added_words} -{s.removed_words} words)")
        for c in s.changes:
            if c.kind == "eq":
                continue
            lines.append(("# " if c.heading else "") + c.text)
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_fragment(result: DiffResult) -> str:
    """Redline markup (no <html> wrapper) used by the HTML report and the PWA."""
    parts = []
    summ = result.summary()
    parts.append(
        '<div class="redline-summary">'
        f"<strong>{summ['sections_changed']}</strong> sections changed, "
        f'<ins>+{summ["words_added"]} words</ins>, <del>-{summ["words_removed"]} words</del>'
        "</div>"
    )
    if not result.changed:
        parts.append('<p class="muted">No differences between these versions.</p>')
    for s in result.changed:
        parts.append(
            f'<section class="rl-section rl-{s.status}">'
            f"<h3>{html.escape(s.title)} <span class=\"badge\">{s.status}</span> "
            f'<span class="muted">+{s.added_words} / -{s.removed_words}</span></h3>'
        )
        shown = 0
        for idx, c in enumerate(s.changes):
            near = any(
                s.changes[k].kind != "eq"
                for k in range(max(0, idx - 1), min(len(s.changes), idx + 2))
            )
            if c.kind == "eq" and not near:
                continue
            shown += 1
            tag = "h4" if c.heading else "p"
            parts.append(f'<{tag} class="rl-{c.kind}">{c.html}</{tag}>')
        parts.append("</section>")
    unchanged = [s for s in result.sections if s.status == "unchanged"]
    if unchanged:
        parts.append(
            '<p class="muted">Unchanged: ' + ", ".join(html.escape(s.title) for s in unchanged) + "</p>"
        )
    return "\n".join(parts)


REDLINE_CSS = """
.redline-summary{padding:.6rem .8rem;background:rgba(127,127,127,.12);border-radius:8px;margin:.5rem 0 1rem}
ins{background:#c9f2d0;color:#0b4a1a;text-decoration:none;border-radius:2px;padding:0 1px}
del{background:#ffd6d6;color:#7a1212;text-decoration:line-through;border-radius:2px;padding:0 1px}
.rl-section{border-left:4px solid #9aa;padding-left:.8rem;margin:1.2rem 0}
.rl-added{border-color:#2e9d4a}.rl-removed{border-color:#c33}.rl-modified{border-color:#d9a000}
.rl-eq{opacity:.75}
.badge{font-size:.7rem;text-transform:uppercase;letter-spacing:.05em;padding:.1rem .4rem;
border-radius:999px;background:rgba(127,127,127,.2);vertical-align:middle}
.muted{opacity:.65;font-size:.85rem}
"""


def render_html(result: DiffResult) -> str:
    title = f"Redline: {result.new_title}"
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"/>'
        '<meta name="viewport" content="width=device-width,initial-scale=1"/>'
        f"<title>{html.escape(title)}</title><style>"
        "body{font:16px/1.6 Georgia,serif;max-width:46rem;margin:0 auto;padding:1rem}"
        + REDLINE_CSS
        + "</style></head><body>"
        f"<h1>{html.escape(title)}</h1>"
        f'<p class="muted">{html.escape(result.old_ref)} &rarr; {html.escape(result.new_ref)} &middot; '
        "<ins>inserted</ins> <del>deleted</del></p>"
        + render_fragment(result)
        + "</body></html>\n"
    )
