"""Variables, automatic clause numbering and `{{clause:id}}` cross-references."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .project import Project, Section

_VAR = re.compile(r"\{\{\s*([A-Za-z_][\w.-]*)\s*\}\}")
_REF = re.compile(r"\{\{\s*clause:([\w.-]+)\s*\}\}")
_HEAD = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
MAX_DEPTH = 3


@dataclass
class Prepared:
    section: Section
    markdown: str  # variables substituted, headings numbered, references resolved
    number: str  # number of the section's first heading ("" if numbering is off)


def substitute_variables(text: str, variables: dict[str, str]) -> str:
    return _VAR.sub(lambda m: variables.get(m.group(1), m.group(0)), text)


def _iter_lines(text: str):
    fence = False
    for line in text.split("\n"):
        if line.strip().startswith(("```", "~~~")):
            fence = not fence
            yield line, False
        else:
            yield line, not fence


def prepare(project: Project) -> list[Prepared]:
    """Return render-ready Markdown for each section."""
    texts = [substitute_variables(s.text, project.variables) for s in project.sections]
    numbers: dict[str, str] = {}
    out_texts = texts
    if project.numbering:
        levels = [
            len(m.group(1))
            for t in texts
            for line, live in _iter_lines(t)
            if live and (m := _HEAD.match(line))
        ]
        lo = min(levels, default=1)
        counters = [0] * MAX_DEPTH
        out_texts = []
        for sec, text in zip(project.sections, texts, strict=True):
            lines = []
            for line, live in _iter_lines(text):
                m = _HEAD.match(line) if live else None
                depth = len(m.group(1)) - lo + 1 if m else 0
                if m and 1 <= depth <= MAX_DEPTH:
                    counters[depth - 1] += 1
                    for k in range(depth, MAX_DEPTH):
                        counters[k] = 0
                    label = ".".join(str(c) for c in counters[:depth])
                    numbers.setdefault(sec.id, label)
                    shown = label + "." if depth == 1 else label
                    line = f"{m.group(1)} {shown} {m.group(2)}"
                lines.append(line)
            out_texts.append("\n".join(lines))

    def resolve(m: re.Match[str]) -> str:
        return numbers.get(m.group(1), f"[unresolved clause: {m.group(1)}]")

    return [
        Prepared(sec, _REF.sub(resolve, text), numbers.get(sec.id, ""))
        for sec, text in zip(project.sections, out_texts, strict=True)
    ]


def problems(project: Project) -> list[str]:
    """Human-readable warnings: unresolved variables and clause references."""
    found: list[str] = []
    for p in prepare(project):
        for m in re.finditer(r"\[unresolved clause: ([\w.-]+)\]", p.markdown):
            found.append(f"{p.section.id}: reference to unknown section {m.group(1)!r}")
        for m in _VAR.finditer(substitute_variables(p.section.text, project.variables)):
            if not m.group(1).startswith("clause:"):
                found.append(f"{p.section.id}: variable {m.group(1)!r} is not defined")
    return found
