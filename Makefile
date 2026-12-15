PY ?= python3
VENV = .venv
BIN = $(VENV)/bin

.PHONY: help install test lint run demo mcp-demo replin-manifest clean

help: ## Show this help
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

install: ## Create .venv and install Draftline with dev extras
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q -e ".[dev]"

test: ## Run the test suite
	$(BIN)/pytest -q

lint: ## Run ruff
	$(BIN)/ruff check .

run: ## Serve the PWA reader/reviewer for the sample novel on http://127.0.0.1:8080
	$(BIN)/draftline serve -p examples/novel --port 8080

demo: ## Build both sample projects, print stats, write a redline
	$(BIN)/draftline build -p examples/novel -o dist/novel
	$(BIN)/draftline build -p examples/nda-template -o dist/nda
	$(BIN)/draftline stats -p examples/novel
	$(BIN)/draftline stats -p examples/nda-template
	$(BIN)/draftline diff -p examples/nda-template examples/nda-template/revisions/v1 WORKTREE -o dist/nda-redline.html

mcp-demo: ## Run a tools/list handshake against the MCP server
	printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"make","version":"0"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | $(BIN)/draftline-mcp --project examples/novel

replin-manifest: ## Regenerate replin.manifest.json from the MCP tool definitions
	$(BIN)/python scripts/gen_replin_manifest.py

clean: ## Remove build output
	rm -rf dist demo-out .pytest_cache .ruff_cache
