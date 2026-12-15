.PHONY: help setup build up stop ps logs smoke demo-files test test-backend test-frontend quality

help: ## Show available commands
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  make %-15s %s\n", $$1, $$2}' Makefile

setup: build ## Download images and models for the local demo (network required)
	docker compose pull db ollama
	docker compose up --pull never -d ollama
	docker compose exec -T ollama ollama pull qwen2.5:7b
	docker compose exec -T ollama ollama pull all-minilm

build: ## Rebuild API, worker and frontend images
	docker compose build api frontend

up: ## Start the local Ollama demo using existing images
	docker compose up --no-build --pull never -d ollama api worker frontend

stop: ## Stop the stack and optional fax watcher, keeping data
	docker compose --profile fax stop

ps: ## Show service status
	docker compose --profile fax ps -a

logs: ## Follow recent service logs (Ctrl-C to exit)
	docker compose --profile fax logs --tail 50 -f

smoke: ## Check the stack and models, creating a synthetic request
	bash ops/check_stack.sh

demo-files: ## Prepare synthetic review files in .artifacts/demo
	docker compose exec -T api python /workspace/scripts/verify_fixtures.py
	docker compose exec -T api python /workspace/scripts/prepare_demo.py --output /tmp/m26-demo
	mkdir -p .artifacts/demo
	docker compose cp api:/tmp/m26-demo/. .artifacts/demo/

test: test-backend test-frontend ## Run backend and frontend checks

test-backend: ## Run pytest in the running API container
	docker compose exec -T api python -m pytest -q

test-frontend: ## Typecheck and build the frontend locally
	cd frontend && pnpm typecheck && pnpm build

quality: ## Run the FTS quality gate with both local models
	docker compose exec -T api python -m evals.run_quality --search-mode fts --enforce
