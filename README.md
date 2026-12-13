# Odoo-Devtool

Developer tooling for **Odoo 19** that I use daily for local development: an in-browser debug HUD with SQL and N+1 metrics, one-click user switching, a safe-by-default setup for restored production databases, and a colored log monitor.

![Odoo](https://img.shields.io/badge/Odoo-19.0-714B67) ![License](https://img.shields.io/badge/license-LGPL--3-blue) ![Python](https://img.shields.io/badge/python-3.7%2B-3776AB)

## What's inside

| Path | What it is |
|---|---|
| [`local_debug/`](local_debug/) | Odoo addon: debug HUD, SQL console, fast login/switch, local DB neutralization |
| [`scripts/odoo_log_monitor.py`](scripts/odoo_log_monitor.py) | Tails `odoo.log` with colors and filters; can launch Odoo itself and auto-trim the log |
| [`scripts/run_odoo_w_monitor.bat`](scripts/run_odoo_w_monitor.bat) | Windows launcher: stops old Odoo processes, starts Odoo through the monitor in a new window |

## `local_debug` addon

> **Local development only.** It logs users in without a password and exposes a SQL console. Never install it on a production server.

### Highlights

- **Debug HUD under the navbar** – SQL query count, N+1 candidates, client time vs. server time (`X-Odoo-Duration-ms`), current model / view / search view / action, with shortcuts to View, Computed Arch, Fields, Filters…
- **N+1 detection** – groups repeated `SELECT` signatures with different params within one request; details stay in memory with a short TTL and load on demand.
- **Fast login & user switching** – auto login as a default user, user list on `/web/login`, switcher in the user menu, `debug=1` added automatically.
- **Safe restored databases** – reuses Odoo's neutralization and disables scheduled actions, so a production dump does not send emails or run crons on your laptop.
- **Runtime sync indicator** – shows `LIVE` / `RELOAD` when the server code or assets changed since the tab was opened.
- **Chatter toggle** – turn off chatter loading on form views (per browser) to focus on the view you are debugging.
- **SQL console** – run queries from the backend, admins only, only while `local_debug` is on.

### Install

1. Clone this repo and add it to `addons_path` (the `scripts/` folder has no `__manifest__.py`, so Odoo ignores it):
   ```ini
   addons_path = /path/to/odoo/addons,/path/to/Odoo-Devtool
   ```
2. Add the flags to `odoo.conf`:
   ```ini
   local_debug = True
   local_debug_localhost_only = True
   local_debug_default_uid = 2
   local_debug_auto = True
   local_debug_show_portal = False
   local_debug_allow_db_update = False
   local_debug_runtime_sync = True
   ; passwordless login & switching; set False on shared servers (staging)
   local_debug_switch = True
   ```
3. Install the module **Local Debug** from Apps (or `-i local_debug`).

Full feature and architecture notes: [`local_debug/README.md`](local_debug/README.md).

## Log monitor

```bash
# follow odoo.log, highlight ERROR / WARNING / CRITICAL (default)
python scripts/odoo_log_monitor.py odoo.log

# print current content only
python scripts/odoo_log_monitor.py odoo.log --no-follow

# choose what to highlight
python scripts/odoo_log_monitor.py odoo.log -p ERROR SQL WARNING

# start Odoo and watch its log in one terminal; trim the log when it exceeds 50 MB
python scripts/odoo_log_monitor.py odoo.log --cmd python odoo-bin -c odoo.conf
```

Run `python scripts/odoo_log_monitor.py -h` for all options.

On Windows, edit the variables at the top of `scripts/run_odoo_w_monitor.bat` (`ODOO_ROOT`, `DB`, `MODULE`, `DEV_MODE`) and double-click it.

## Compatibility

- `local_debug` targets **Odoo 19.0** and depends only on Community modules (`web`, `mail`, `html_editor`).
- Log monitor: Python 3.7+, standard library only.

## Contributing

Issues and pull requests are welcome. Please describe your Odoo version and include steps to reproduce.

## License

[LGPL-3.0](https://www.gnu.org/licenses/lgpl-3.0.html), as declared in the addon manifest.
