# odoo-agent-kit

Find repeated SQL queries while working in Odoo 19. The in-browser HUD shows request timings, query counts and potential N+1 patterns. A standalone log monitor highlights server events.

> Formerly `Odoo-Devtool`; old links redirect here.

![Odoo](https://img.shields.io/badge/Odoo-19.0-714B67) ![License](https://img.shields.io/badge/license-LGPL--3-blue)

## What's inside

| Path | What it is |
|---|---|
| [`odoo_devtools/`](odoo_devtools/) | Odoo addon: debug HUD, SQL console, fast login/switch, local DB neutralization |
| [`scripts/odoo_log_monitor.py`](scripts/odoo_log_monitor.py) | Tails `odoo.log` with colors and filters; can launch Odoo itself and optionally truncate the log |
| [`scripts/run_odoo_w_monitor.bat`](scripts/run_odoo_w_monitor.bat) | Windows launcher: starts Odoo through the monitor in a new window |

## Roadmap: AI agent layer

Planned, not implemented yet.

| Path | Goal |
|---|---|
| `mcp/` | MCP server so agents (Claude Code, Codex, ...) can read filtered logs, trace a request's SQL / N+1 queries and inspect views and models through `odoo_devtools` |
| `bench/` | Benchmark of seeded Odoo bugs (N+1, wrong compute dependencies, broken views, missing access rules). An agent diagnoses and fixes each one using the MCP tools; Odoo tests grade the result. Reports pass rate, steps and cost per model |
| `redteam/` | Attack cases such as prompt injection hidden in logs or record names, and privilege-escalation requests, measuring how well guardrails block them |

## `odoo_devtools` addon

> **Development only.** Local mode supports optional passwordless login and SQL. [Staging mode](odoo_devtools/README.md#staging) limits the HUD to administrators. Never deploy to production.

### Highlights

- **Debug HUD under the navbar** – SQL query count, N+1 candidates, client time vs. server time (`X-Odoo-Duration-ms`), current model / view / search view / action, with shortcuts to View, Computed Arch, Fields, Filters…
- **N+1 detection** – groups repeated `SELECT` signatures with different params within one request; details stay in memory with a short TTL and load on demand.
- **Fast login & user switching** – auto login as a default user, user list on `/web/login`, switcher in the user menu, `debug=1` added automatically.
- **Optional install hook** – neutralizes a named local database and disables scheduled actions on first install. Isolate restored databases before starting Odoo.
- **Runtime sync indicator** – shows `LIVE` / `RELOAD` when the server code or assets changed since the tab was opened.
- **Chatter toggle** – turn off chatter loading on form views (per browser) to focus on the view you are debugging.
- **SQL console** – run queries from the backend, admins only, only while `odoo_devtools` is on.

### Install

1. Clone this repo and add it to `addons_path` (folders without a `__manifest__.py`, such as `scripts/`, are ignored by Odoo):
   ```ini
   addons_path = /path/to/odoo/addons,/path/to/odoo-agent-kit
   ```
2. Add the flags to `odoo.conf`:
   ```ini
   http_interface = 127.0.0.1
   odoo_devtools = True
   odoo_devtools_mode = local
   odoo_devtools_database = my_dev_db
   odoo_devtools_neutralize = False
   odoo_devtools_allow_db_update = False
   odoo_devtools_runtime_sync = True
   odoo_devtools_auto = False
   odoo_devtools_show_portal = False
   odoo_devtools_switch = False
   ```

   Replace `my_dev_db` with the exact database name. Use a single-user machine without a reverse proxy. Keep local mode off shared networks. Version 19.0.2 requires this database setting even on upgrade. Passwordless login requires explicit `odoo_devtools_switch = True`. Keep it off unless you trust every local client.
3. Install the module **Odoo DevTools** from Apps (or `-i odoo_devtools`).

Full feature and architecture notes: [`odoo_devtools/README.md`](odoo_devtools/README.md).

## Log monitor

```bash
# follow odoo.log, highlight ERROR / WARNING / CRITICAL (default)
python scripts/odoo_log_monitor.py odoo.log

# print current content only
python scripts/odoo_log_monitor.py odoo.log --no-follow

# choose what to highlight
python scripts/odoo_log_monitor.py odoo.log -p ERROR SQL WARNING

# start Odoo and watch its log in one terminal (keeps existing logs by default)
python scripts/odoo_log_monitor.py odoo.log --cmd python odoo-bin -c odoo.conf
```

Run `python scripts/odoo_log_monitor.py -h` for all options.

On Windows, edit the variables at the top of `scripts/run_odoo_w_monitor.bat` (`ODOO_ROOT`, `DB`, `MODULE`, `DEV_MODE`) and double-click it.

## Compatibility

- `odoo_devtools` targets **Odoo 19.0** and depends only on Community modules (`web`, `mail`, `html_editor`).
- Log monitor: Python 3.7+, standard library only.

## Contributing

Issues and pull requests are welcome. Please describe your Odoo version and include steps to reproduce.

## License

[LGPL-3.0](https://www.gnu.org/licenses/lgpl-3.0.html), as declared in the addon manifest.
