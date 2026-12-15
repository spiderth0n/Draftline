"""Shared project operations used by the web server and the MCP server."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from . import diff as diffmod
from . import markdown
from .build import build_all
from .numbering import prepare
from .project import WORKTREE, DraftlineError, Project, list_refs, load_project
from .stats import stats, word_count

MAX_SECTION_BYTES = 2_000_000


def project_info(root: Path) -> dict[str, Any]:
    p = load_project(root)
    st = {s["id"]: s for s in stats(p)["sections"]}
    nums = {x.section.id: x.number for x in prepare(p)}
    return {
        "title": p.title,
        "author": p.author,
        "kind": p.kind,
        "language": p.language,
        "disclaimer": p.disclaimer,
        "numbering": p.numbering,
        "refs": [WORKTREE, "HEAD", *list_refs(root)],
        "sections": [
            {
                "id": s.id,
                "title": s.title,
                "number": nums.get(s.id, ""),
                "words": st[s.id]["words"],
            }
            for s in p.sections
        ],
    }


def list_sections(root: Path) -> list[dict[str, Any]]:
    return project_info(root)["sections"]


def get_section(root: Path, section_id: str, with_html: bool = False) -> dict[str, Any]:
    p = load_project(root)
    s = p.section(section_id)
    prepared = next(x for x in prepare(p) if x.section.id == section_id)
    out: dict[str, Any] = {
        "id": s.id,
        "title": s.title,
        "path": s.path,
        "number": prepared.number,
        "words": word_count(s.text),
        "markdown": s.text,
    }
    if with_html:
        out["html"] = markdown.render(prepared.markdown, id_prefix=s.id + "-")
    return out


def update_section(root: Path, section_id: str, content: str) -> dict[str, Any]:
    p = load_project(root)
    s = p.section(section_id)
    if not isinstance(content, str):
        raise DraftlineError("content must be a string")
    if len(content.encode("utf-8")) > MAX_SECTION_BYTES:
        raise DraftlineError("content is too large")
    target = (p.root / s.path).resolve()
    if p.root.resolve() not in target.parents:
        raise DraftlineError("section path escapes the project")
    previous = word_count(s.text)
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".draftline-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return {"id": s.id, "path": s.path, "words": word_count(content), "previous_words": previous}


def latest_ref(root: Path) -> str:
    refs = list_refs(root)
    return refs[0] if refs else "HEAD"


def compute_diff(root: Path, old: str | None, new: str | None, allow_dir: bool) -> diffmod.DiffResult:
    old = old or latest_ref(root)
    new = new or WORKTREE
    a = load_project(root, old, allow_dir=allow_dir)
    b = load_project(root, new, allow_dir=allow_dir)
    return diffmod.diff_projects(a, b)


def stats_for(root: Path) -> dict[str, Any]:
    return stats(load_project(root))


def build_into(root: Path, formats: list[str], out: str) -> dict[str, Any]:
    """Build inside the project directory only (used by network-facing callers)."""
    p: Project = load_project(root)
    out_dir = (p.root / out).resolve()
    if out_dir != p.root.resolve() and p.root.resolve() not in out_dir.parents:
        raise DraftlineError("output directory must be inside the project")
    result = build_all(p, out_dir, formats)
    result["files"] = {k: str(Path(v).relative_to(p.root.resolve())) for k, v in result["files"].items()}
    return result
