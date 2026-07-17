.PHONY: test lint dev-api dev-client dev codegen db-upgrade

test:
	uv run pytest

lint:
	uv run ruff check src tests
	uv run ruff format --check src tests
	uv run mypy

db-upgrade:
	uv run flask --app jae:create_app db upgrade

dev-api: db-upgrade
	uv run flask --app jae:create_app run --debug --port 5001

dev-client:
	cd client && pnpm start

dev:
	$(MAKE) -j2 dev-api dev-client

codegen:
	uv run flask --app jae:create_app openapi-export openapi.json
	cd client && pnpm exec ng-openapi-gen
