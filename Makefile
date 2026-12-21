# JohnFLIX — developer workflow
# Requires: docker compose v2, a filled ./.env (compose) and ./backend/.env (app).

COMPOSE ?= docker compose
PYTHON ?= python3
BACKEND  = $(COMPOSE) exec backend

.PHONY: help up down build logs migrate admin sample test shell psql fmt

help: ## List available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

up: ## Start the full stack (db, redis, backend, celery, frontend)
	$(COMPOSE) up -d --build

down: ## Stop the stack
	$(COMPOSE) down

build: ## Rebuild images
	$(COMPOSE) build

logs: ## Tail all logs
	$(COMPOSE) logs -f --tail=100

migrate: ## Apply database migrations
	$(BACKEND) python manage.py migrate

admin: ## Create the bootstrap superuser from DJANGO_SUPERUSER_* env vars
	$(BACKEND) python manage.py createsuperuser --noinput

sample: ## Restore a trusted private database dump (johnflix.sql) into the db service
	$(COMPOSE) exec -T db psql -U $${POSTGRES_USER:-postgres} -d $${POSTGRES_DB:-johnflix} < johnflix.sql
	$(COMPOSE) exec -T db psql -U $${POSTGRES_USER:-postgres} -d $${POSTGRES_DB:-johnflix} -t -A -c "SELECT 'SELECT setval(' || quote_literal(substring(column_default from 'nextval\\(''([^'']+)''')) || ', COALESCE((SELECT MAX(' || quote_ident(column_name) || ') FROM ' || quote_ident(table_name) || '), 1));' FROM information_schema.columns WHERE table_schema='public' AND column_default LIKE 'nextval%'" \
	  | $(COMPOSE) exec -T db psql -U $${POSTGRES_USER:-postgres} -d $${POSTGRES_DB:-johnflix} -q
	$(BACKEND) python manage.py migrate

test: ## Run the backend test suite
	$(BACKEND) python manage.py test core agent

shell: ## Django shell
	$(BACKEND) python manage.py shell

psql: ## psql into the database
	$(COMPOSE) exec db psql -U $${POSTGRES_USER:-postgres} -d $${POSTGRES_DB:-johnflix}

.PHONY: demo
demo: ## Run generated, disposable media on localhost without any integrations
	@test -x backend/.venv/bin/python || ($(PYTHON) -m venv backend/.venv && backend/.venv/bin/python -m pip install -r backend/requirements.txt)
	@test -d frontend/node_modules || (cd frontend && npm ci)
	backend/.venv/bin/python scripts/demo.py

GRADLE ?= gradle
TV_VERSION = $(shell awk '/^MARKETING_VERSION/ {print $$3}' apple-tv/Version.xcconfig)
TV_APK = release/JohnFLIX-Android-TV-$(TV_VERSION).apk

.PHONY: tv-review tvos-build smart-tv-build smart-tv-package tv-release
tv-review: ## Check the feature review against the tracked source
	$(PYTHON) scripts/tv_review.py

tvos-build: ## Compile the native Apple TV app without distribution credentials
	xcodebuild -quiet -project apple-tv/JohnFLIX.xcodeproj -scheme JohnFLIX -configuration Release -destination 'generic/platform=tvOS Simulator' -derivedDataPath "$(CURDIR)/release/tvos" CODE_SIGNING_ALLOWED=NO build

smart-tv-build: ## Build the Lume apps for Samsung and LG and test their remote controls
	cd smart-tv && npm ci && npm test && npm run build && npx playwright install chromium && npm run smoke

smart-tv-package: smart-tv-build ## Verify IPK and WGT archives. Set TIZEN_PROFILE for a signed WGT
	cd smart-tv && npm run package

tv-release: tv-review ## Validate all four TV clients and build local release artifacts
	@test -n "$$JF_TV_STORE" && test -n "$$JF_TV_PASSWORD" || (echo "See docs/tv-release.md for signing settings"; exit 1)
	$(MAKE) smart-tv-package
	apple-tv/check.sh
	$(MAKE) tvos-build
	"$(GRADLE)" -p android-tv testDebugUnitTest lintDebug assembleRelease
	"$$ANDROID_HOME/build-tools/37.0.0/apksigner" verify android-tv/build/outputs/apk/release/JohnFLIX-release.apk
	cp android-tv/build/outputs/apk/release/JohnFLIX-release.apk "$(TV_APK)"
	cd release && shasum -a 256 "$(notdir $(TV_APK))" > "$(notdir $(TV_APK)).sha256"
