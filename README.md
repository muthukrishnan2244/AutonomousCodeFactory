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
make setup          # .venv with Harbor (needs Python 3.11+ and Docker)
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
