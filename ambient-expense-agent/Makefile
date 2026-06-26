# Makefile for ambient-expense-agent

.PHONY: install run test lint

install:
	uv sync

run:
	uv run python app/fast_api_app.py

test:
	uv run pytest

lint:
	uvx google-agents-cli lint
