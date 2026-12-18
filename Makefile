.DEFAULT_GOAL := run

UV ?= uv
PYTHON ?= python3
WORKSPACE ?=
PORT ?= 8788
ARGS ?=

.PHONY: run start stop restart

run start:
	$(UV) run --extra claude holdview $(if $(strip $(WORKSPACE)),--data "$(WORKSPACE)") serve --port "$(PORT)" $(ARGS)

stop:
	"$(PYTHON)" scripts/stop_holdview.py $(if $(strip $(WORKSPACE)),--workspace "$(WORKSPACE)") --port "$(PORT)"

restart: stop
	$(MAKE) --no-print-directory run
