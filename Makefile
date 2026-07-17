.PHONY: test lint build dev-api dev-client dev codegen db-upgrade

NODE24_BIN := $(shell brew --prefix node@24 2>/dev/null)/bin
CLIENT_ENV := NG_CLI_ANALYTICS=false NG_FORCE_TTY=false PATH="$(HOME)/.npm-global/bin:$(NODE24_BIN):$(PATH)"

test:
	uv run pytest

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run mypy

build: codegen
	cd client && $(CLIENT_ENV) pnpm exec ng build

db-upgrade:
	uv run flask --app jae:create_app db upgrade

dev-api: db-upgrade
	uv run flask --app jae:create_app run --debug --port 5001

dev-client: codegen
	cd client && $(CLIENT_ENV) pnpm start

dev:
	$(MAKE) -j2 dev-api dev-client

codegen:
	uv run flask --app jae:create_app openapi-export openapi.json
	cd client && $(CLIENT_ENV) pnpm exec ng-openapi-gen
