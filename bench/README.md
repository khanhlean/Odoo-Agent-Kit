# bench

Seeded bugs in small Odoo 19 modules, to measure how well an AI agent finds and fixes them. Hidden Odoo tests grade the fix.

**Status:** a model can run on a case and be graded. One development case (`D1`) is public. The scored cases (`M..`) stay private until the main run, so this repository alone cannot reproduce their numbers yet.

## Pilot, 2026-12-24

Claude Sonnet 5.6, effort `medium`, shell only, two attempts per case.

| Case | Family | Passed | Turns/run | USD/run |
|---|---|---|---|---|
| D1 | ORM | 2/2 | 4 | 0.053 |
| M04 | ORM | 2/2 | 4 | 0.040 |
| M08 | Security | 2/2 | 4 | 0.051 |
| M13 | Scheduled job | 2/2 | 5 | 0.046 |

These cases are too easy to tell models apart, so this is a test of the harness, not a result about the model. Harder cases come before the main run. The hidden tests were tightened after the attempts, and all eight patches were graded again and still passed.

## A case

| Path in `cases/<id>/` | Purpose |
|---|---|
| `prompt.md` | What a user would report. The agent sees only this and the module (`prompt.vi.md` is the Vietnamese original) |
| `bug.patch` | Puts the bug into the correct module from `addons/` |
| `hidden/` | Tests the agent never sees |
| `wrong/*.patch` | Tempting fixes that must be rejected |
| `alt/*.patch` | Other valid fixes that must be accepted |
| `case.toml` | Which hidden tests must fail for the bug and for each wrong fix, and with what message |

`D1` is published with its solution because development cases are never scored.

## Validate the cases

No LLM involved. Each run gets a new database and must match `case.toml` exactly:

- the correct module passes, three times;
- the bug and every wrong fix fail the declared tests, by assertion and not by a crash;
- every alternative fix passes;
- every expected test really ran. Odoo exits with success even when it ran none.

Needs Python 3.11+, `git`, the PostgreSQL client tools, Odoo 19, and a PostgreSQL role that can create databases. Use a development server: `validate` creates and drops databases named `bench_<random>_*`.

```bash
export PGHOST=localhost PGUSER=odoo PGPASSWORD=odoo
python bench/bench.py validate --odoo "python /path/to/odoo/odoo-bin"
python bench/bench.py validate D1 --verbose   # one case, with the log of bad runs
```

## Run a model

Needs Docker, Python 3.11+, `git` and an Anthropic API key. The key stays in the harness and never enters a container.

```bash
pip install -r bench/requirements.txt
export ANTHROPIC_API_KEY=...
python bench/bench.py run D1 --model claude-sonnet-5-6
python bench/bench.py report
```

One attempt stops at 40 turns, 30 minutes or 1 USD (`--max-steps`, `--max-minutes`, `--max-usd`). Cost is checked after each turn, so the last turn can go over. Time is checked between model calls and commands.

1. The module with the bug is installed in a container that has Odoo, PostgreSQL and a shell, but no network, hidden tests or solution.
2. The model gets `prompt.md` and one tool, `run_command`.
3. Its files are copied out. `tests/` is ignored; links and changes that touch the test framework are rejected.
4. A new container installs those files with the regression and hidden tests.

`results/<time>/` keeps the transcript, patch, grading log and verdict of each attempt.

| Status | Meaning |
|---|---|
| `pass` | Every regression and hidden test passed |
| `wrong_fix` | A hidden test failed |
| `regression` | A test that worked before now fails |
| `install` | The module no longer installs |
| `incomplete` | The test run did not end normally |
| `limit` | Stopped by a limit, a refusal or a cut answer, whatever the files do |
| `rejected` | The files could not be graded |
| `infra` | API, Docker or harness trouble. Reported apart, never counted against the model |

Grading runs the model's code, so a model that deliberately forges test output could fool it. Read the passing patches before publishing numbers. CPU, memory and processes are limited, disk space is not.

`python bench/bench.py grade D1 --patch fix.diff` grades a patch without any model.
