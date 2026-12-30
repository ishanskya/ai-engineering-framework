.PHONY: help setup test lint format format-check check build
help:
	@echo "Framework maintenance: setup | test | lint | format | format-check | check | build"
	@echo "For application commands, run ai-eng init in your application."
setup:
	uv sync --locked
test:
	uv run --locked python -m unittest discover -s tests -v
lint:
	uv run --locked ruff check src tests scripts
format:
	uv run --locked ruff format src tests scripts
format-check:
	uv run --locked ruff format --check src tests scripts
check: lint format-check test
build:
	uv build
