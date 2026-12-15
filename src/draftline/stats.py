"""Word counts and reading time."""

from __future__ import annotations

import math
import re
from typing import Any

from .project import Project

WORDS_PER_MINUTE = 238
_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")


def plain_text(md: str) -> str:
    md = re.sub(r"^(```|~~~).*$", " ", md, flags=re.M)
    md = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", md)
    md = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+]|\d+[.)])\s+", " ", md, flags=re.M)
    md = re.sub(r"^\s*([-*_]\s*){3,}$", " ", md, flags=re.M)
    return re.sub(r"[`*_~]", " ", md)


def word_count(md: str) -> int:
    return len(_WORD.findall(plain_text(md)))


def stats(project: Project) -> dict[str, Any]:
    secs = []
    total = 0
    chars = 0
    for s in project.sections:
        w = word_count(s.text)
        total += w
        chars += len(s.text)
        secs.append(
            {
                "id": s.id,
                "title": s.title,
                "words": w,
                "reading_minutes": max(1, math.ceil(w / WORDS_PER_MINUTE)) if w else 0,
            }
        )
    headings = sum(
        1 for s in project.sections for ln in s.text.splitlines() if re.match(r"^#{1,6}\s", ln)
    )
    return {
        "title": project.title,
        "kind": project.kind,
        "ref": project.ref,
        "sections": secs,
        "section_count": len(secs),
        "total_words": total,
        "characters": chars,
        "reading_minutes": math.ceil(total / WORDS_PER_MINUTE) if total else 0,
        "average_words_per_section": round(total / len(secs)) if secs else 0,
        "headings": headings,
    }


def format_stats(st: dict[str, Any]) -> str:
    width = max([len(s["id"]) for s in st["sections"]] + [7])
    lines = [f"{st['title']} ({st['kind']}, {st['ref']})", ""]
    lines.append(f"{'section'.ljust(width)}  {'words':>7}  {'min':>4}")
    for s in st["sections"]:
        lines.append(f"{s['id'].ljust(width)}  {s['words']:>7}  {s['reading_minutes']:>4}")
    lines.append(f"{'TOTAL'.ljust(width)}  {st['total_words']:>7}  {st['reading_minutes']:>4}")
    lines.append("")
    lines.append(
        f"{st['section_count']} sections, {st['characters']} characters, "
        f"avg {st['average_words_per_section']} words per section"
    )
    return "\n".join(lines)
