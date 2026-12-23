# bench

Seeded bugs in small Odoo 19 modules, to measure how well an AI agent finds and fixes them. Hidden Odoo tests grade the fix.

**Status:** the case format and `validate` work, with one development case (`D1`). Running agents and scoring them is not implemented yet, so there are no results to report.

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
