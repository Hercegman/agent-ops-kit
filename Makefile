.PHONY: setup test test-int test-examples lint fmt demo-vault demo-reset mcp mcp-http evals

DEMO_ENV = AOK_POLICY_FILE=examples/policy.yaml AOK_SEED_FILE=examples/seed.yaml AOK_VAULT_DIR=.aok/vault

setup:
	uv sync

test:
	uv run pytest

test-int:
	uv run pytest -m integration

test-examples:
	uv run pytest -m examples

lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run aok rules check

fmt:
	uv run ruff check --fix .
	uv run ruff format .

# A working copy of the sample vault, so agents do not write into examples/.
demo-vault:
	@mkdir -p .aok && [ -d .aok/vault ] || cp -r examples/vault .aok/vault

# Throws away the working vault and copies the sample again.
demo-reset:
	@rm -rf .aok/vault && mkdir -p .aok && cp -r examples/vault .aok/vault

mcp: demo-vault
	$(DEMO_ENV) uv run aok-mcp

mcp-http: demo-vault
	$(DEMO_ENV) uv run aok-mcp --transport streamable-http

# Real models through headless Claude Code. Costs money, see evals/README.md.
EVAL_MODELS ?= claude-haiku-5-5 claude-sonnet-5-5
EVAL_RUNS ?= 3
evals:
	AOK_POLICY_FILE=examples/policy.yaml uv run aok eval run $(foreach m,$(EVAL_MODELS),--model $(m)) --runs $(EVAL_RUNS) --report evals/reports/latest.md
