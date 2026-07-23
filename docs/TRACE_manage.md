# Annotated Source Trace — `manage.py`

> Symbol-by-symbol trace of the CLI control panel. Same format as the other
> `TRACE_*.md` files. Low-altitude companion to `DEVELOPER.md` §6 (running it) &
> §9 (deployment / scheduling).

## Overview

`manage.py` is the **command-line control panel** — the third way to drive the
platform, beside the Streamlit and Dash UIs. It's a [Typer](https://typer.tiangolo.com)
app exposing operational commands: `list-projects`, `fetch`, `validate`, `sync`,
`run-project`, `run-all`, `show-project`.

Its design rule is the same as everything else: **it calls services, it does not
contain logic.** No transforms, no schema definitions, no business rules, no UI. Each
command is a thin orchestration over the services already traced — which makes this
file the best single place to see them **wired together**:

- `fetch` → `data_access/api.py` + `core/validators` + `DataRegistry`
- `validate` / `sync` → `ProjectRegistrar` + `DataRegistry`
- `run-project` / `run-all` → `PipelineRunner`

It is also the **scheduler entrypoint**: a cron/Task Scheduler job runs `fetch` then
`run-project`/`run-all`.

---

# Section 1 — Docstring (lines 1–30)

- **What:** states purpose (operational interface), the usage examples, and the
  **"Important design rule"** — `manage.py` calls services and must not contain
  transform logic, schema definitions, project business rules, or UI code.
- **Why it matters:** it's the same layering discipline as the services — the CLI is a
  *caller*, never a place where domain logic accretes.

---

# Section 2 — Imports & the Typer app (lines 32–46)

```python
import os
import typer
from project_discovery import ALL_PROJECTS
from data_access.db import get_engine
from services.project_registrar import ProjectRegistrar
from services.data_registry import DataRegistry
from services.pipeline_runner import PipelineRunner

app = typer.Typer(help="CLI management tool for the generic multi-project data platform.")
```

- **`ALL_PROJECTS`:** the registry — every command iterates or looks up projects here.
- **`get_engine`, `ProjectRegistrar`, `DataRegistry`, `PipelineRunner`:** the services
  the commands orchestrate. `SecurityManagement` is **not** imported — access gating is
  a UI concern; the CLI assumes an operator already has shell access.
- **`app = typer.Typer(...)`:** the command registry. Functions decorated with
  `@app.command()` become subcommands; `app()` (line 420) dispatches based on argv.

---

# Section 3 — `list-projects` (lines 49–72)

```python
@app.command("list-projects")
def list_projects(): ...
```

- **What:** prints every registered project with its `DISPLAY_NAME` and `SCHEMA_NAME`.
- **Why useful:** confirms `project_discovery.py` is wired, and tells operators the
  exact internal key to pass to other commands. Empty registry → a yellow notice and
  `Exit(0)` (not an error).
- **Note:** the explicit name `"list-projects"` overrides Typer's default (which would
  turn `list_projects` into `list-projects` anyway, but the explicit form is stated).

---

# Section 4 — `fetch` (lines 75–164)

The API-ingest command — the single richest one, and the clearest example of the
"same gate as an upload" principle.

```python
@app.command()
def fetch(project_name: str, table: str = typer.Option(None, ...)):
    from data_access.api import fetch_spot_source, ApiFetchError
    from core.validators import normalize_columns_to_schema, validate_dataframe_columns
    project_module = ALL_PROJECTS.get(project_name) or Exit(1)
    sources = getattr(project_module, "API_SOURCES", {}) or Exit(0)
    registry = DataRegistry(all_projects=ALL_PROJECTS)
    for target_table, source_config in sources.items():
        if table and target_table != table: continue
        api_key = os.getenv(source_config.get("auth_env_var", ""), "").strip()
        df = fetch_spot_source(source_config, api_key)          # ApiFetchError → Exit(1)
        expected = schema_map.get(target_table, {})
        if expected:
            df = normalize_columns_to_schema(df, expected)
            validate_dataframe_columns(df, expected)            # fail → Exit(1)
        load_mode = source_config.get("load_mode", "append")
        registry.save_asset(schema_name, target_table, df, load_mode)
```

- **The full ingest path in one command:** read the API key from the env var each
  source *names* (`auth_env_var` — never stored in config) → `fetch_spot_source` (see
  the `api.py` trace) → **normalize casing + validate against `SCHEMA_MAP`** (the exact
  same `core.validators` gate an uploaded file passes) → `save_asset` with the source's
  `load_mode` (`"append"` for price history).
- **`--table` option:** fetch just one target table instead of all `API_SOURCES`; an
  unknown table name after the loop → yellow notice + `Exit(1)`.
- **One API call, many metals (docstring):** for `precious_metals`, the single
  `spot_prices_raw` source makes **one** `requests.get` to MetalpriceAPI's `/latest`;
  `base=USD` returns the whole rates dict, and `symbol_map` (XAU→Gold, XAG→Silver) reads
  each metal out of that one response — **no per-metal call**.
- **Lazy imports (line 100–101):** `api`/`validators` are imported *inside* the command
  so the CLI starts fast for commands that don't need them.
- **Why this is the scheduler's job:** the UI fetch button is a manual override of this
  same path; a cron job runs `fetch` unattended.

---

# Section 5 — `validate` (lines 167–200)

```python
engine = get_engine()
for project_name, project_module in ALL_PROJECTS.items():
    registrar = ProjectRegistrar(project_name, project_module, engine)
    registrar.validate_project_config()
```

- **What:** loops every project and calls `ProjectRegistrar.validate_project_config()`,
  which checks each config exposes the required attributes. **Fails fast** on the first
  bad config — which is why an unfinished project (like the unregistered `project_beta`)
  must stay out of `ALL_PROJECTS`.
- **Why build an engine it may not use (lines 184–187):** the registrar's signature
  takes an engine for consistency/future DB-backed validation, even though today's
  checks don't need it.

---

# Section 6 — `sync` (lines 203–262)

The three-step platform setup — the command `DEVELOPER.md` §6 leans on.

```
Step 1/3  validate every project config          (ProjectRegistrar.validate_project_config)
Step 2/3  register project metadata              (ProjectRegistrar.register_project_metadata — placeholder)
Step 3/3  ensure physical schemas/tables exist   (DataRegistry.ensure_all_physical_tables_exist)
```

- **Step 1** repeats `validate` — nothing is created until every config is valid.
- **Step 2** is a **placeholder** hook (metadata/lineage/registry tables are future
  growth) — it runs but currently does little.
- **Step 3** is where tables actually appear: `ensure_all_physical_tables_exist` creates
  each missing `SCHEMA_MAP` table (see the `data_registry` trace §4). Idempotent — safe
  to re-run; creates only what's missing.
- **When to run:** first-time setup, after adding tables to a `SCHEMA_MAP`, or after
  adding a project.

---

# Section 7 — `run-project` & `run-all` (lines 265–378)

The pipeline-execution commands — thin drivers over `PipelineRunner`.

## `run-project <project_name>` (lines 265–336)

```python
target_asset_ids = list(project_module.TRANSFORMATION_PIPELINES.keys())   # all outputs
pipeline_runner = PipelineRunner(all_projects=ALL_PROJECTS)
build_plan = pipeline_runner.get_build_plan(target_asset_ids=target_asset_ids)
pipeline_runner.execute_build_plan(build_plan)
```

- **What:** gathers **all** of one project's pipeline output keys, asks the runner to
  topologically order them (`get_build_plan`), then executes (`execute_build_plan`).
  This is the two-phase runner (see the `pipeline_runner` trace) driven from the CLI.
- **Guards:** unregistered project → red error + `Exit(1)`; no pipelines defined →
  yellow notice + `Exit(0)`.

## `run-all` (lines 339–378)

- **What:** the same, looped over **every** project — the batch/scheduler refresh.
  Projects with no pipelines are skipped with a notice.
- **Caution (docstring):** heavy + light projects in one `run-all` may eventually want
  per-project scheduling instead.

---

# Section 8 — `show-project <project_name>` (lines 381–417)

```python
typer.echo(... DISPLAY_NAME, SCHEMA_NAME, AVAILABLE_TASKS, USER_EDITABLE_DATASETS ...)
for table_name in project_module.SCHEMA_MAP.keys(): ...
for output_name, pipeline_def in project_module.TRANSFORMATION_PIPELINES.items():
    depends_on = pipeline_def.get("depends_on", [])
    function_name = getattr(pipeline_def.get("function"), "__name__", "unknown_function")
```

- **What:** prints a project's full wiring — identity, tasks, editable datasets,
  `SCHEMA_MAP` tables, and each pipeline's `depends_on` + transform function name.
- **Why useful:** debugging "how is this project wired?" without opening `config.py` —
  it reads the same attributes the services read, including introspecting each
  pipeline's `function.__name__`.

---

# Section 9 — Entry point (lines 419–420)

```python
if __name__ == "__main__":
    app()
```

- **What:** `python manage.py <command> [args]` → Typer parses argv and dispatches to
  the matching `@app.command`. Nothing runs on import.

---

# Appendix A — Command → services map

| Command | Orchestrates | Reads config |
|---|---|---|
| `list-projects` | — | `DISPLAY_NAME`, `SCHEMA_NAME` |
| `fetch` | `api.fetch_spot_source` · `core.validators` · `DataRegistry.save_asset` | `API_SOURCES`, `SCHEMA_MAP` |
| `validate` | `ProjectRegistrar.validate_project_config` | required attrs |
| `sync` | `ProjectRegistrar` (×2) · `DataRegistry.ensure_all_physical_tables_exist` | `SCHEMA_MAP` |
| `run-project` | `PipelineRunner.get_build_plan` + `execute_build_plan` | `TRANSFORMATION_PIPELINES` |
| `run-all` | same, per project | `TRANSFORMATION_PIPELINES` |
| `show-project` | — (introspection) | most config keys |

# Appendix B — The everyday operational loop

```
python manage.py fetch precious_metals        # pull fresh spot prices (append)
python manage.py run-project precious_metals   # rebuild positions / P&L
# then reload the dashboard
```

`fetch` and `run-project` are the two halves of a scheduled refresh; `sync` is
setup-time; `validate`/`show-project`/`list-projects` are inspection. All of them are
**thin** — the work lives in the services this file calls.

*Trust the symbol names over the line numbers if the file has moved.*
