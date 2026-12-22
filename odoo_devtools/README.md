# Odoo DevTools

Development and staging debug helpers for Odoo 19 development.

This README is the single source of truth for the module.

## Purpose

- Speed up daily local debug flows
- Reduce accidental side effects after restoring real databases to a dev machine
- Surface technical context directly in the backend UI
- Help inspect view-load performance quickly

## Configuration

Add these flags to `odoo.conf`:

```ini
; ### ODOO DEVTOOLS ###
http_interface = 127.0.0.1
odoo_devtools = True
odoo_devtools_mode = local
odoo_devtools_database = my_dev_db
odoo_devtools_neutralize = False
odoo_devtools_allow_db_update = False
odoo_devtools_runtime_sync = True
```


The SQL console is available to administrators (`base.group_system`) only, and only while `odoo_devtools` is on.

Replace `my_dev_db` with the exact database name. Use local mode on an isolated, single-user machine without a reverse proxy. After the first local login the backend redirect enables `debug=1`.

## Support sessions

Version 19.0.3 removes auto-login and the passwordless switch endpoint. Upgrade the addon before serving requests so Odoo removes its previous login view. The old flags are ignored.

1. Set the mode and exact database above. Assign a trusted operator one scope under Support Account Switching (Portal, Internal, or All). Session managers have database-wide audit access across all companies. Assign that permission only to trusted administrators.
2. Sign in normally. Open **Switch Account for Support** from the user menu. The target must be active and within the operator's companies. Protected administrators and other operators are excluded. Internal targets must have a subset of the operator's groups. The target's own contact profile is protected during the session.
3. Use **Return to Original Account** in the banner or menu. A session expires after 30 minutes and a manager can revoke it from **Support Sessions**. Business records retain the target as author. The support audit records the operator separately.

When another provider registers `impersonate.log`, the built-in switch is disabled. Existing grants and groups belong to that provider.

## Staging

On a private staging instance use these settings with the exact database name.

```ini
odoo_devtools = True
odoo_devtools_mode = staging
odoo_devtools_database = my_staging_db
```

Only authenticated Settings administrators see the HUD. The SQL console, probe and install-time neutralization stay disabled even if their flags are set. HUD access follows the effective user. Query counts work across workers, but trace details are held in memory on the worker that served the request.

## Current Features

### Local DB safety

- Before starting a restored database, isolate outbound traffic and run `odoo-bin neutralize -d my_dev_db` with the appropriate config.
- Only a fresh install with `odoo_devtools_neutralize = True` on the named database runs the hook. It records previously active cron IDs in `odoo_devtools.disabled_cron_ids`. Upgrades leave scheduled actions alone. Keep a backup to reverse other neutralization changes.

### SQL console

Administrators can run one cursor-compatible query at a time. The default uses a separate read-only transaction with a five-second statement timeout and returns up to 500 rows. Embedded semicolons are rejected. Use a restricted PostgreSQL account. Read-only transactions do not isolate all function side effects. Enabling `odoo_devtools_allow_db_update` commits statements independently of the Odoo request.

### Session payload and runtime context

- Injects `odoo_devtools` into frontend session payloads
- Exposes:
  - `enabled`
  - `current_debug`
  - `dev_mode`
  - `runtime_token`
  - `assets_token`

### Webclient HUD

- Shows a dedicated debug strip below the navbar
- Surfaces:
  - SQL queries
  - N+1 query candidates
  - `Client`
  - `Server`
  - Model
  - View
  - Search view
  - Action
- Supports quick access to core debug actions such as View, Computed Arch, SearchView, Model, Action, Fields, and Filters

### Runtime sync awareness

- Compares the current tab runtime token and assets token with the active backend state
- Shows `LIVE` or `RELOAD` so the tab state is obvious
- Can be disabled using `odoo_devtools_runtime_sync = False` in `odoo.conf`, which completely disables background polling and hides the live status indicator dot on the HUD

### Local chatter toggle

- Adds a `Chatter` chip to the HUD
- `Chatter: Off` disables automatic chatter loading for form views in the current browser
- The state is stored in browser `localStorage`
- Toggling the chip updates the preference immediately on the HUD
- The new preference applies to the next form views opened in the tab
- The current view is not reloaded just because the toggle changed
- When disabled, chatter is not mounted and does not fetch thread data

## Technical Architecture

### Backend

- `controllers/debug_login.py`
  Payload, runtime, and view-info endpoints
- `models/debug_login_service.py`
  Shared service for the HUD, snapshot, payload and runtime
- `models/ir_http.py`
  Session payload injection, response headers for metrics/runtime tracking, and lightweight N+1 query candidate tracing
- `query_trace.py`
  Per-request SQL signature grouping and short-lived in-memory trace storage
- `__init__.py`
  Local neutralization hook

### Frontend

- `static/src/webclient/webclient_patch.js`
  Thin `WebClient` entry patch
- `static/src/webclient/webclient_patch_perf.js`
  Fetch/XHR interception and request-burst metrics
- `static/src/webclient/webclient_patch_runtime.js`
  Runtime sync helpers
- `static/src/webclient/webclient_patch_view_info.js`
  View/search-view/action context helpers
- `static/src/webclient/webclient_patch_actions.js`
  Copy/open/debug actions and local HUD toggles
- `static/src/webclient/webclient_patch_chatter.js`
  Local-only chatter suppression for form views
- `static/src/core/debug/view_patch.js`
  Pushes controller/view info into the bus when views update
- `static/src/odoo_devtools_hud/*`
  HUD templates and styles

## Metric Semantics

### N+1

- Detects repeated `SELECT` query signatures with distinct params in the same request
- Uses a lightweight `query_hooks` collector and avoids formatting full SQL by default
- Shows only a count on the HUD unless suspicious groups are found
- Detail is stored in memory with a short TTL and loaded only when requested
- The debug controls include an `N+1` probe button that runs repeated ORM `search_count` calls for local validation

### Client

- Browser-side elapsed time for the tracked request burst
- Live counter while the request burst is pending

### Server

- Sum of backend duration values returned through `X-Odoo-Duration-ms`
- Final value only
- Never shown as a fake live counter

### Pending behavior

- While loading, the metric chip shows a loading state
- `Server` uses `...` until the real value is available

## Known Limitations

- Metrics depend on custom backend headers
- Some UI-only interactions do not create new requests, so they are outside the current metric scope
- The chatter toggle is intentionally local-only and browser-specific
- When chatter is disabled, attachment preview and other mail-driven form extras are also skipped with it

## Safety Notes

- This module is for local development and private staging
- It is not intended as a production feature set
- Local-only behaviors should stay scoped to local environments

## Roadmap

1. Keep the split webclient architecture easy to extend
2. Preserve one canonical README only
3. Keep metric labels technically honest
4. Refine local-only UX only when it does not distort semantics
