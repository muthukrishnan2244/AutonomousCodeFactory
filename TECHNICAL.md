# Click Task Factory — technical notes

One command turns `pallets/click` at a pinned release into Harbor tasks that each add a
new feature to click. A task ships only if it passes three gates:

| gate | where | rule |
|---|---|---|
| novelty | stage 3 | none of the new API exists in click at the pinned commit **or on upstream `main`** (a parameter counts as existing only on the same method, through base classes), and the idea is not a near-duplicate of another (word overlap ≥ 0.5, or the same name added to the same place) |
| nop / oracle | stage 7 locally, stage 10 in Harbor | unchanged click scores **0.0**; click + reference solution scores **1.0** — in Harbor, 3 runs each |
| mutation | stage 8 | the hidden tests catch **≥ 80 %** of deliberately broken versions of the reference solution |

## Pinned inputs

| what | value |
|---|---|
| click | tag `8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` |
| task base image | `python:3.12-slim` by digest, from `mirror.gcr.io` (Docker Hub's official images, without its pull limit) |
| test tooling in the image | `pytest 8.4.1` and its dependencies plus `flit_core 3.12.0`, vendored as wheels |

Task images build **without network access**: the click source and the wheels are copied
into the build context. A task built today builds the same way later.

## Stages

```
pallets/click@8.5.1
  1 analyzer     AST map of src/click (classes, methods, parameters) + the 2,434 tests that pass,
                 intersected with the tests that pass inside the task image (2,410; see below)
  2 ideator      LLM: one idea per dimension of click (seeds/ideas.json), as structured JSON
  3 novelty      drop ideas whose API exists (pinned or upstream main) or that repeat another
  4 spec writer  LLM: instruction.md — API, numbered behaviors with exact error text, constraints
  5 solution     Claude Code implements it in a git worktree; the diff of src/click is the patch
  6 tests        LLM: hidden tests from the statement (+ patch for reference), public API only
  7 local check  nop: every hidden test fails;  oracle: every hidden test and every old test passes
                 on failure, retry with the error (max 3): solution faults → stage 5, test faults → stage 6
  8 mutation     mutants on the patch's added lines; ≥ 80 % must be killed, else tests are
                 regenerated with the surviving mutants shown (2 rounds), else the task is dropped
  9 packager     Harbor folder (below) + FAIL_TO_PASS / PASS_TO_PASS
 10 harbor       harbor run -a nop and -a oracle, 3 runs each → evidence/<task>/
```

`acf run` generates 8 ideas (one per dimension), builds them in parallel and keeps the 5
best verified tasks, ranked by mutation score and then by number of fail-to-pass tests.

### Retry routing (stage 7)

| fault | meaning | goes back to |
|---|---|---|
| `patch` | the patch is empty or does not apply | 5 |
| `p2p` | an existing click test breaks | 5 |
| `oracle` | a hidden test fails with the solution | 5; after 2 such failures in a row, 6 |
| `collect` | the hidden test file does not import/collect | 6 |
| `nop` | a hidden test passes without the feature | 6 |

The error text (failing test IDs and focused pytest output) is put into the retry prompt.

If the last two attempts both broke existing click tests, the statement itself demands the
breakage (in the first full run, two statements asked for a new key in `to_info_dict()`, whose
output click's tests compare exactly). The spec writer then rewrites the statement once, given what
broke, and stages 5–7 start over.

### Mutation operators (stage 8)

Only nodes that lie entirely on lines the patch adds are mutated; annotations and docstrings
are skipped. Each mutant is a minimal source edit, so its diff is one or two lines:

`compare` (`==`↔`!=`, `<`↔`>=`, `in`↔`not in`, …) · `boolop` (`and`↔`or`) · `not` removed ·
`binop` (`+`↔`-`, `*`↔`/`) · `const` (`n`→`n+1`, `n`→`0`, `True`↔`False`) · `string` (message
text changed) · `return` → `return None` · `raise` → `pass` · `call` statement → `pass` ·
`assign` → `pass` · `negate-if` (`if c`→`if not (c)`).

At most 40 mutants are run per task (a seeded sample when more are made). A mutant is killed
when any hidden test fails or the run times out.

## Task layout

```
tasks/<slug>/
  task.toml               name acf/click-<slug>, metadata (base commit, dimension, F2P/P2P counts, mutation score)
  instruction.md          what the agent sees
  metadata.json           the idea, counts, mutation result
  environment/Dockerfile  offline build; click installed editable at /app
  environment/click/      click at the pinned commit
  environment/wheels/     pytest + deps + flit_core
  solution/solve.sh       copies solution/files/ over /app
  solution/files/…        the patched files;  solution/solution.patch for reading
  tests/test.sh           restores click's tests from tests/upstream_tests/, adds the hidden file,
                          runs pytest, scores with evaluate.py → /logs/verifier/reward.txt
  tests/config.json       FAIL_TO_PASS (hidden tests) and PASS_TO_PASS (click's own passing tests)
  tests/test_acf_*.py     the hidden tests
```

The verifier replaces `/app/tests` with a pristine copy before scoring, so an agent cannot pass
by editing click's tests. Reward is 1 only when every F2P and P2P test passes.

## Reproducibility: the replay cache

Every LLM call (ideas, statements, tests) and every Claude Code run (patches) is stored in
`replay/<kind>/<hash>.json`. `--replay` (`make replay`) rebuilds every task from that cache with no
API key and no network apart from the Docker image pull. Modes: `auto` (default: cache hit or call),
`replay` (cache only), `live` (always call).

The key is a hash of the full prompt after two clean-ups, so that the same step matches in any clone
and on any run:

- the checkout's absolute path is replaced by `$ROOT`;
- run-to-run noise is removed: pytest durations (`1 failed in 0.04s`) and object addresses (`0x7f…`).

Retry prompts quote pytest output, which can still drift (e.g. the order failures are listed in when
tasks are built in parallel). In replay mode a miss therefore falls back to the recorded entry for the
**same step**: same kind, same attempt number and same previous patch, with a prompt at least 90 %
alike; failing that, to the entry recorded under the same label (task / kind / n-th call). A step that
was never recorded (a dropped task taking a new retry path) marks that task `not_recorded` and the run
continues; its prompt is saved to `work/replay-misses/` for inspection.

## Running

```bash
make setup           # .venv with Harbor
make run             # needs Docker and the `claude` CLI logged in (or ANTHROPIC_API_KEY)
make replay          # same result from replay/, no LLM
make verify score    # Harbor nop/oracle ×3 on tasks/, then evidence/scoreboard.md
```

Docker wrapper: `make docker-build docker-replay` runs the same inside a container that uses
the host's Docker for Harbor.

## Known limits

- Hidden tests are written by an LLM against the statement; the mutation gate and the
  nop/oracle checks catch weak or wrong tests, not tests that over-specify. Statements spell out
  exact error text so that tests checking it are fair.
- Equivalent mutants (changes that do not alter behavior) count as survivors, so 80 % is a
  conservative bar.
- PASS_TO_PASS is the set of click tests that pass at the pinned commit both locally and inside the
  task image. The image is built once per commit and click's suite is run in it
  (`work/image_baseline.json`). This matters: 24 pager tests need `less`, which the slim image
  lacks, and the first Harbor oracle run scored 0.0 until they were excluded.
