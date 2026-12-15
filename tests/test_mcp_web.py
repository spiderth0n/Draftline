import io
import json
import threading
import urllib.error
import urllib.request

from conftest import NOVEL

from draftline import mcp_server
from draftline.mcp_server import TOOLS
from draftline.web import make_server


def rpc(root, *messages):
    reader = io.StringIO("\n".join(json.dumps(m) for m in messages) + "\n")
    writer = io.StringIO()
    mcp_server.serve_stream(root, reader, writer)
    return [json.loads(line) for line in writer.getvalue().splitlines()]


def call(root, name, **args):
    (resp,) = rpc(root, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                         "params": {"name": name, "arguments": args}})
    result = resp["result"]
    text = result["content"][0]["text"]
    return result["isError"], (text if result["isError"] else json.loads(text))


def test_handshake_and_tools_list():
    out = rpc(
        NOVEL,
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "t"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "nope"},
    )
    assert len(out) == 3  # the notification gets no response
    assert out[0]["result"]["serverInfo"]["name"] == "draftline"
    names = [t["name"] for t in out[1]["result"]["tools"]]
    assert names == ["list_sections", "get_section", "update_section", "diff_versions", "build", "stats"]
    assert all(t["inputSchema"]["type"] == "object" for t in TOOLS)
    assert out[2]["error"]["code"] == -32601


def test_tools_read_only(novel):
    err, secs = call(novel, "list_sections")
    assert not err and [s["id"] for s in secs] == ["01-the-keeper", "02-the-letter"]
    err, sec = call(novel, "get_section", id="02-the-letter", html=True)
    assert "<blockquote>" in sec["html"] and sec["markdown"].startswith("# The Letter")
    err, st = call(novel, "stats")
    assert st["total_words"] > 100
    err, msg = call(novel, "get_section", id="nope")
    assert err and "unknown section" in msg
    err, msg = call(novel, "get_section")
    assert err and "missing required" in msg


def test_update_diff_build(novel):
    err, res = call(novel, "update_section", id="02-the-letter", content="# The Letter\n\nShort now.\n")
    assert not err and res["words"] == 4 and res["previous_words"] > 50
    assert "Short now." in (novel / "chapters" / "02-the-letter.md").read_text()
    err, d = call(novel, "diff_versions", **{"from": "v1", "write_html": True})
    assert not err and d["summary"]["sections_changed"] == 1
    assert "[-" in d["redline"] and "{+Short now.+}" in d["redline"] or "{+Short" in d["redline"]
    assert (novel / "dist" / "redline.html").exists()
    err, b = call(novel, "build", formats=["html", "epub"], out="dist/out")
    assert not err and set(b["files"]) == {"html", "epub"}
    # writes and diffs cannot escape the project / use directories
    err, msg = call(novel, "build", formats=["html"], out="../escape")
    assert err and "inside the project" in msg
    err, msg = call(novel, "diff_versions", **{"from": "/tmp"})
    assert err


def http(url, method="GET", body=None, headers=None):
    req = urllib.request.Request(url, method=method, headers=headers or {},
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


def test_web_api_and_pwa_files(novel):
    srv = make_server(novel, "127.0.0.1", 0)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        st, _, body = http(base + "/")
        assert st == 200 and b"manifest.webmanifest" in body and b"viewport" in body
        st, h, body = http(base + "/manifest.webmanifest")
        manifest = json.loads(body)
        assert st == 200 and manifest["display"] == "standalone" and manifest["start_url"] == "/"
        assert {i["sizes"] for i in manifest["icons"]} >= {"192x192", "512x512"}
        for icon in manifest["icons"]:
            assert http(base + icon["src"])[0] == 200
        st, h, body = http(base + "/sw.js")
        assert st == 200 and b"caches.open" in body and "javascript" in h["Content-Type"]
        assert http(base + "/../pyproject.toml")[0] == 404
        assert http(base + "/%2e%2e/%2e%2e/pyproject.toml")[0] == 404

        info = json.loads(http(base + "/api/project")[2])
        assert info["title"] == "The Lamp at Harrow Point" and "v1" in info["refs"]
        sec = json.loads(http(base + "/api/sections/01-the-keeper")[2])
        assert "<h1" in sec["html"]
        assert http(base + "/api/sections/missing")[0] == 400
        assert http(base + "/api/stats")[0] == 200

        st, _, body = http(base + "/api/sections/01-the-keeper", "PUT", {"content": "# The Keeper\n\nEdited.\n"})
        assert st == 200 and json.loads(body)["words"] == 3
        st, _, _ = http(base + "/api/sections/01-the-keeper", "PUT", {"content": "x"},
                        {"Origin": "http://evil.example"})
        assert st == 403
        st, _, _ = http(base + "/api/sections/../../etc/passwd", "PUT", {"content": "x"})
        assert st in (400, 404)

        diff = json.loads(http(base + "/api/diff?from=v1&to=WORKTREE")[2])
        assert diff["summary"]["sections_changed"] == 1 and "<del>" in diff["html"]
        assert http(base + "/api/diff?from=--bad")[0] == 400
        st, h, body = http(base + "/download/book.epub")
        assert st == 200 and body[:2] == b"PK" and "attachment" in h["Content-Disposition"]
    finally:
        srv.shutdown()
        srv.server_close()
