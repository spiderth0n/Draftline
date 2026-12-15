"""Regenerate replin.manifest.json from the MCP tool definitions. Run: make replin-manifest"""

import json
from pathlib import Path

from draftline import __version__
from draftline.mcp_server import TOOLS


def tool_to_replin(tool: dict) -> dict:
    schema = tool["inputSchema"]
    required = set(schema.get("required", []))
    params = []
    for name, spec in schema.get("properties", {}).items():
        item = {
            "name": name,
            "type": spec.get("type", "string"),
            "description": spec.get("description", ""),
            "required": name in required,
        }
        if "default" in spec:
            item["default"] = spec["default"]
        params.append(item)
    return {"name": tool["name"], "description": tool["description"], "parameters": params}


def build() -> dict:
    return {
        "name": "draftline",
        "version": __version__,
        "description": "Read, edit, diff, build and measure a book or legal draft kept as Markdown in git.",
        "transport": "stdio",
        "command": "draftline-mcp",
        "args": ["--project", "."],
        "env": {},
        "tools": [tool_to_replin(t) for t in TOOLS],
        "permissions": ["filesystem"],
        "models": [],
        "size_mb": 1,
    }


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "replin.manifest.json"
    out.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8")
    print("wrote", out)
