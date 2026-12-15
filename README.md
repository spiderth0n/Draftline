# Draftline

**Git-based collaborative writing for books and legal or policy drafts.**
Chapters or clauses are plain Markdown files. Draftline builds them to HTML, EPUB and PDF, counts words,
numbers clauses, produces readable redlines between versions, and ships a responsive PWA reader/reviewer
and an MCP server, so you can work from a laptop, a phone, or an AI assistant.

> The sample NDA in `examples/nda-template` is **example text only, not legal advice**.

- **Zero runtime dependencies.** Pure Python 3.11+ standard library, including the EPUB 3 writer.
- **Git is the version history.** Tag a draft, keep writing, then redline against the tag.
- **Pull-request templates** for chapter reviews and clause reviews in `.github/`.
- **Desktop and mobile.** An installable, offline-capable web app, plus an MCP server that
  [Replin](https://github.com/spiderth0n/Replin) can package for Claude Desktop, generic MCP clients, Android and iOS.

## Quick start

```bash
git clone https://github.com/spiderth0n/Draftline && cd Draftline
make install                 # .venv + editable install with dev extras
make test                    # pytest
make demo                    # build both samples, stats, and a redline into dist/
make run                     # PWA reader at http://127.0.0.1:8080 (sample novel)
```

Or without make:

```bash
python3 -m venv .venv && .venv/bin/pip install -e .
.venv/bin/draftline new book my-novel          # or: new contract my-nda
.venv/bin/draftline build -p my-novel          # dist/*.html, *.epub, *.pdf (if an engine exists)
.venv/bin/draftline stats -p my-novel
.venv/bin/draftline diff -p my-novel v1 WORKTREE -o redline.html
```

## Project format

A project is a folder with a manifest and one Markdown file per section.

```yaml
# book.yaml                       # or contract.yaml
type: book                        # book | contract
title: "The Lamp at Harrow Point"
author: "A. Sample Author"
language: en
numbering: false                  # contracts default to true
disclaimer: "shown at the top of every build"   # optional
variables:                        # {{party_a}} substitution
  party_a: "[Party A]"
sections:                         # optional; default: every *.md in chapters/ (books) or clauses/ (contracts)
  - chapters/01-the-keeper.md
  - chapters/02-the-letter.md
```

The manifest reader supports a documented YAML subset (maps, lists, quoted strings, flow lists, comments).

**Legal drafts.** With `numbering: true` the headings are numbered automatically: `# Definitions` becomes
**1. Definitions**, `## Purpose` becomes **1.2 Purpose**, and so on across all clause files. Refer to another
clause with `{{clause:04-term}}` (the section's file name without `.md`); it renders as that clause's number
and stays correct when clauses move. `draftline build` warns about unknown references or variables.

## Commands

| Command | What it does |
| --- | --- |
| `draftline new book\|contract <dir>` | Scaffold a project with a PR template |
| `draftline build [-p dir] [-f html,epub,pdf] [-o dist]` | Build outputs. PDF uses weasyprint or pandoc if installed and is skipped with a message otherwise |
| `draftline diff [-p dir] [old] [new] [-o file] [--text]` | HTML redline between git refs/tags, the working tree (`WORKTREE`) or two directories. Defaults: latest tag to working tree |
| `draftline stats [-p dir] [--ref tag] [--json]` | Word counts, reading time, per-section table |
| `draftline serve [-p dir] [--port 8080]` | The PWA reader/reviewer and its JSON API |
| `draftline mcp [-p dir]` | MCP server on stdio (also installed as `draftline-mcp`) |

The redline marks insertions in green and deletions in red, per paragraph, list item and word. The `--text` form
uses git's word-diff markers (`[-deleted-] {+inserted+}`), handy for pasting into a PR comment.

## Desktop and mobile usage

`draftline serve` starts a small web app with four views:

- **Read**: a clean reader with adjustable text size, a contents drawer and previous/next navigation.
- **Edit**: edit a section's Markdown and save it to the working tree. Unsaved text is kept on the device if the
  server is unreachable.
- **Review**: compare any two tags/refs (redline) and jot review notes per section, then copy them all as Markdown
  for a pull request.
- **Stats**: words and reading time per section.

It is mobile-first (works from 360 px wide, with a bottom tab bar and an off-canvas contents drawer), switches to a
sidebar layout on desktop, follows the system dark mode, and is an installable PWA with a web manifest and a service
worker: the shell and every section you have opened keep working offline.

**On a phone:** run `draftline serve --host 0.0.0.0` on your computer, open `http://<computer-ip>:8080` in the phone
browser and choose *Add to Home Screen*. Installing as a PWA needs a secure origin on most phones: use
`localhost`, a tunnel, or HTTPS in front of the server. The editor has **no authentication**, so only expose it on
networks you trust.

**EPUB:** download from the app (`/download/book.epub`) or build it with the CLI; it opens in any e-reader app.

## Architecture

```text
 book.yaml / contract.yaml + chapters/*.md | clauses/*.md        (git history, tags, PRs)
                         |
                  project.py  ---- loads the working tree, a git ref, or a directory
                         |
      numbering.py (variables, clause numbers, cross-refs)      markdown.py (safe renderer)
              |                  |                    |
         build.py            diff.py              stats.py
   HTML | EPUB3 | PDF*    redline HTML/text     words, reading time
              \                  |                    /
                      api.py  (shared operations)
                       /                      \
        web.py + pwa/ (PWA, JSON API)     mcp_server.py (stdio JSON-RPC)
                       \                      /
                         cli.py  (new | build | diff | stats | serve | mcp)
```

*PDF is optional (weasyprint or pandoc).

## MCP tools

`draftline-mcp --project <dir>` speaks newline-delimited JSON-RPC over stdio (`initialize`, `tools/list`, `tools/call`).

| Tool | Purpose |
| --- | --- |
| `list_sections` | Chapters/clauses in order, with number and word count |
| `get_section` | Markdown (and optionally rendered HTML) of one section |
| `update_section` | Replace a section's Markdown in the working tree |
| `diff_versions` | Summary and text redline between two refs/tags (optionally write the HTML) |
| `build` | Build HTML/EPUB/PDF into a folder inside the project |
| `stats` | Word counts and reading time |

Safety notes: tools can only touch files listed in the manifest, build output must stay inside the project, and
`diff_versions` accepts git refs only (not arbitrary directories).

Quick check: `make mcp-demo`.

## Replin: package Draftline for phones and desktop apps

[Replin](https://github.com/spiderth0n/Replin) turns an MCP server into a plugin for Claude Desktop, generic MCP
clients, Android and iOS. A ready-made manifest is in [`replin.manifest.json`](replin.manifest.json)
(regenerated from the tool definitions with `make replin-manifest`).

```bash
pip install -e .                      # puts draftline-mcp on PATH
replin convert replin.manifest.json claude_desktop --out dist/replin
replin convert replin.manifest.json generic_mcp    --out dist/replin
replin convert replin.manifest.json android_shell  --out dist/replin
replin convert replin.manifest.json ios_shell      --out dist/replin
replin convert replin.manifest.json all            --out dist/replin
# or let Replin detect the device and resolve this repo itself:
replin convert spiderth0n/Draftline
```

The manifest launches `draftline-mcp --project .`, so run it from (or point the client at) your writing project.
The mobile targets generate the host-app integration code; a host app must include it, as described in Replin's docs.

## Review workflow

1. Write on a branch; one chapter or clause per file keeps diffs small.
2. Tag a milestone: `git tag v1`.
3. Open a pull request. Pick `chapter_review` or `clause_review` from `.github/PULL_REQUEST_TEMPLATE/`
   (add `?template=clause_review.md` to the new-PR URL).
4. Attach `draftline diff v1 HEAD -o redline.html` and paste your notes from the app's Review tab.

## Limits

- The Markdown renderer covers the common subset (headings, emphasis, links, lists, quotes, code, rules). Tables,
  footnotes and images are not rendered.
- The diff compares section Markdown; changes only to manifest variables are not shown in the redline.
- The web editor writes the working tree only: commit with git yourself.

## License and EULA

- [`LICENSE`](LICENSE): MIT, for the source code.
- [`EULA.md`](EULA.md): for end users of packaged or hosted builds (for example plugins produced with Replin).

The EULA is a template, not legal advice. The sample NDA is example text, not legal advice.
