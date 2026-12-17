.DEFAULT_GOAL := run

UV ?= uv
PYTHON ?= python3
WORKSPACE ?= $(HOME)/holdview-workspace
PORT ?= 8788
ARGS ?=

.PHONY: run start stop restart

run start:
	$(UV) run --extra claude holdview --data "$(WORKSPACE)" serve --port "$(PORT)" $(ARGS)

stop:
	"$(PYTHON)" scripts/stop_holdview.py --workspace "$(WORKSPACE)" --port "$(PORT)"

restart: stop
	$(MAKE) --no-print-directory run
