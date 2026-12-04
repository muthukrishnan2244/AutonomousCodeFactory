PY      ?= .venv/bin/python
HARBOR  ?= .venv/bin/harbor
N       ?= 8
KEEP    ?= 5
IMAGE   ?= click-task-factory

.PHONY: help setup doctor test analyze run replay verify score docker-build docker-replay clean

help:            ## list targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

PYTHON  ?= python3

setup:           ## create .venv with Harbor and pytest (needs Python 3.12+)
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -q -e '.[harbor,dev]'

doctor:          ## check Python, git, Docker, Harbor and Claude Code
	$(PY) -m acf doctor

test:            ## unit tests of the factory itself
	$(PY) -m pytest -q tests

analyze:         ## stage 1: map click's API and its passing tests
	$(PY) -m acf analyze

run:             ## all 10 stages: generate N ideas, keep the best KEEP verified tasks
	$(PY) -m acf run -n $(N) -k $(KEEP)

replay:          ## rebuild every task from the committed LLM cache (no API key needed)
	$(PY) -m acf run -n $(N) -k $(KEEP) --replay

verify:          ## stage 10 only: Harbor nop + oracle (3 runs each) on tasks/
	$(PY) -m acf verify

score:           ## scoreboard of shipped tasks -> evidence/scoreboard.md
	$(PY) score.py

docker-build:    ## build the factory image
	docker build -t $(IMAGE) .

docker-replay:   ## replay the whole pipeline inside Docker (uses the host's Docker for Harbor)
	docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
	  -v $(CURDIR):$(CURDIR) -w $(CURDIR) $(IMAGE) make replay PY=python HARBOR=harbor

clean:           ## remove worktrees and Harbor job folders (keeps tasks/, evidence/, replay/)
	-git -C .cache/click-src worktree prune
	rm -rf work evidence/jobs
