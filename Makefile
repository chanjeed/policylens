COMPOSE := docker compose
INFRA := db ollama
export COMPOSE_FILE ?= compose.yaml
-include .artifacts/compose.mk

.PHONY: help setup build stop logs smoke demo-files test test-backend test-frontend quality
.PHONY: fax-demo fax-up fax-send fax-logs fax-stop
.PHONY: demo demo-repair-diagnoses demo-status demo-seed demo-reset demo-replace
.PHONY: demo-seed-all demo-reset-all
.PHONY: demo-policy-status demo-policy-seed demo-policy-reset
.PHONY: start restart status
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

.PHONY: medcpt
medcpt: ## Provision pinned retrieval models or verify existing copies
	python3 -B scripts/setup_medcpt.py

setup: medcpt build ## Download images and models for the local demo (network required)
	$(COMPOSE) pull db ollama
	$(COMPOSE) up --pull never -d ollama
	$(COMPOSE) exec -T ollama ollama pull qwen2.5:7b

build: ## Rebuild API, worker and frontend images
	$(COMPOSE) build api frontend

.PHONY: _build-api _compose-start models
_build-api:
	$(COMPOSE) build api

_compose-start:
	$(COMPOSE) up --no-build --pull never --no-recreate --wait $(INFRA)
	$(COMPOSE) up --no-build --pull never --no-deps --exit-code-from migrate migrate
	$(COMPOSE) up --no-build --pull never --no-deps --wait $(RECREATE) api worker frontend
	@$(MAKE) --no-print-directory models

models: ## Show model settings from the running API and worker
	@echo "PolicyLens model configuration"
	@$(COMPOSE) exec -T api python -B - api < scripts/model_summary.py
	@$(COMPOSE) exec -T worker python -B - worker < scripts/model_summary.py

start: ## Start Compose with an OpenAI key or Enter for local Ollama
restart: ## Choose a provider, rebuild and recreate application services
start restart:
	@python3 -B scripts/setup_medcpt.py --check
	@python3 -B scripts/compose_start.py "$@" "$(MAKE)"

stop: ## Stop Compose services and the optional fax watcher, keeping data
	$(COMPOSE) --profile fax stop

status: ## Show Compose service state
	$(COMPOSE) --profile fax ps -a

logs: ## Follow recent service logs (Ctrl-C to exit)
	$(COMPOSE) --profile fax logs --tail 50 -f

smoke: ## Check the stack and models, creating a synthetic request
	COMPOSE_COMMAND="$(COMPOSE)" bash ops/check_stack.sh

demo-files: ## Prepare synthetic review files in .artifacts/demo
	$(COMPOSE) exec -T api python /workspace/scripts/verify_fixtures.py
	$(COMPOSE) exec -T api python /workspace/scripts/prepare_demo.py --output /tmp/m26-demo
	mkdir -p .artifacts/demo
	$(COMPOSE) cp api:/tmp/m26-demo/. .artifacts/demo/

.PHONY: demo-rebalance
demo-rebalance: ## Back up, swap 14 legacy demo cases and reanalyze three (paid with OpenAI)
	@$(COMPOSE) exec -T worker python -c 'import os; print("Analysis worker:", os.getenv("POLICYLENS_GENERATION_PROVIDER", "ollama"))'
	@COMPOSE_COMMAND="$(COMPOSE)" bash scripts/review_demo.sh rebalance

demo-repair-diagnoses: ## Correct legacy demo diagnoses and queue reanalysis (paid with OpenAI)
	@COMPOSE_COMMAND="$(COMPOSE)" bash scripts/review_demo.sh repair-diagnoses

demo: ## Reset four scripted cases and fill 44 worker cases (paid with OpenAI)
	@$(COMPOSE) exec -T worker python -c 'import os; print("Analysis worker:", os.getenv("POLICYLENS_GENERATION_PROVIDER", "ollama"))'
	@COMPOSE_COMMAND="$(COMPOSE)" bash scripts/review_demo.sh $(if $(filter 1,$(REPLACE_FRONT)),demo-migrate,demo)

demo-seed-all: ## Add missing demo cases and TR-MRI without losing progress
demo-reset-all: ## Back up cases and policies, replace ALL cases with PA-0001042..45 and keep ONLY published SYN-001 through SYN-011

demo-status: ## Show the local review queue and four demo scenarios
demo-seed: ## Add missing review scenarios without undoing decisions
demo-reset: ## Recreate only the four scripted review cases
demo-replace: ## Back up and replace ALL local cases (CONFIRM=<current count>)

demo-policy-status: ## Show the training draft and MRI review policy versions
demo-policy-seed: ## Add the TR-MRI training draft without undoing edits
demo-policy-reset: ## Recreate only the managed TR-MRI draft

demo-seed-all demo-reset-all demo-status demo-seed demo-reset demo-replace demo-policy-status demo-policy-seed demo-policy-reset:
	@COMPOSE_COMMAND="$(COMPOSE)" bash scripts/review_demo.sh $(@:demo-%=%)

FAX_COUNT ?= 3
FAX_INTERVAL ?= 30

fax-demo: fax-up ## Start the watcher and simulate incoming faxes after make start

fax-up: ## Start the fax watcher only
	mkdir -p .artifacts/fax/incoming
	FAX_USER="$$(id -u):$$(id -g)" $(COMPOSE) --profile fax up -d --no-deps --pull never fax-watcher

fax-send: ## Queue synthetic PDFs (FAX_COUNT=3 FAX_INTERVAL=30 seconds)

fax-demo fax-send:
	python3 scripts/fax_simulator.py --root .artifacts/fax --count "$(FAX_COUNT)" --interval "$(FAX_INTERVAL)"

fax-logs: ## Follow fax watcher logs (Ctrl-C to exit)
	$(COMPOSE) --profile fax logs --tail 20 -f fax-watcher

fax-stop: ## Stop only the fax watcher and keep local files
	$(COMPOSE) --profile fax stop fax-watcher

test: test-backend test-frontend ## Run backend and frontend checks

test-backend: ## Run pytest in the running API container
	$(COMPOSE) exec -T api python -m pytest -q

test-frontend: ## Typecheck and build the frontend locally
	cd frontend && pnpm typecheck && pnpm build

quality: ## Run the BM25 quality gate with both local models
	$(COMPOSE) exec -T api python -m evals.run_quality --enforce
