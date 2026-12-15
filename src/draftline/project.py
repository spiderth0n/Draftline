"""Loading a Draftline project (book.yaml / contract.yaml) from disk or from a git ref."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import miniyaml

MANIFESTS = (("book.yaml", "book"), ("contract.yaml", "contract"))
DEFAULT_DIRS = {"book": "chapters", "contract": "clauses"}
WORKTREE = "WORKTREE"


class DraftlineError(Exception):
    """A user-facing error (bad project, unknown section, bad git ref ...)."""


@dataclass
class Section:
    id: str
    path: str  # posix path relative to the project root
    title: str
    text: str


@dataclass
class Project:
    root: Path
    kind: str  # "book" or "contract"
    meta: dict[str, Any]
    sections: list[Section] = field(default_factory=list)
    ref: str = WORKTREE

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or self.root.name)

    @property
    def author(self) -> str:
        return str(self.meta.get("author") or "")

    @property
    def language(self) -> str:
        return str(self.meta.get("language") or "en")

    @property
    def disclaimer(self) -> str:
        return str(self.meta.get("disclaimer") or "")

    @property
    def numbering(self) -> bool:
        default = self.kind == "contract"
        return bool(self.meta.get("numbering", default))

    @property
    def variables(self) -> dict[str, str]:
        raw = self.meta.get("variables") or {}
        return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}

    def section(self, section_id: str) -> Section:
        for s in self.sections:
            if s.id == section_id:
                return s
        known = ", ".join(s.id for s in self.sections)
        raise DraftlineError(f"unknown section {section_id!r}; known sections: {known}")


class _FsSource:
    def __init__(self, root: Path):
        self.root = root

    def read(self, rel: str) -> str | None:
        p = self.root / rel
        if not p.is_file():
            return None
        return p.read_text(encoding="utf-8")

    def list_md(self, rel_dir: str) -> list[str]:
        d = self.root / rel_dir
        if not d.is_dir():
            return []
        return sorted(f"{rel_dir}/{p.name}" for p in d.glob("*.md"))


class _GitSource:
    def __init__(self, root: Path, ref: str):
        self.root = root
        self.ref = ref

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args], cwd=self.root, capture_output=True, text=True, encoding="utf-8"
        )

    def read(self, rel: str) -> str | None:
        r = self._git("show", f"{self.ref}:./{rel}")
        return r.stdout if r.returncode == 0 else None

    def list_md(self, rel_dir: str) -> list[str]:
        r = self._git("ls-tree", "-r", "--name-only", self.ref, "--", rel_dir)
        if r.returncode != 0:
            return []
        return sorted(p for p in r.stdout.splitlines() if p.endswith(".md"))


def check_ref(ref: str) -> str:
    if not ref or ref.startswith("-") or "\n" in ref or "\x00" in ref:
        raise DraftlineError(f"invalid ref {ref!r}")
    return ref


def _source(root: Path, ref: str | None, allow_dir: bool = True):
    if ref is None or ref == WORKTREE or ref == ".":
        return _FsSource(root)
    check_ref(ref)
    as_dir = Path(ref)
    if allow_dir and as_dir.is_dir():
        return _FsSource(as_dir.resolve())
    if not (root / ".git").exists():
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, text=True
        )
        if top.returncode != 0:
            raise DraftlineError(f"{ref!r} is not a directory and {root} is not in a git repository")
    ok = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
        cwd=root,
        capture_output=True,
        text=True,
    )
    if ok.returncode != 0:
        raise DraftlineError(f"unknown git ref {ref!r}")
    return _GitSource(root, ref)


def _first_heading(text: str, fallback: str) -> str:
    in_fence = False
    for line in text.splitlines():
        if line.strip().startswith(("```", "~~~")):
            in_fence = not in_fence
        if in_fence:
            continue
        m = re.match(r"^#{1,6}\s+(.+?)\s*$", line)
        if m:
            return m.group(1).strip()
    return fallback


def load_project(
    root: str | Path = ".", ref: str | None = None, allow_dir: bool = True
) -> Project:
    """Load a project from the working tree (default), a git ref/tag, or another directory."""
    root = Path(root).resolve()
    src = _source(root, ref, allow_dir)
    # A directory used as a "ref" carries its own manifest.
    base = src.root if isinstance(src, _FsSource) else root
    kind = None
    raw = None
    for name, k in MANIFESTS:
        raw = src.read(name)
        if raw is not None:
            kind = k
            break
    if kind is None or raw is None:
        where = f"ref {ref}" if ref and not isinstance(src, _FsSource) else str(base)
        raise DraftlineError(f"no book.yaml or contract.yaml found in {where}")
    try:
        meta = miniyaml.loads(raw) or {}
    except miniyaml.YamlError as e:
        raise DraftlineError(f"invalid {name}: {e}") from e
    if not isinstance(meta, dict):
        raise DraftlineError(f"{name} must contain a mapping")
    declared = meta.get("sections")
    if declared is None:
        paths = src.list_md(str(meta.get("sections_dir") or DEFAULT_DIRS[kind]))
    elif isinstance(declared, list):
        paths = [str(p) for p in declared]
    else:
        raise DraftlineError("'sections' must be a list of Markdown file paths")
    sections: list[Section] = []
    seen: set[str] = set()
    for rel in paths:
        if rel.startswith("/") or ".." in Path(rel).parts:
            raise DraftlineError(f"unsafe section path {rel!r}")
        text = src.read(rel)
        if text is None:
            raise DraftlineError(f"section file not found: {rel}")
        sid = Path(rel).stem
        if sid in seen:
            raise DraftlineError(f"duplicate section id {sid!r} ({rel})")
        seen.add(sid)
        sections.append(Section(id=sid, path=rel, title=_first_heading(text, sid), text=text))
    return Project(root=base, kind=kind, meta=meta, sections=sections, ref=ref or WORKTREE)


def list_refs(root: str | Path = ".") -> list[str]:
    """Tags (newest first) for the diff pickers; empty outside a git repo."""
    r = subprocess.run(
        ["git", "tag", "--sort=-creatordate"], cwd=root, capture_output=True, text=True
    )
    return r.stdout.split() if r.returncode == 0 else []
