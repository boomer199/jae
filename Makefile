.PHONY: test lint dev-api codegen

test:
	uv run pytest

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run mypy

dev-api:
	uv run flask --app jae:create_app run --debug --port 5001

codegen:
	uv run flask --app jae:create_app openapi-export openapi.json
