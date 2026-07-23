# Curio — Developer Guide

A complete reference for developing, running, and deploying Curio.

> Curio is a **config-driven, multi-project data platform**. Each "project" is a
> folder of configuration (plus optional transform/dashboard code) that declares
> its tables, pipelines, and access rules. The generic platform reads that config
> and gives every project the same capabilities — ingest, edit, transform,
> visualize, export — without project-specific plumbing.

---

## 1. What it does

Curio lets a user work with multiple independent data projects through one UI:

- **Ingest** data from files (CSV / Excel) or an HTTP API into governed tables.
- **Edit** data in the browser with per-column permissions and validation.
- **Transform** raw tables into compiled outputs via a dependency-resolved pipeline.
- **Visualize** the results on a per-project dashboard.
- **Export** any curated table to CSV or Excel.

The defining idea: **behavior is declared, not coded.** A project turns a feature
on by declaring the relevant config key and off by omitting it. Adding a project
means adding a config folder and registering it — no changes to the platform.

Two worked examples ship with the code:
- **`project_alpha`** — a personnel roster (weekly multi-sheet Excel drop → merged
  master roster + enrichment). Demonstrates file ingestion and multi-table pipelines.
- **`precious_metals`** — a personal precious-metals portfolio tracker (hand-entered
  holdings + API-fetched spot prices → profit/loss). Demonstrates API integration,
  a custom dashboard, and unit conversion.

---

## 2. Architecture

Curio is layered, bottom-up, with a strict dependency direction: lower layers never
import upper ones.

```
                    ┌─────────────────────────────────────────────┐
  UI (two front-ends, same core)                                   │
    dash_app/        Dash UI  (dash_main.py → http://…:8050)        │
    app_pages/ + components/ + workflows/   Streamlit UI (main_app) │
                    └───────────────────┬─────────────────────────┘
                                        │
    projects/        per-project config + transforms + dashboard
                     (project_alpha, precious_metals, _template, …)
                                        │
    services/        DataRegistry · PipelineRunner ·
                     SecurityManagement · ProjectRegistrar
                                        │
    data_access/     db (engine) · extract (files) · api (HTTP) ·
                     load · table_manager
                                        │
    core/            validators · dashboard_data · edit_data ·
                     ingest_data · dag · contracts · exceptions
                                        │
    PostgreSQL
```

**Layer responsibilities**

| Layer | Holds | Rule |
|---|---|---|
| `core/` | Generic, UI-free logic: validation, aggregation, edit/ingest rules, DAG. | Bottom of the graph. Imports nothing from `services`/`projects`/UI. |
| `data_access/` | The I/O boundary: SQLAlchemy engine, file readers, the HTTP API client, low-level table writes. | Knows *how* to read/write, not *what*. |
| `services/` | Stateful services built on `data_access`: the data registry, pipeline runner, security, registrar. | The app talks to these, not to `data_access` directly. |
| `projects/` | Business configuration per project (`config.py`) + optional `transforms.py` / `dashboard.py`. | Where everything project-specific lives. |
| `dash_app/` | The Dash UI: shell, auth gate, pages, theme. | Reads services; never contains business rules. |
| `app_pages/`, `components/`, `workflows/` | The Streamlit UI (being phased out; see §5). | Same services underneath. |

**Registration.** `project_discovery.py` holds `ALL_PROJECTS`, a dict mapping a
stable project key → its imported `config` module. This is the single place a
project becomes visible to the platform.

---

## 3. The data model & pipeline

### Table kinds

- **Raw tables** — the entry point. Populated by ingest (files/API) or hand-editing.
  Column names are **lowercase** (`entity_id`, `spot_usd_per_oz`).
- **Compiled tables** — outputs of transforms. Column names are **UPPERCASE**
  canonical (`ENTITY_ID`, `MARKET_VALUE`). The casing changes at the raw→compiled
  boundary, where `harmonize_columns` / the transform runs.

> **Casing matters.** A compiled table's `SCHEMA_MAP` entry must match the transform
> output character-for-character. A lowercase declaration against an UPPERCASE table
> breaks validation and joins. (This was a real bug in `project_alpha`.)

Every table also gets an `updated_at` timestamp, stamped automatically by
`DataRegistry.save_asset()` and created by `sync` (as `TIMESTAMPTZ`). It is a
*system column* — not part of `SCHEMA_MAP`, always present on the physical table.

### The pipeline

`TRANSFORMATION_PIPELINES` in a project's config maps **output table → build spec**:

```python
TRANSFORMATION_PIPELINES = {
    "positions": {
        "depends_on": ["holdings_raw", "spot_prices_raw"],
        "function": build_positions,
    },
    "portfolio_summary": {
        "depends_on": ["positions"],
        "function": build_portfolio_summary,
    },
}
```

`PipelineRunner` (in `services/`) topologically sorts these by `depends_on` and runs
them in order. Key contract points:

- **Dependencies are passed by keyword.** The runner calls
  `function(**{table_name: dataframe})`, so each function's parameter names must
  match its `depends_on` table names exactly.
- A dependency table that doesn't exist yet is passed as an **empty DataFrame** —
  transforms must tolerate empty inputs on first run.
- A transform returns a single DataFrame (saved as the pipeline-key table) **or** a
  dict `{table_name: df}` to emit several tables at once.
- Outputs are always written with `load_mode="replace"` — a run rebuilds its tables
  from scratch. This is why enrichment/manual data must be carried forward *by the
  transform* (it reads its own previous output as a self-dependency), not left in
  the table.

---

## 4. A project's anatomy (the config contract)

Copy `projects/_template/` to start a new project — it documents every option
inline. The contract:

**Required** (enforced by `core/validators.validate_project_module`; `manage.py
validate` fails without them):

| Key | Meaning |
|---|---|
| `DISPLAY_NAME` | Human-readable name shown in the UI. |
| `SCHEMA_NAME` | Postgres schema. Keep the `settings.schema_suffix` so dev/staging don't write into prod. |
| `AVAILABLE_TASKS` | Which of `Ingest Data` / `Sync Data` / `Edit Data` / `Export Data` this project exposes. |
| `USER_EDITABLE_DATASETS` | Allowlist of tables the UI may write into. |
| `SCHEMA_MAP` | `{table: {column: dtype}}` — expected columns per table; drives validation + table creation. |
| `TRANSFORMATION_PIPELINES` | The pipeline (may be `{}`). |

**Optional** (absent = feature off — this is the on/off switch):

| Key | Effect when omitted |
|---|---|
| `PROJECT_REQUIRES_PASSWORD` / `PROJECT_PASSWORD_ENV_VAR` | No password gate. |
| `EXPORTABLE_ASSETS` | Nothing is exportable. |
| `SHEET_MAP` / `SHEET_HEADER_ROWS` | No multi-sheet Excel; every upload is single-table. |
| `STRING_COLUMNS` / `ROW_FILTERS` | pandas infers dtypes; all rows kept. |
| `MERGE_KEYS` | `upsert_archive` load mode not offered; Edit's uniqueness guard has nothing to check. |
| `ENRICHMENT_COLUMNS` | Nothing preserved across syncs. |
| `COLUMN_DROPDOWNS` / `EDITABLE_COLUMNS` | Grid columns are free-text / read-only. |
| `API_SOURCES` | Nothing to `fetch`. |
| `DASHBOARD` | Uses the built-in roster dashboard (blank for non-roster projects). |

> **Password values never live in config.** `PROJECT_PASSWORD_ENV_VAR` *names* the
> environment variable that holds the password; the value lives in `.env`.

---

## 5. The two front-ends

Curio is mid-conversion from Streamlit to Dash. Both run against the same
`services/`, so they show the same data.

| Workflow | Streamlit | Dash |
|---|---|---|
| Dashboard | `app_pages/dashboard.py` | `dash_app/pages/dashboard.py` ✅ |
| Ingest | `app_pages/ingest.py` | `dash_app/pages/ingest.py` ✅ |
| Edit | `app_pages/edit.py` | `dash_app/pages/edit.py` ✅ |
| Export | `app_pages/export.py` | `dash_app/pages/export.py` ✅ |
| Sync | `app_pages/sync.py` | **CLI only** (`manage.py sync` / `fetch` / `run-project`) |

**Dash specifics worth knowing** (`dash_app/`):
- Pages self-register via `dash.register_page` and are auto-discovered from
  `dash_app/pages/`. The sidebar is built from the page registry.
- The app is built around an explicit Flask server (`dash_app/server.py`) so project
  auth state can live in a **signed session cookie** (not a `dcc.Store`, which lives
  in the browser and could be forged).
- `suppress_callback_exceptions=True` — callbacks may target components that aren't
  currently mounted. **Every data callback re-checks authorization itself**
  (`auth.authorized_project`), because the shell's gate hides pages but does not stop
  their callbacks from firing.
- Shared visual theme is `assets/curio.css` (design tokens in `:root`) plus a
  registered Plotly template in `dash_app/theme.py` (Plotly can't read CSS).

### The Streamlit flow (`main_app.py`)

Streamlit **re-runs the entire script top-to-bottom on every interaction** (unlike
Dash, which renders once then reacts to callbacks). So `main()` runs in full on each
rerun, re-selecting the project and re-checking auth before any page renders. Only
two things persist between reruns: `st.session_state` (selected project, auth
status, form values) and `@st.cache_resource` (the service objects, built once per
process).

`main()` is a **security funnel** — top-to-bottom, cheapest-and-most-fundamental
check first, each step able to `return` or `st.stop()` to withhold everything below
it. Because the whole funnel replays on every interaction, access is re-proven
continuously; there is no "logged-in" shortcut that skips the checks.

| Gate (in order) | Enforces | If it fails |
|---|---|---|
| `get_shared_services()` | Builds/loads the three services (below), cached. | — (setup) |
| `render_environment_guard()` | Deploy config is safe (`validate_environment_safety`): no localhost DB, no placeholder password, `CURIO_SECRET_KEY` ≥32 chars, no `DEBUG` logging in prod. | `st.stop()` — the entire rerun halts. |
| sidebar project select | A project is chosen and `security.can_access_project()` passes. | `st.info` / `st.error` + `return`. |
| `reset_project_auth_on_change()` | Switching projects drops the new one's unlock — auth never leaks across projects. | — (idempotent) |
| `ensure_project_password_authentication()` | The project password (if required) is verified with `secrets.compare_digest` (constant-time). | Renders the prompt + `return`. |
| `st.navigation(pages).run()` | Dispatches to the active page — reached only after every gate passes. | — |

**The three shared services** — built once by `get_shared_services()` and cached
with `@st.cache_resource`, so the database engine is created once per process, not
rebuilt on every rerun:

| Service | Role | Key detail |
|---|---|---|
| `SecurityManagement` | The **"may I?"** authority. | Pure boolean checks, no UI or DB: `can_access_project`, `can_run_task`, `can_upload_dataset`, `can_export_dataset`, `validate_project_password` (constant-time), `validate_environment_safety`. Stateless — reads config + env vars. |
| `DataRegistry` | The **"read/write tables"** authority. | `__init__` creates the SQLAlchemy engine — the pooled connection the caching exists to protect. `get_asset` · `save_asset` · `upsert_with_archive` · `ensure_all_physical_tables_exist`. The only component that touches table data. |
| `PipelineRunner` | The **"compute derived tables"** authority. | Topologically sorts `TRANSFORMATION_PIPELINES` (Kahn's algorithm), runs transforms in dependency order passing each its inputs by keyword, saves outputs with `replace`. Holds its own `DataRegistry`. |

Pages are **thin**: `app_pages/<page>.py` calls `get_page_context()`
(`app_pages/context.py`) to pull the cached services + the active project from
session state, then delegates to `run_<x>_workflow(...)` in `workflows/`. The
workflow does the real work — wiring `components/` (widgets) + `core/` (rules) +
`DataRegistry`.

The Streamlit UI is three folders that mirror the Dash UI's single `dash_app/`:

| Folder | Owns |
|---|---|
| `app_pages/` | One thin page module each — fetch context, delegate to a workflow. |
| `components/` | Reusable Streamlit widgets: project selector, auth gate, file uploader, data editor, exporter, theme, messages. |
| `workflows/` | Orchestration: `ingest`, `edit`, `export`, `sync` — wires components + core + services into one flow. |

Below the UI the path is identical to Dash: **UI → Security → Services → data_access
→ PostgreSQL**. Only the top layer differs.

```
main_app.py  (re-runs on EVERY interaction)
└─ main()  ── the gate
   ├─ get_shared_services()          Security · DataRegistry · PipelineRunner (cached)
   ├─ render_environment_guard()     st.stop() if unsafe
   ├─ sidebar: select project        + security.can_access_project()
   ├─ ensure_project_password_authentication()
   └─ st.navigation(pages).run()  ─► app_pages/<page>.py :: page()
                                        ├─ get_page_context()      services + project
                                        └─ run_<x>_workflow(...)    workflows/<x>.py
                                              └─ components/ + core/ + DataRegistry → DB
```

---

## 6. Running it

All commands run **from the repo root** using the **virtualenv's Python**
(`.\.venv\Scripts\python.exe` on Windows; `./.venv/bin/python` on macOS/Linux).
Activating the venv (`.\.venv\Scripts\Activate.ps1`) lets you drop the path and use
bare `python`.

### The app (leave running)

```powershell
python dash_main.py            # Dash UI  → http://127.0.0.1:8050
python -m streamlit run main_app.py   # Streamlit UI (legacy)
```

`dash_main.py` runs Flask's **dev server** (debug reloader on in dev). Do **not**
use it in production — see §9.

### The CLI (`manage.py`)

| Command | What it does |
|---|---|
| `python manage.py list-projects` | List registered projects. |
| `python manage.py validate` | Check every project config exposes the required attributes. |
| `python manage.py sync` | Validate configs, then create any missing schemas/tables. Safe to re-run — creates only what's missing. |
| `python manage.py fetch <project>` | Pull the project's `API_SOURCES`, validate, and append (e.g. spot prices). One HTTP call per source. |
| `python manage.py run-project <project>` | Run the project's pipelines (rebuild compiled tables). |
| `python manage.py run-all` | Run pipelines for every project. |
| `python manage.py show-project <project>` | Print a project's config summary. |

### The everyday loop (data → dashboard)

The dashboard is a **snapshot computed by the pipeline** — nothing recomputes
automatically. After any input change, rebuild:

```powershell
python manage.py fetch precious_metals        # get fresh prices (once/day)
python manage.py run-project precious_metals  # recompute market value / P&L
# then reload the browser
```

**Rule of thumb:** `run-project` is the recompute. Run it after editing data or
fetching, then refresh.

---

## 7. Worked example: `precious_metals`

A personal metals tracker, and the fullest example of the platform's features.

**Data model**

| Table | Origin | Notes |
|---|---|---|
| `holdings_raw` | Hand-entered (Edit Data) | One row per purchase (a "lot"): `PURCHASE_ID`, `METAL`, `DESCRIPTION`, `UNIT_WEIGHT` + `WEIGHT_UNIT` (oz/g), `QTY`, `PURCHASE_TOTAL`, `PURCHASE_DATE`. |
| `spot_prices_raw` | API fetch (append) | Price history — one row per metal per fetch. |
| `positions` | Transform | Each lot valued at latest spot: `TOTAL_WEIGHT_OZ`, `MARKET_VALUE`, `UNREALIZED_PNL`, `PNL_PCT`. |
| `portfolio_summary` | Transform | Per-metal rollup. |

**Key mechanics**
- **API client** (`data_access/api.py`) is provider-agnostic — endpoint, auth
  param, symbol map, and inversion flag all come from `API_SOURCES`. Configured for
  MetalpriceAPI (free tier: ~100 req/month, daily). `invert_rates: True` because
  `base=USD` returns ounce-per-USD; a plausibility guard refuses implausible prices.
- **Unit conversion** — `UNIT_WEIGHT`/`WEIGHT_UNIT` lets you enter grams or ounces;
  the transform converts to troy ounces (1 troy oz = 31.1034768 g) since spot is
  priced per troy oz.
- **Custom dashboard** (`projects/precious_metals/dashboard.py`) via the `DASHBOARD`
  config hook: KPI cards, a diverging P&L-by-metal bar (colored by sign, not by
  metal), a weight-by-metal bar, and a portfolio-value-over-time line.
- **No file ingestion** — `AVAILABLE_TASKS` omits `Ingest Data`; holdings are hand-
  entered, spot arrives by API.

**Daily use**: enter/adjust holdings in Edit Data → `fetch` → `run-project` → reload.

---

## 8. Configuration & secrets

All runtime config comes from environment variables, loaded from `.env` (via
`python-dotenv`) into `settings.py`. Copy `.env.example` to `.env` and fill in:

| Variable | Purpose |
|---|---|
| `APP_ENV` | `dev` / `test` / `staging` / `prod`. Drives the schema suffix and safety checks. |
| `LOG_LEVEL` | `INFO` in prod; `DEBUG` only in dev. |
| `DB_HOST` / `DB_PORT` / `DB_NAME` / `DB_USER` / `DB_PASSWORD` | PostgreSQL connection. |
| `CURIO_SECRET_KEY` | Signs the Flask session cookie that carries project auth. Required (≥32 chars) outside dev. Generate: `python -c "import secrets; print(secrets.token_urlsafe(32))"`. |
| `<PROJECT>_PASSWORD` | Per-project unlock password (named by each project's `PROJECT_PASSWORD_ENV_VAR`). |

- **`.env` is gitignored** — never commit real credentials. Config files name the
  env vars; the values live only in `.env`.
- **Schema isolation**: `SCHEMA_NAME` includes `settings.schema_suffix` (`_dev`,
  `_staging`; empty in prod), so environments never write into each other's data.

---

## 9. Deployment for a customer

Curio needs **Python + PostgreSQL**. The Dash app is a standard WSGI app
(`dash_app/server.py` exposes `server`, the Flask/WSGI callable).

**Steps**

1. **Provision Postgres** (managed or self-hosted). Create a database and a role
   with a strong password. Do *not* reuse `localhost`/`postgres`/placeholder
   credentials — the startup safety gate blocks these in staging/prod.
2. **Configure `.env`** on the server:
   - `APP_ENV=prod` (or `staging`)
   - real `DB_HOST` (not localhost), `DB_NAME`, `DB_USER`, strong `DB_PASSWORD`
   - `CURIO_SECRET_KEY` = a persistent 32+ char secret
   - `LOG_LEVEL=INFO`
   - each project's password env var
3. **Install**: `pip install -r requirements.txt` (in a virtualenv).
4. **Create tables**: `python manage.py sync`.
5. **Serve via a production WSGI server**, pointing at `dash_app.server:server`
   (not `dash_main.py`, whose dev reloader/debugger must never be exposed):
   - Linux: `gunicorn dash_app.server:server -b 0.0.0.0:8050 --workers 4`
   - Windows: `waitress-serve --port=8050 dash_app.server:server`
     *(add `gunicorn`/`waitress` to requirements for the target platform)*
6. **Front with a reverse proxy + HTTPS** (nginx/Caddy). The session cookie is set
   `Secure` in production-like environments, so the app must be served over HTTPS or
   auth cookies won't be sent.
7. **Schedule API fetches** (if the project has `API_SOURCES`): a daily cron
   (Linux) or Task Scheduler job (Windows) running
   `python manage.py fetch <project> && python manage.py run-project <project>`.

**The startup safety gate.** `SecurityManagement.validate_environment_safety()`
runs on every page load and refuses to serve pages in staging/prod when it finds:
localhost DB, placeholder/default DB password, missing/short `CURIO_SECRET_KEY`, or
`DEBUG` logging. Treat its messages as a deploy checklist.

`requirements.txt` includes `rsconnect-python`, so **Posit Connect** is a supported
one-command target if the customer uses it.

---

## 10. Testing

`pytest` with markers (`unit`, `integration`, `smoke`). Test paths: `tests/` and
`projects/`.

```powershell
python -m pytest -q                    # everything
python -m pytest -q -m "not integration"   # skip DB-dependent tests (fast, ~63 tests)
python -m pytest -q -m smoke           # wiring/import checks
```

- `-m "not integration"` is the default fast loop — no database required.
- Integration tests need a live database.
- **Verification that needs DB writes must patch the registry with `unittest.mock`
  or use a throwaway table — never write to a real project table.** (See §11.)

See `TESTING_GUIDE.md` for details.

---

## 11. Known issues & gotchas

Hard-won specifics that will save time:

- **`project_beta` is an unregistered stub.** It's an incomplete example missing
  required config attributes; it's deliberately left out of `project_discovery.py`
  so it can't break `manage.py sync`/`validate`. Don't re-register it until its
  config is filled in.
- **`manage.py sync` fail-fasts on the first invalid config.** One broken project
  blocks the whole command (that's why beta is unregistered). Hardening `sync` to
  skip-and-warn is a possible future improvement.
- **Grid-edited numeric values save as text.** Dash AG Grid sends edited cell
  values as strings, so numeric columns (`QTY`, `PURCHASE_TOTAL`, `UNIT_WEIGHT`)
  land in the DB as text. Transforms coerce with `pd.to_numeric`, so the math is
  correct, but the raw column dtype isn't numeric. A save-time coercion in the Edit
  page is the clean fix if pristine dtypes matter.
- **AG Grid select-editor values must be strings.** Numeric dropdown values crash
  the editor (`i is not iterable`). Dropdown lists in `COLUMN_DROPDOWNS` are strings.
- **Excel export strips timezone.** openpyxl can't write tz-aware datetimes, and
  every table has a tz-aware `updated_at`. The Export page converts datetime columns
  to tz-naive (UTC) on the Excel path only.
- **Editing needs a double-click** in the Dash Edit grid (AG Grid default), and a
  column with no `EDITABLE_COLUMNS` entry is read-only by design (the page says so).
- **`fetch` counts against API quota even on a failed save** — the request is made
  before the DB write.
- **Never use the live database as a test fixture.** Running
  `save_asset(replace)` / `TRUNCATE` / `DROP` against a real project table for
  testing destroys user data. Mock the registry or use scratch objects.

---

## 12. File map (quick reference)

### What belongs where

Where a new file goes follows the dependency direction: the more generic and
reusable it is (and the fewer things it depends on), the lower in the stack it
lives. This table is the "where do I put this?" guide; the tree after it lists
what's actually there today.

| Folder | What it contains | Example future additions |
|---|---|---|
| `core/` | UI-free, DB-free **generic logic** — pure functions/classes reusable across every project (validation, aggregation, rules, the DAG). Bottom of the graph; imports nothing above it. | `core/anomaly.py` (generic outlier detection), `core/dedup.py`, `core/schema_diff.py` |
| `data_access/` | The **I/O boundary** — one module per external system Curio reads or writes (a database, files, an HTTP API). Knows wire protocols, not business meaning. | `data_access/s3.py` (cloud object store), `data_access/sftp.py`, `data_access/bigquery.py` (an alternate DB backend) |
| `services/` | Stateful **orchestration services** built on `data_access` + `core`, called by the UIs and the CLI. One class per capability. | `services/notification_service.py` (alerts), `services/audit_log.py`, `services/scheduler.py` |
| `projects/` | One folder per **business domain**: `config.py` (required) + optional `transforms.py`, `dashboard.py`, `tests/`. All project-specific behavior lives here. | a new `projects/<name>/`; within a project, its own `dashboard.py` or a `tests/` folder |
| `transforms/` | Reusable, **generic transform *helpers*** — small composable DataFrame functions shared across projects (e.g. `clean_columns`). Distinct from project-specific `projects/*/transforms.py`. | `transforms/dates.py` (shared date parsing), `transforms/dedup.py`; flesh out the empty `registry.py` |
| `dash_app/` | The **Dash UI**: server, shell/layout, theme, auth, and `pages/` (one module per page). Dash-specific presentation only. | `dash_app/pages/sync.py` (port the Sync workflow), `dash_app/components/` (extracted shared Dash widgets) |
| `assets/` | **Static files Dash serves automatically** — CSS, fonts, images. | `assets/logo.svg`, `assets/fonts/`, an additional stylesheet |
| `app_pages/` · `components/` · `workflows/` | The **Streamlit UI** (legacy, being phased out): thin pages, reusable widgets, workflow orchestration. | New files unlikely — the Streamlit UI is being retired; new UI work goes to `dash_app/`. |
| `tests/` | The **pytest suite** (unit / integration / smoke) + `conftest.py`. Project-specific tests may also live under `projects/*/tests/`. | `tests/test_api.py`, `tests/test_edit_data.py`, integration tests |

### What's there today

```
dash_main.py              Dash entrypoint (dev server; WSGI = dash_app.server:server)
main_app.py               Streamlit entrypoint (legacy UI)
manage.py                 CLI: list-projects, validate, sync, fetch, run-project, run-all, show-project
project_discovery.py      ALL_PROJECTS registry
settings.py               Env-driven settings (loads .env)

core/
  validators.py           Column/schema validation, casing normalization
  dashboard_data.py       Shared dashboard aggregation (both UIs)
  edit_data.py            Editable-column rules, change summary, merge-key guard
  ingest_data.py          (shared ingest helpers)
  dag.py / contracts.py / exceptions.py / logging_config.py

data_access/
  db.py                   SQLAlchemy engine (from settings)
  extract.py              CSV/Excel readers
  api.py                  Generic HTTP fetch client (API_SOURCES-driven)
  load.py                 Low-level DataFrame → table writes
  table_manager.py        Schema/table create/exists/truncate/drop

services/
  data_registry.py        get_asset / save_asset / upsert_with_archive / table creation
  pipeline_runner.py      Topo-sorts and runs TRANSFORMATION_PIPELINES
  security_management.py  Access checks + validate_environment_safety
  project_registrar.py    Per-project validation/metadata

dash_app/
  server.py               Flask + Dash app object, session config
  layout.py               Shell: sidebar, auth gate, dashboard dispatcher, nav
  theme.py                Chart theme constants + registered Plotly template
  auth.py                 Project password gate (Flask session)
  pages/                  dashboard.py · ingest.py · edit.py · export.py
  assets/curio.css        Design-token stylesheet (loaded automatically)

projects/
  _template/              Copy-me starting point (every config option documented)
  project_alpha/          Roster example (config + transforms)
  precious_metals/        Metals tracker (config + transforms + dashboard)

app_pages/ components/ workflows/   Streamlit UI (being phased out)
```

---

*Curio is config-driven: to extend it, add a project folder and register it —
the platform does the rest.*
