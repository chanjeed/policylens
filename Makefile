.PHONY: help setup build up up-local stop ps logs smoke demo-files test test-backend test-frontend quality
.PHONY: fax-demo fax-up fax-send fax-logs fax-stop
.PHONY: demo-status demo-seed demo-reset demo-replace
.PHONY: demo-seed-all demo-reset-all
.PHONY: demo-policy-status demo-policy-seed demo-policy-reset
.PHONY: start restart restart-copilot status compose-stop
.PHONY: version version-check version-patch version-minor version-major version-set
.PHONY: release-check release-verify release-status release release-download

help: ## Show available commands
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  make %-15s %s\n", $$1, $$2}' Makefile

version: ## Show manifest version
version-check: ## Check all package versions
version-patch: ## Increment patch and sync packages
version-minor: ## Increment minor and sync packages
version-major: ## Increment major and sync packages
version-set: ## Set and sync VERSION=1.2.3
release-check: ## Validate local versions and release files before commit
release-verify: ## Confirm and start paid release verification (up to USD 4.60)
release-status: ## Show latest verification for HEAD
release: ## Confirm and publish the verified commit with its manifest
release-download: ## Download release manifest for VERSION=1.2.3

version version-check version-patch version-minor version-major version-set release-check release-verify release-status release release-download:
	@python3 -B scripts/release.py $@

setup: build ## Download images and models for the local demo (network required)
	docker compose pull db ollama
	docker compose up --pull never -d ollama
	docker compose exec -T ollama ollama pull qwen2.5:7b
	docker compose exec -T ollama ollama pull all-minilm

build: ## Rebuild API, worker and frontend images
	docker compose build api frontend

up: ## Start paid OpenAI worker and Copilot (synthetic data only)
	@test -n "$$OPENAI_API_KEY" || { echo "Export OPENAI_API_KEY or run make up-local." >&2; exit 1; }
	docker compose -f compose.yaml -f ops/openai-demo.compose.yaml -f ops/openai-copilot.compose.yaml \
		up --no-build --pull never -d ollama api worker frontend

up-local: ## Start or switch back to Ollama without OpenAI
	docker compose -f compose.yaml up --no-build --pull never -d ollama api worker frontend

start: ## Start the demo. Enter for Ollama or supply an OpenAI key
stop: ## Stop the installed MedCPT demo, keeping containers and data
restart: ## Restart the demo with Ollama or OpenAI
restart-copilot: ## Restart the demo API and its network-sharing frontend
status: ## Show the installed demo containers and credential availability

start stop restart restart-copilot status:
	@python3 -B scripts/demo_stack.py $@

compose-stop: ## Stop the standard Compose stack and optional fax watcher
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

demo-seed-all: ## Add missing demo cases and TR-MRI without losing progress
demo-reset-all: ## Recreate the four demo cases and TR-MRI draft together

demo-status: ## Show the local review queue and four demo scenarios
demo-seed: ## Add missing review scenarios without undoing decisions
demo-reset: ## Recreate only the four scripted review cases
demo-replace: ## Back up and replace ALL local cases (CONFIRM=<current count>)

demo-policy-status: ## Show the training draft and MRI review policy versions
demo-policy-seed: ## Add the TR-MRI training draft without undoing edits
demo-policy-reset: ## Recreate only the managed TR-MRI draft

demo-seed-all demo-reset-all demo-status demo-seed demo-reset demo-replace demo-policy-status demo-policy-seed demo-policy-reset:
	@bash scripts/review_demo.sh $(@:demo-%=%)

FAX_COUNT ?= 3
FAX_INTERVAL ?= 30

fax-demo: fax-up ## Start the watcher and simulate incoming faxes after make up

fax-up: ## Start the fax watcher only
	mkdir -p .artifacts/fax/incoming
	FAX_USER="$$(id -u):$$(id -g)" docker compose --profile fax up -d --no-deps --pull never fax-watcher

fax-send: ## Queue synthetic PDFs (FAX_COUNT=3 FAX_INTERVAL=30 seconds)

fax-demo fax-send:
	python3 scripts/fax_simulator.py --root .artifacts/fax --count "$(FAX_COUNT)" --interval "$(FAX_INTERVAL)"

fax-logs: ## Follow fax watcher logs (Ctrl-C to exit)
	docker compose --profile fax logs --tail 20 -f fax-watcher

fax-stop: ## Stop only the fax watcher and keep local files
	docker compose --profile fax stop fax-watcher

test: test-backend test-frontend ## Run backend and frontend checks

test-backend: ## Run pytest in the running API container
	docker compose exec -T api python -m pytest -q

test-frontend: ## Typecheck and build the frontend locally
	cd frontend && pnpm typecheck && pnpm build

quality: ## Run the FTS quality gate with both local models
	docker compose exec -T api python -m evals.run_quality --search-mode fts --enforce
