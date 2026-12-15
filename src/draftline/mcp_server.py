"""MCP server (stdio, newline-delimited JSON-RPC 2.0) exposing Draftline's core actions."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, TextIO

from . import __version__, api
from . import diff as diffmod
from .project import DraftlineError

PROTOCOL_VERSION = "2024-11-05"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "list_sections",
        "description": "List the chapters or clauses of the project in order, with title, number and word count.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_section",
        "description": "Read one chapter or clause as Markdown (optionally also rendered HTML).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Section id from list_sections."},
                "html": {"type": "boolean", "description": "Also return rendered HTML.", "default": False},
            },
            "required": ["id"],
        },
    },
    {
        "name": "update_section",
        "description": "Replace the Markdown of a chapter or clause. The change is written to the working tree; commit it with git.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Section id from list_sections."},
                "content": {"type": "string", "description": "The full new Markdown for the section."},
            },
            "required": ["id", "content"],
        },
    },
    {
        "name": "diff_versions",
        "description": "Redline between two versions (git tags/refs or WORKTREE). Returns a summary and a plain-text redline marked [-deleted-] {+inserted+}.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "from": {"type": "string", "description": "Older ref or tag. Default: latest tag, else HEAD."},
                "to": {"type": "string", "description": "Newer ref or tag. Default: WORKTREE.", "default": "WORKTREE"},
                "write_html": {
                    "type": "boolean",
                    "description": "Also write an HTML redline into the project's dist/ folder.",
                    "default": False,
                },
            },
        },
    },
    {
        "name": "build",
        "description": "Build the project to HTML, EPUB and PDF (PDF is skipped if no engine is installed). Output stays inside the project directory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "formats": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["html", "epub", "pdf"]},
                    "description": "Formats to build. Default: all.",
                },
                "out": {"type": "string", "description": "Output directory inside the project.", "default": "dist"},
            },
        },
    },
    {
        "name": "stats",
        "description": "Word counts per section, total words, characters and estimated reading time.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def call_tool(root: Path, name: str, args: dict[str, Any]) -> Any:
    if name == "list_sections":
        return api.list_sections(root)
    if name == "get_section":
        return api.get_section(root, _req(args, "id"), bool(args.get("html", False)))
    if name == "update_section":
        return api.update_section(root, _req(args, "id"), _req(args, "content"))
    if name == "diff_versions":
        result = api.compute_diff(root, args.get("from"), args.get("to"), allow_dir=False)
        out: dict[str, Any] = {
            "summary": result.summary(),
            "redline": diffmod.render_text(result),
        }
        if args.get("write_html"):
            dest = (root / "dist" / "redline.html")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(diffmod.render_html(result), encoding="utf-8")
            out["html_path"] = "dist/redline.html"
        return out
    if name == "build":
        return api.build_into(root, list(args.get("formats") or ["html", "epub", "pdf"]), str(args.get("out") or "dist"))
    if name == "stats":
        return api.stats_for(root)
    raise DraftlineError(f"unknown tool {name!r}")


def _req(args: dict[str, Any], key: str) -> Any:
    if key not in args:
        raise DraftlineError(f"missing required argument {key!r}")
    return args[key]


def handle(root: Path, msg: dict[str, Any]) -> dict[str, Any] | None:
    """Handle one JSON-RPC message; return the response (None for notifications)."""
    method = msg.get("method")
    mid = msg.get("id")
    is_request = "id" in msg

    def ok(result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    def err(code: int, text: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": text}}

    if method == "initialize":
        params = msg.get("params") or {}
        return ok(
            {
                "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "draftline", "version": __version__},
                "instructions": "Draftline: read, edit, diff, build and measure a book or contract project.",
            }
        )
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        if name not in {t["name"] for t in TOOLS}:
            return err(-32602, f"unknown tool: {name}")
        try:
            result = call_tool(root, name, params.get("arguments") or {})
            return ok({"content": [{"type": "text", "text": json.dumps(result, indent=2)}], "isError": False})
        except (DraftlineError, ValueError) as e:
            return ok({"content": [{"type": "text", "text": f"Error: {e}"}], "isError": True})
        except Exception as e:  # keep the server alive on unexpected failures
            return ok({"content": [{"type": "text", "text": f"Internal error: {e}"}], "isError": True})
    if not is_request:
        return None  # notifications such as notifications/initialized
    return err(-32601, f"method not found: {method}")


def serve_stream(root: Path, reader: TextIO, writer: TextIO) -> None:
    for line in reader:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            resp: dict[str, Any] | None = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "parse error"},
            }
        else:
            resp = handle(root, msg) if isinstance(msg, dict) else None
        if resp is not None:
            writer.write(json.dumps(resp) + "\n")
            writer.flush()


def run(root: Path) -> None:
    serve_stream(root, sys.stdin, sys.stdout)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="draftline-mcp", description="Draftline MCP server (stdio).")
    ap.add_argument("-p", "--project", default=os.environ.get("DRAFTLINE_PROJECT", "."))
    args = ap.parse_args(argv)
    run(Path(args.project).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
