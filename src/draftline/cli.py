"""Command line interface: draftline new | build | diff | stats | serve | mcp."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, api, scaffold
from . import diff as diffmod
from .build import FORMATS, build_all
from .project import DraftlineError, load_project
from .stats import format_stats, stats


def _add_project(p: argparse.ArgumentParser) -> None:
    p.add_argument("-p", "--project", default=".", help="project directory (default: .)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="draftline", description="Git-based collaborative writing for books and legal drafts."
    )
    ap.add_argument("--version", action="version", version="draftline " + __version__)
    sub = ap.add_subparsers(dest="command", required=True)

    n = sub.add_parser("new", help="scaffold a new book or contract project")
    n.add_argument("kind", choices=["book", "contract"])
    n.add_argument("directory")
    n.add_argument("--title")

    b = sub.add_parser("build", help="build HTML, EPUB and (if available) PDF")
    _add_project(b)
    b.add_argument("-f", "--formats", default=",".join(FORMATS), help="comma list of html,epub,pdf")
    b.add_argument("-o", "--out", default="dist", help="output directory (default: dist)")

    d = sub.add_parser("diff", help="redline between two versions (git refs/tags or directories)")
    _add_project(d)
    d.add_argument("old", nargs="?", help="older version (default: latest tag, else HEAD)")
    d.add_argument("new", nargs="?", help="newer version (default: WORKTREE)")
    d.add_argument("-o", "--out", default="dist/redline.html", help="HTML output path")
    d.add_argument("--text", action="store_true", help="print a plain-text redline instead")

    s = sub.add_parser("stats", help="word counts and reading time")
    _add_project(s)
    s.add_argument("--ref", help="git ref or tag to measure instead of the working tree")
    s.add_argument("--json", action="store_true")

    sv = sub.add_parser("serve", help="serve the PWA reader/reviewer")
    _add_project(sv)
    sv.add_argument("--host", default="127.0.0.1")
    sv.add_argument("--port", type=int, default=8080)

    m = sub.add_parser("mcp", help="run the MCP server on stdio")
    _add_project(m)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except DraftlineError as e:
        print(f"draftline: error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def _run(args: argparse.Namespace) -> int:
    cmd = args.command
    if cmd == "new":
        files = scaffold.create(args.kind, args.directory, args.title)
        print(f"Created {args.kind} project in {args.directory}:")
        for f in files:
            print("  " + str(f))
        return 0
    if cmd == "build":
        project = load_project(args.project)
        fmts = [f.strip() for f in args.formats.split(",") if f.strip()]
        res = build_all(project, args.out, fmts)
        for fmt, path in res["files"].items():
            print(f"built {fmt}: {path}")
        for fmt, why in res["skipped"].items():
            print(f"skipped {fmt}: {why}")
        for w in res["warnings"]:
            print(f"warning: {w}", file=sys.stderr)
        print(f"{project.title}: {res['total_words']} words")
        return 0
    if cmd == "diff":
        result = api.compute_diff(Path(args.project).resolve(), args.old, args.new, allow_dir=True)
        if args.text:
            print(diffmod.render_text(result), end="")
            return 0
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(diffmod.render_html(result), encoding="utf-8")
        s = result.summary()
        print(
            f"redline {s['from']} -> {s['to']}: {s['sections_changed']} sections changed, "
            f"+{s['words_added']} / -{s['words_removed']} words"
        )
        print(f"wrote {out}")
        return 0
    if cmd == "stats":
        st = stats(load_project(args.project, args.ref))
        print(json.dumps(st, indent=2) if args.json else format_stats(st))
        return 0
    if cmd == "serve":
        from .web import serve

        serve(Path(args.project).resolve(), args.host, args.port)
        return 0
    if cmd == "mcp":
        from .mcp_server import run

        run(Path(args.project).resolve())
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
