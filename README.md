# Click Task Factory

An automated pipeline that turns [pallets/click](https://github.com/pallets/click) at a
pinned release (8.5.1) into **Harbor-verified feature tasks** for coding agents.
Innodata Hackathon, Track 1.

A task ships only if:

- its new API is not in click already (pinned release **or** upstream `main`),
- unchanged click scores **0.0** and click + the reference solution scores **1.0**, in Harbor, 3 runs each,
- its hidden tests catch **at least 80 %** of deliberately broken versions of the solution.

```
pallets/click@8.5.1 → 1 analyzer → 2 ideator → 3 novelty gate → 4 spec writer
  → 5 solution (Claude Code) → 6 hidden tests → 7 local nop/oracle check (retry ×3)
  → 8 mutation gate (≥80%) → 9 Harbor packager → 10 Harbor nop + oracle → evidence/
```

## Quick start

```bash
make setup          # .venv with Harbor (needs Python 3.12+ and Docker)
make replay         # rebuild every task from the committed LLM cache: no API key needed
make score          # the scoreboard → evidence/scoreboard.md
```

To generate new tasks you also need the [Claude Code](https://claude.com/claude-code) CLI,
logged in or with `ANTHROPIC_API_KEY` set:

```bash
make run N=8 KEEP=5 # generate 8 ideas, keep the 5 best verified tasks
```

Run one task in Harbor yourself:

```bash
.venv/bin/harbor run -p tasks/<task> -a oracle
```

## Run it on your machine

**You need:** Docker (Docker Desktop on Mac/Windows, running), Python 3.12+, git and make.
On Windows, use WSL 2. About 3 GB free disk. Generating new tasks also needs Claude Code;
replaying and verifying do not.

```bash
git clone -b claude/busy-edison-38na1c https://github.com/muthukrishnan2244/AutonomousCodeFactory
cd AutonomousCodeFactory
make setup                 # ~1 min; if python3 is older than 3.12: make setup PYTHON=python3.12
make doctor                # every line should say [ok] (Claude Code only matters for `make run`)
make test                  # unit tests of the factory: 7 passed
```

Then, from quickest to fullest:

| step | command | time | what you should see |
|---|---|---|---|
| 1. one task by hand | `.venv/bin/harbor run -p tasks/option-exclusive-with -a oracle` | ~1 min | reward **1.0** (then `-a nop`: **0.0**) |
| 2. all shipped tasks | `make verify score` | ~5 min | 5 rows, nop `[0.0, 0.0, 0.0]`, oracle `[1.0, 1.0, 1.0]`, **ALL TASKS VERIFIED** |
| 3. whole pipeline, no LLM | `make replay` | ~7 min | all 10 stages from `replay/`; the same 5 tasks kept, `tasks/` byte-identical |
| 4. whole pipeline, live | `make run` | ~30 min | new LLM calls; needs Claude Code logged in |

`make replay` rewrites `tasks/` and `evidence/` with fresh Harbor runs; `git diff --stat` afterwards
shows what changed (only Harbor job ids and timings should).

**If something fails**

- `[MISSING] Docker daemon running`: start Docker Desktop (or `sudo systemctl start docker`) and retry.
- `make setup` fails on Harbor: your Python is older than 3.12; install 3.12 and `make setup PYTHON=python3.12`.
- Image pull errors: the task images use `mirror.gcr.io/library/python:3.12-slim`. Behind a proxy, set
  `ACF_BASE_IMAGE=python:3.12-slim` before `make replay`.
- `no replay entry …; prompt saved to work/replay-misses/…`: a prompt differs from the recorded one and no
  entry with the same label exists. Send that file along with the log.
- Apple Silicon: works as is (the image is multi-arch); the first build of each task takes longer.

## What's here

| path | what |
|---|---|
| `acf/` | the pipeline (`python -m acf --help`); one module per stage in `acf/stages/` |
| `seeds/ideas.json` | the 8 dimensions of click a task can change, each with a seed idea |
| `tasks/` | the shipped Harbor tasks |
| `evidence/` | Harbor results per task (nop and oracle, 3 trials each), `run.json`, `scoreboard.md` |
| `replay/` | every LLM answer and Claude Code patch, keyed by prompt hash, for `--replay` |
| `TECHNICAL.md` | design, gates, retry routing, mutation operators, task layout, limits |
| `Makefile`, `Dockerfile` | one-command runs, natively or in Docker |

See [TECHNICAL.md](TECHNICAL.md) for how each stage works.
