"""Templates for `draftline new`."""

from __future__ import annotations

from pathlib import Path

from .project import DraftlineError

BOOK_YAML = """# Draftline book manifest
type: book
title: "{title}"
author: "Your Name"
language: en
numbering: false
# Optional: list files explicitly to control order. Default: every *.md in chapters/, sorted.
# sections:
#   - chapters/01-first-chapter.md
"""

CHAPTER = """# Chapter One

It began, as these things do, with an ordinary morning.

Write your story here. Each chapter is one Markdown file; git tracks every change.
"""

CONTRACT_YAML = """# Draftline contract manifest
type: contract
title: "{title}"
language: en
numbering: true
disclaimer: "Example text only. This is not legal advice. Have a qualified lawyer review any agreement before you use it."
variables:
  party_a: "[Party A]"
  party_b: "[Party B]"
  effective_date: "[Effective Date]"
"""

CLAUSE_1 = """# Definitions

In this agreement, {{{{party_a}}}} and {{{{party_b}}}} are the parties, and the agreement starts on
{{{{effective_date}}}}.

## Confidential Information

Describe what counts as confidential. Refer to other clauses like this: see clause
{{{{clause:02-term}}}}.
"""

CLAUSE_2 = """# Term

State how long the agreement lasts and how it can end.
"""

PR_TEMPLATE = """## What changed

<!-- Which sections were touched, and why? -->

- [ ] `draftline build` passes
- [ ] Redline attached (`draftline diff <base> HEAD -o redline.html`)
"""


def create(kind: str, directory: str | Path, title: str | None = None) -> list[Path]:
    d = Path(directory)
    if d.exists() and any(d.iterdir()):
        raise DraftlineError(f"{d} already exists and is not empty")
    d.mkdir(parents=True, exist_ok=True)
    title = title or d.resolve().name.replace("-", " ").replace("_", " ").title()
    safe_title = title.replace('"', "'")
    files: dict[str, str] = {".github/pull_request_template.md": PR_TEMPLATE}
    if kind == "book":
        files["book.yaml"] = BOOK_YAML.format(title=safe_title)
        files["chapters/01-first-chapter.md"] = CHAPTER
    elif kind == "contract":
        files["contract.yaml"] = CONTRACT_YAML.format(title=safe_title)
        files["clauses/01-definitions.md"] = CLAUSE_1.replace("{{{{", "{{").replace("}}}}", "}}")
        files["clauses/02-term.md"] = CLAUSE_2
    else:
        raise DraftlineError("kind must be 'book' or 'contract'")
    files[".gitignore"] = "dist/\n"
    written = []
    for rel, content in files.items():
        p = d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        written.append(p)
    return written
