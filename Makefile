.PHONY: setup test test-int lint fmt mcp mcp-http evals

setup:
	uv sync

test:
	uv run pytest

test-int:
	uv run pytest -m integration

lint:
	uv run ruff check .
	uv run ruff format --check .

fmt:
	uv run ruff check --fix .
	uv run ruff format .

mcp:
	AOK_POLICY_FILE=examples/policy.yaml AOK_SEED_FILE=examples/seed.yaml uv run aok-mcp

mcp-http:
	AOK_POLICY_FILE=examples/policy.yaml AOK_SEED_FILE=examples/seed.yaml uv run aok-mcp --transport streamable-http

evals:
	@echo "evals arrive in Phase 5" && exit 1
