#!/usr/bin/env sh
# Runs the format check, lint, strict type check and test suite.
set -eu
cd "$(dirname "$0")/.."
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
