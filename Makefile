.PHONY: demo test lint e2e compare data clean
TEST = DB_PORT=55491 DB_NAME=accounts_test docker compose -p accounts-test
E2E = DB_PORT=55492 WEB_PORT=8042 docker compose -p accounts-e2e
COMPARE = DB_PORT=55493 DB_NAME=accounts_compare docker compose -p accounts-compare
DB = postgresql://accounts:accounts@127.0.0.1
OUT ?= results
export UV_FROZEN = 1

demo:  ## the review page with 6 made-up accounts at http://127.0.0.1:8040
	docker compose up -d --build --wait
	docker compose exec -T api python -m accounts.load /data --briefs /data/demo_briefs.jsonl
	@echo "Ready: http://127.0.0.1:8040"

test:  ## all Python tests against a throwaway PostgreSQL; no model needed
	$(TEST) up -d --wait db
	TEST_DATABASE_URL=$(DB):55491/accounts_test uv run pytest -q $(PYTEST_ARGS); \
	    status=$$?; $(TEST) down -v; exit $$status

lint:
	uv run ruff check . && uv run ruff format --check .

e2e:  ## browser tests of the review page
	cd e2e && npm ci --no-audit --no-fund
	$(E2E) up -d --build --wait
	$(E2E) exec -T api python -m accounts.load /data --briefs /data/demo_briefs.jsonl
	cd e2e && npx playwright test; status=$$?; cd .. && $(E2E) down -v; exit $$status

compare:  ## both systems on the held-out accounts; needs Ollama with gemma3:4b
	$(COMPARE) up -d --wait db
	DATABASE_URL=$(DB):55493/accounts_compare uv run python scripts/compare.py --out $(OUT); \
	    status=$$?; $(COMPARE) down -v; exit $$status

data:  ## write the data again and check the answers; should change nothing
	uv run python scripts/make_data.py && uv run python scripts/check_data.py
	git diff --stat --exit-code data

clean:
	docker compose down -v
	$(TEST) down -v
	$(E2E) down -v
	$(COMPARE) down -v
