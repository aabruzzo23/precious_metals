# Data Nexus - Architecture Reference Guide

> Complete call pathways, responsibilities, and data flows from entry to exit.

---

## Table of Contents

1. [Application Startup](#1-application-startup)
2. [Workflow Call Pathways](#2-workflow-call-pathways)
3. [Service Layer](#3-service-layer)
4. [Data Access Layer](#4-data-access-layer)
5. [Component Layer](#5-component-layer)
6. [Pages Layer](#6-pages-layer)
7. [Validation & Error Handling](#7-validation--error-handling)
8. [Project Configuration Contract](#8-project-configuration-contract)
9. [ELT Pipeline Pattern](#9-elt-pipeline-pattern)
10. [Session State Keys](#10-session-state-keys)
11. [Data Flow Paths](#11-data-flow-paths)
12. [Dependency Graph](#12-dependency-graph)
13. [File Responsibility Matrix](#13-file-responsibility-matrix)
14. [Test Structure](#14-test-structure)

---

## 1. Application Startup

```
main_app.py:main()
  |-- initialize_session_state()                  Session setup
  |-- apply_theme()                               CSS injection
  |-- render_page_header()                        Branded header
  |-- Environment indicator (DEV/STAGING badge)
  |-- get_shared_services()                       @st.cache_resource
  |   |-- SecurityManagement(ALL_PROJECTS)
  |   |-- DataRegistry(ALL_PROJECTS)
  |   +-- PipelineRunner(ALL_PROJECTS)
  |-- render_environment_guard()
  |   +-- security.validate_environment_safety()
  |-- render_sidebar_project_selection()
  |   |-- project_selector_component()
  |   +-- security.can_access_project()
  |-- reset_project_auth_on_change()
  |-- ensure_project_password_authentication()
  |   +-- security.validate_project_password()
  +-- st.navigation(pages) + nav.run()
      |-- Overview section
      |   +-- Dashboard (default landing page)
      +-- Data Operations section
          |-- Ingest Data
          |-- Sync Data
          |-- Edit Data
          +-- Export Data
```

Each page lives in `app_pages/` as a function called `page()` that calls
`get_page_context()` to retrieve services and the active project module,
then renders its UI. Status cards are no longer rendered globally — the
Dashboard page owns them. Workflow pages are thin wrappers that delegate
to `workflows/*.py`.

---

## 2. Workflow Call Pathways

### Ingest Data (workflows/ingest.py)

```
run_ingest_data_workflow(security, data_registry, project_name, project_module)
  |
  |-- Post-save confirmation screen (if _ingest_message in session state)
  |   |-- show_success/show_error
  |   +-- "Upload Another File" button
  |
  |-- Unified file uploader (CSV or Excel, auto-detects)
  |
  |-- Auto-detect: does uploaded Excel match SHEET_MAP?
  |
  |-- PATH A: Multi-sheet (auto-detected Excel match)
  |   |-- read_excel_sheets(file, sheet_map)
  |   |-- validate_dataframe_columns(df, schema) per sheet
  |   |-- Security check per table
  |   +-- _save_single_table() per table
  |       +-- _inject_enrichment_columns()
  |           +-- data_registry.save_asset()  OR
  |              data_registry.upsert_with_archive()
  |
  +-- PATH B: Single-table (CSV, or Excel with no SHEET_MAP match)
      |-- Dataset selector
      |-- "Preview current data" expander
      |-- Load mode selector (includes upsert_archive when MERGE_KEY exists)
      |-- validate_dataframe_columns()
      |-- Security check
      +-- _save_single_table()
```

**_save_single_table routing:**

```
_save_single_table(data_registry, project_module, table, df, load_mode)
  |-- _inject_enrichment_columns(df, table, project)    Add null enrichment cols
  |
  |-- IF load_mode == "upsert_archive":
  |   +-- data_registry.upsert_with_archive(...)
  |       +-- returns {updated, archived, reactivated, new}
  |
  +-- ELSE:
      +-- data_registry.save_asset(..., load_mode)
```

### Sync Data (workflows/sync.py)

Renders a visual DAG diagram showing pipeline layers, nodes, and dependencies before execution. The diagram is styled with teal-accented nodes matching the app theme, hover effects, and dependency labels. Raw input tables are dimmed to distinguish them from pipeline outputs.

```
run_sync_data_workflow(security, pipeline_runner, project_name, project_module)
  |-- _render_dag_diagram(project_module)     Visual layer diagram
  |-- security.can_run_task("Sync Data")
  |-- pipeline_runner.get_build_plan(target_asset_ids)
  |   +-- Topological sort (DAG resolution)
  +-- pipeline_runner.execute_build_plan(build_plan)
      +-- FOR EACH pipeline_key (in dependency order):
          +-- pipeline_runner._execute_single_pipeline(pipeline_key)
              |-- Find project that owns pipeline_key
              |-- FOR EACH dep in pipeline["depends_on"]:
              |   +-- data_registry.get_asset(schema, dep)
              |   +-- (empty DataFrame if table doesn't exist yet)
              |-- result = pipeline["function"](**input_data)
              +-- IF result is dict:
              |   +-- FOR EACH output_name, output_df in result:
              |       +-- data_registry.save_asset(schema, output_name, output_df)
              +-- ELSE:
                  +-- data_registry.save_asset(schema, pipeline_key, result)
  |
  |-- session_state["selected_dataset"] = last pipeline output
  |   (so "Last Updated" status card reflects pipeline activity)
  +-- show_success("All pipelines executed successfully.")
```

### Edit Data (workflows/edit.py)

```
run_edit_data_workflow(security, data_registry, project_name, project_module)
  |
  |-- Post-save confirmation screen (if _edit_message in session state)
  |   |-- show_success/show_error
  |   +-- "Continue Editing" button
  |
  |-- security.can_run_task("Edit Data")
  |-- security.can_upload_dataset(project, selected_dataset)
  |
  |-- PHASE 1: Not editing
  |   +-- st.button("Load Dataset for Editing")
  |       |-- df = data_registry.get_asset(schema, dataset)
  |       |-- st.session_state["_edit_df"] = df
  |       +-- st.rerun()
  |
  +-- PHASE 2: Editing active
      |-- data_editor_component(df, schema, dataset_name,
      |       enrichment_columns, column_dropdowns)
      |   |-- _build_column_config(df, schema, enrichment, dropdowns)
      |   |-- st.data_editor(df, num_rows="dynamic", column_config=...)
      |   |-- _compute_change_summary(original, edited)
      |   +-- IF "Save Changes" clicked:
      |       |-- validate_dataframe_columns(edited_df, schema)
      |       +-- RETURN edited_df
      |
      +-- IF edited_df returned:
          |-- st.spinner() during save
          |-- data_registry.save_asset(schema, dataset, edited_df, "replace")
          |-- _clear_edit_session_state(dataset)
          |-- _edit_message in session state
          +-- st.rerun()
```

### Export Data (workflows/export.py)

```
run_export_data_workflow(security, data_registry, project_name, project_module)
  |-- security.can_run_task("Export Data")
  +-- render_export_view(security, project_name, project_module, data_registry)
      |-- security.can_export_dataset(project, asset)
      |-- df = data_registry.get_asset(schema, asset)
      +-- st.download_button()    CSV or Excel
```

---

## 3. Service Layer

### SecurityManagement

**Location:** `services/security_management.py`
**Purpose:** Central access control and environment validation.

| Method | Returns | Purpose |
|--------|---------|---------|
| `can_access_project(project_name)` | bool | Validate project access |
| `can_run_task(project_name, task_name)` | bool | Check task is allowed |
| `can_upload_dataset(project_name, dataset_name)` | bool | Check upload/edit permission |
| `can_export_dataset(project_name, dataset_name)` | bool | Check export permission |
| `project_requires_password(project_module)` | bool | Check if password required |
| `validate_project_password(project_module, password)` | bool | Validate entered password |
| `validate_environment_safety()` | list[str] | Run env safety checks (stricter in staging/prod) |

**Environment safety checks by tier:**
- All environments: APP_ENV and DATABASE_URI must exist
- Staging/prod: blocks localhost DB, placeholder passwords, DEBUG logging

### DataRegistry

**Location:** `services/data_registry.py`
**Purpose:** Physical data access, save modes, upsert with archive.

| Method | Returns | Purpose |
|--------|---------|---------|
| `ensure_all_physical_tables_exist()` | None | Create missing schemas/tables |
| `get_asset(schema_name, table_name)` | DataFrame | Read table from DB |
| `save_asset(schema_name, table_name, df, load_mode)` | None | Write DataFrame to DB |
| `get_last_updated_timestamp(schema_name, table_name)` | Timestamp or None | Max updated_at via pd.read_sql |
| `upsert_with_archive(schema_name, table_name, uploaded_df, key_column, enrichment_columns)` | dict | Merge + archive + re-activate |

**save_asset load modes:** `append`, `replace`, `fail`, `truncate_append`

**upsert_with_archive logic:**

| Scenario | Action |
|----------|--------|
| Key in upload + in DB | Update raw columns, preserve enrichment columns |
| Key in upload, not in DB, exists in archive | Re-activate: raw cols from upload, enrichment from archive |
| Key in upload, not in DB, not in archive | Insert as new row, enrichment = null |
| Key in DB, not in upload | Archive row with `archived_at` timestamp, remove from active |

**Archive naming convention:**
- Schema: same as source (`project_alpha`)
- Table: `{table_name}_archived`
- Created dynamically on first archive event

**Timestamps:** All timestamps use EST (UTC-5).

**Returns:** `{"updated": int, "archived": int, "reactivated": int, "new": int}`

### PipelineRunner

**Location:** `services/pipeline_runner.py`
**Purpose:** DAG-based pipeline orchestration.

| Method | Returns | Purpose |
|--------|---------|---------|
| `get_build_plan(target_asset_ids)` | list[str] | Topologically sorted execution order |
| `execute_build_plan(build_plan)` | None | Execute all pipelines in order |
| `_get_pipeline_depends_on(pipeline_key)` | list[str] or None | Look up dependencies |

**DAG resolution:** Uses Kahn's algorithm (BFS topological sort). Self-references (e.g., master_roster depending on itself for enrichment) are excluded from the graph. Circular dependencies raise ValueError.

**Multi-table output:** Transform functions can return either:
- A single DataFrame (saved as the pipeline_key table)
- A dict of `{table_name: DataFrame}` (each saved separately)

**Missing dependencies:** Tables that don't exist yet (first run) get an empty DataFrame passed to the transform function.

---

## 4. Data Access Layer

### db.py

| Function | Returns | Purpose |
|----------|---------|---------|
| `get_engine()` | SQLAlchemy Engine | PostgreSQL connection via psycopg2 |

### load.py

| Function | Parameters | Purpose |
|----------|-----------|---------|
| `write_dataframe(df, engine, table_name, schema_name, if_exists)` | DataFrame, Engine, str, str, str | `df.to_sql()` wrapper |

### extract.py

| Function | Returns | Purpose |
|----------|---------|---------|
| `read_csv_file(uploaded_file)` | DataFrame | Read CSV |
| `read_excel_file(uploaded_file)` | DataFrame | Read first Excel sheet |
| `read_excel_sheets(uploaded_file, sheet_map)` | dict[str, DataFrame] | Map named sheets to tables |

### table_manager.py

| Function | Returns | Purpose |
|----------|---------|---------|
| `table_exists(engine, table_name, schema_name)` | bool | Check table exists |
| `create_schema_if_not_exists(engine, schema_name)` | None | CREATE SCHEMA IF NOT EXISTS |
| `truncate_table(engine, table_name, schema_name)` | None | TRUNCATE TABLE |
| `drop_table(engine, table_name, schema_name)` | None | DROP TABLE IF EXISTS |

---

## 5. Component Layer

### file_uploader.py

**`uploader_component(editable_datasets, schema_map, merge_keys=None)`**
- Returns: `(uploaded_df, target_table, load_mode)`
- Single-file upload (CSV or XLSX)
- Shows `upsert_archive` mode when table has a `MERGE_KEY`
- File uploader resets after save via counter-based widget key

**`multi_sheet_uploader_component(sheet_map, schema_map, merge_keys=None)`**
- Returns: `(table_dfs, load_mode)` where `table_dfs = {table_name: DataFrame}`
- Multi-sheet Excel upload, validates each sheet independently

Note: The unified uploader in `workflows/ingest.py` handles auto-detection and uses these components' helpers internally.

### data_editor.py

**`data_editor_component(df, schema, dataset_name, enrichment_columns=None, column_dropdowns=None, editable_columns=None)`**
- Returns: `DataFrame | None` (edited df on save, None otherwise)
- `num_rows="dynamic"` enables row add/delete
- Column config hierarchy (whitelist mode when `editable_columns` is provided):
  - System columns (updated_at): locked, labeled "(auto)"
  - Dropdown enrichment columns: `SelectboxColumn` — **always editable**
  - Columns in `editable_columns` whitelist: editable
  - Everything else: **locked by default**
- When `editable_columns` is `None`, the entire dataset is locked except dropdown enrichment columns
- Validation strips system + enrichment columns before checking against `SCHEMA_MAP`
- Change detection uses sentinel-fill so `NaN == NaN` is treated as equal (avoids phantom "modified" rows on load)

### exporter.py

**`render_export_view(security, project_name, project_module, data_registry)`**
- No return value (renders UI directly)
- Supports CSV and Excel download

### Other Components

| Component | Returns | Purpose |
|-----------|---------|---------|
| `project_selector_component(all_projects)` | str or None | Project dropdown |
| `render_raw_preview(df, rows)` | None | Show df.head() |
| `render_schema_summary(df)` | None | Show columns + dtypes |
| `show_success/error/warning/info(msg)` | None | Streamlit message wrappers |
| `apply_theme()` | None | Inject global CSS |
| `render_page_header(title, subtitle)` | None | Branded header |
| `render_status_card(label, value)` | None | Single metric card |

---

## 6. Pages Layer

Multi-page modules invoked by `st.navigation` in `main_app.py`. Each page is a function named `page()` that retrieves shared context via `get_page_context()` and renders its UI.

### Structure

```
app_pages/
├── __init__.py       Package marker
├── context.py        Shared service + project lookup helper
├── dashboard.py      Workforce readiness dashboard (default page)
├── ingest.py         Thin wrapper around run_ingest_data_workflow
├── sync.py           Thin wrapper around run_sync_data_workflow
├── edit.py           Thin wrapper around run_edit_data_workflow
└── export.py         Thin wrapper around run_export_data_workflow
```

### Why `app_pages/` instead of `pages/`

Streamlit auto-discovers any folder named `pages/` as a multi-page source, which conflicted with `st.navigation`. The folder was renamed to avoid the double-registration error.

### get_page_context()

Every page calls this helper once to retrieve everything it needs:

```python
security, data_registry, pipeline_runner, project_name, project_module = get_page_context()
```

Returns `None` for `project_module` when no project is selected — pages handle this by showing a prompt to select a project.

### Dashboard Page (app_pages/dashboard.py)

The main landing page. Unlike workflow pages, it does its own rendering rather than delegating. Responsibilities:

| Section | Content |
|---|---|
| Filters | Department + status multiselect — all charts/tables react in real time |
| Top metrics | Total, OH, IN, OUT, Overall Readiness status cards |
| Charts | Department bar (stacked by status), status donut, readiness bar with overall line |
| Tables | Department breakdown, inbound/outbound panels |
| Pipeline overview | Reuses `_render_dag_diagram` from `workflows/sync.py` |
| Deltas | Recent anomalies from `master_roster_deltas` |
| Table inventory | Expander showing row counts for all schema tables |

Charts use Plotly with a shared dark theme palette defined at the top of the file. Filter state is managed by Streamlit's multiselect widget — no session state required.

The `_compute_filtered_aggregations()` helper recomputes `department_summary`, `status_report`, and `readiness_scorecard` from the filtered master in real time. This keeps all visuals in sync with the active filters without re-running pipelines.

### Workflow Pages

`ingest.py`, `sync.py`, `edit.py`, and `export.py` are thin wrappers (~20 lines each). They retrieve context, check for a selected project, and delegate to the corresponding `workflows/*.py` function. No page-specific logic.

---

## 7. Validation & Error Handling

### core/validators.py

| Function | Raises | Purpose |
|----------|--------|---------|
| `validate_project_module(project_name, module)` | ProjectConfigError | Check required config attrs |
| `validate_dataframe_columns(df, expected_schema)` | SchemaValidationError | Exact column match |

### core/exceptions.py

| Exception | Used For |
|-----------|----------|
| `ProjectConfigError` | Missing config attributes |
| `SchemaValidationError` | Column mismatch in DataFrame |
| `PipelineExecutionError` | Pipeline failure |

### core/logging_config.py

| Function | Purpose |
|----------|---------|
| `configure_logging()` | Sets log level based on APP_ENV (dev=DEBUG, test/prod=WARNING, staging=INFO) |

---

## 8. Project Configuration Contract

### Required Attributes

| Attribute | Type | Example |
|-----------|------|---------|
| `DISPLAY_NAME` | str | `"Project Alpha"` |
| `SCHEMA_NAME` | str | `"project_alpha"` |
| `AVAILABLE_TASKS` | list[str] | `["Ingest Data", "Sync Data", "Edit Data", "Export Data"]` |
| `USER_EDITABLE_DATASETS` | list[str] | `["onhand_raw", "inbound_raw", "outbound_raw", "master_roster"]` |
| `SCHEMA_MAP` | dict[str, dict] | `{"onhand_raw": {"entity_id": "int64", ...}}` |
| `TRANSFORMATION_PIPELINES` | dict | `{"master_roster": {"depends_on": [...], "function": func}}` |

### Optional Attributes

| Attribute | Type | Default | Purpose |
|-----------|------|---------|---------|
| `PROJECT_REQUIRES_PASSWORD` | bool | False | Enforce password auth |
| `PROJECT_PASSWORD_ENV_VAR` | str | None | Env var holding the password |
| `EXPORTABLE_ASSETS` | list[str] | [] | Tables available for download |
| `SHEET_MAP` | dict[str, str] | {} | Excel sheet name -> table name |
| `MERGE_KEYS` | dict[str, str] | {} | Table -> key column for upsert |
| `ENRICHMENT_COLUMNS` | dict[str, dict] | {} | Table -> {col: dtype} added post-ingest |
| `COLUMN_DROPDOWNS` | dict[str, dict] | {} | Table -> {col: [options]} for edit UI |
| `EDITABLE_COLUMNS` | dict[str, list[str]] | {} | Table -> [cols] whitelist for Edit Data — everything else locked |

### Pipeline Function Signature

Parameter names **must match** the `depends_on` table names. Functions can return a single DataFrame or a dict for multi-table output:

```python
# Single output:
def my_transform(input_a: pd.DataFrame, input_b: pd.DataFrame) -> pd.DataFrame:
    ...

# Multi-table output:
def build_master_roster(onhand_raw, inbound_raw, outbound_raw, master_roster) -> dict:
    return {
        "master_roster": compiled_df,
        "master_roster_deltas": deltas_df,
    }
```

### Pipeline DAG

Execution order is resolved automatically via topological sort. Define pipelines in any order:

```python
TRANSFORMATION_PIPELINES = {
    "master_roster": {
        "depends_on": ["onhand_raw", "inbound_raw", "outbound_raw", "master_roster"],
        "function": build_master_roster,
    },
    "department_summary": {
        "depends_on": ["master_roster"],
        "function": build_department_summary,
    },
    "readiness_scorecard": {
        "depends_on": ["department_summary", "status_report"],
        "function": build_readiness_scorecard,
    },
}
```

---

## 9. ELT Pipeline Pattern

Project Alpha uses an ELT (Extract, Load, Transform) pattern:

```
Weekly Excel (1 file, 3 tabs)
    | Ingest Data (auto-detected multi-sheet)
    v
+----------------+  +----------------+  +----------------+
| onhand_raw     |  | inbound_raw    |  | outbound_raw   |
| (Sheet 1)      |  | (Sheet 2)      |  | (Sheet 3)      |
+-------+--------+  +-------+--------+  +--------+-------+
        |                    |                    |
        +----------+---------+--------------------+
                   | Sync Data (DAG-resolved pipelines)
                   v
Layer 1:    master_roster  +  master_roster_deltas
                  /    \
Layer 2:         /      \
   department_summary   status_report
                \      /
Layer 3:         \    /
          readiness_scorecard
```

### Transform Logic (build_master_roster)

1. **OnHand** becomes the base. Every person gets STATUS = "OH".
2. **Inbound** person_ids not in master added as new rows, STATUS = "IN". Only shared columns copied; the rest stay blank.
3. **Outbound** person_ids found in master get STATUS = "OUT". Not found -> deltas table.
4. **Departed detection**: Previous "OUT" rows with past departure_date, absent from all sheets -> deltas.
5. **Enrichment preservation**: Manually-entered columns (e.g., course) carried forward from existing master.

### Status Lifecycle

```
New hire on OnHand           -> OH
New person on Inbound        -> IN
IN person appears on OnHand  -> OH  (arrived)
OH person on Outbound        -> OUT (departing)
OUT, departure_date passed,
  not on any sheet           -> DELTA (departed)
```

---

## 10. Session State Keys

### App-level (initialized in `initialize_session_state`)

| Key | Type | Purpose |
|-----|------|---------|
| `session_state_initialized` | bool | Initialization flag |
| `selected_project_name` | str or None | Current project |
| `selected_task` | str or None | Current task |
| `previous_project_name` | str or None | For detecting project switches |
| `project_auth_status` | dict | `{project_name: bool}` auth state |
| `project_password_input` | str | Current password text |
| `selected_dataset` | str or None | For "Last Updated" status card |

### Ingest workflow (workflows/ingest.py)

| Key | Type | Purpose |
|-----|------|---------|
| `_ingest_message` | dict or None | `{type, text}` persisted across rerun |
| `_upload_counter` | int | Increments on save to reset file uploader widget |

### Edit workflow (workflows/edit.py)

| Key | Type | Purpose |
|-----|------|---------|
| `_edit_active` | bool | Whether an edit session is open |
| `_edit_df` | DataFrame | Loaded dataset for editing |
| `_edit_active_dataset` | str | Which dataset is being edited |
| `_edit_message` | dict or None | `{type, text}` persisted across rerun |
| `_editor_original_{dataset}` | DataFrame | Baseline snapshot for change detection |
| `_data_editor_widget_{dataset}` | (Streamlit) | Widget state for st.data_editor |

---

## 11. Data Flow Paths

### Ingest -> DB (Auto-detected Multi-sheet)

```
Excel upload (3 tabs)
  -> Auto-detect: match sheets against SHEET_MAP
  -> read_excel_sheets(file, SHEET_MAP)
  -> validate_dataframe_columns(df, SCHEMA_MAP) per sheet
  -> _inject_enrichment_columns(df) per table
  -> data_registry.save_asset() per table
     -> stamps updated_at (EST)
     -> write_dataframe() -> df.to_sql()
```

### Ingest -> DB (Single-table CSV/Excel)

```
File upload
  -> Read CSV or first Excel sheet
  -> User selects target table
  -> validate_dataframe_columns(df, SCHEMA_MAP)
  -> _inject_enrichment_columns(df)
  -> data_registry.save_asset() or upsert_with_archive()
```

### Ingest -> Upsert Archive -> DB

```
File upload (single table with MERGE_KEY)
  -> validate + inject enrichment
  -> data_registry.upsert_with_archive()
     -> Load existing active table
     -> Categorise keys: archive / update / insert
     -> Archive departing rows -> same schema, {table}_archived
     -> Update matching rows (preserve enrichment)
     -> Re-activate returning rows (restore enrichment from archive)
     -> Insert brand new rows (enrichment = null)
     -> save_asset(combined_result, "replace")
```

### Pipeline -> DB (DAG-resolved ELT)

```
pipeline_runner.get_build_plan()       <- topological sort
  -> Resolves: master_roster -> department_summary, status_report -> readiness_scorecard

pipeline_runner.execute_build_plan()
  -> FOR EACH pipeline (in dependency order):
     -> data_registry.get_asset() for each dependency
     -> transform_function(**inputs)
     -> save single DataFrame or dict of DataFrames
```

### Edit -> DB

```
data_registry.get_asset() -> df
  -> data_editor_component(df, schema, enrichment, dropdowns)
     -> st.data_editor(num_rows="dynamic")
     -> SelectboxColumn for dropdown enrichment (e.g., course)
     -> validate_dataframe_columns (strips system + enrichment cols)
  -> data_registry.save_asset(edited_df, "replace")
```

### Export -> Download

```
data_registry.get_asset() -> df
  -> st.download_button(df.to_csv() or df.to_excel())
```

---

## 12. Dependency Graph

```
main_app.py
  |-- settings.py
  |-- project_discovery.py
  |   +-- projects/*/config.py
  |       +-- projects/*/transforms.py
  |-- app_pages/
  |   |-- context.py     ->  services/* (cached)
  |   |-- dashboard.py   ->  workflows/sync (DAG), components (theme), plotly
  |   +-- ingest/sync/edit/export.py  ->  workflows/*.py
  |-- workflows/
  |   |-- ingest.py    ->  components (uploader, preview, validators), data_registry
  |   |-- sync.py      ->  pipeline_runner
  |   |-- edit.py      ->  components (data_editor), data_registry
  |   +-- export.py    ->  components (exporter), data_registry
  |-- services/
  |   |-- security_management.py  ->  settings.py, os.environ
  |   |-- data_registry.py        ->  data_access/*
  |   +-- pipeline_runner.py      ->  data_registry.py
  |-- components/
  |   |-- file_uploader.py        ->  data_access/extract.py, core/validators.py
  |   |-- data_editor.py          ->  core/validators.py
  |   |-- exporter.py             ->  data_registry (via parameter)
  |   +-- theme.py, messages.py, preview.py, selectors (standalone)
  +-- data_access/
      |-- db.py                   ->  settings.py
      |-- load.py                 (standalone)
      |-- extract.py              (standalone)
      +-- table_manager.py        (standalone)
```

---

## 13. File Responsibility Matrix

| File | Layer | Lines | Responsibility |
|------|-------|-------|----------------|
| `main_app.py` | Entrypoint | ~250 | Startup, services, auth, project selection, multi-page navigation |
| `app_pages/__init__.py` | Pages | 6 | Package marker |
| `app_pages/context.py` | Pages | ~40 | Shared service + project context retrieval for pages |
| `app_pages/dashboard.py` | Pages | ~440 | Workforce readiness dashboard — metrics, charts, filters, DAG, deltas |
| `app_pages/ingest.py` | Pages | ~20 | Thin wrapper around run_ingest_data_workflow |
| `app_pages/sync.py` | Pages | ~20 | Thin wrapper around run_sync_data_workflow |
| `app_pages/edit.py` | Pages | ~20 | Thin wrapper around run_edit_data_workflow |
| `app_pages/export.py` | Pages | ~20 | Thin wrapper around run_export_data_workflow |
| `workflows/ingest.py` | Workflow | ~350 | File upload, auto-detect, validate, save |
| `workflows/sync.py` | Workflow | ~210 | Pipeline execution (DAG-resolved) + visual DAG diagram |
| `workflows/edit.py` | Workflow | ~210 | Data editor lifecycle |
| `workflows/export.py` | Workflow | ~43 | Download UI |
| `settings.py` | Config | ~80 | Environment variables, DB params, env helpers, schema suffix |
| `project_discovery.py` | Config | — | Project registry (ALL_PROJECTS dict) |
| `manage.py` | CLI | — | Validate, sync, run pipelines from command line |
| `.streamlit/config.toml` | Config | ~10 | Forces dark theme, primary color, background colors |
| `services/security_management.py` | Service | — | Access control, password auth, env safety |
| `services/data_registry.py` | Service | — | Read/write tables, upsert with archive |
| `services/pipeline_runner.py` | Service | — | DAG resolution + pipeline execution |
| `data_access/db.py` | Data | — | SQLAlchemy engine factory |
| `data_access/load.py` | Data | — | DataFrame -> SQL write |
| `data_access/extract.py` | Data | — | File -> DataFrame read (CSV, Excel, multi-sheet) |
| `data_access/table_manager.py` | Data | — | Schema/table DDL helpers |
| `core/validators.py` | Core | — | Column and config validation |
| `core/exceptions.py` | Core | — | Custom exception types |
| `core/logging_config.py` | Core | — | APP_ENV-aware logging |
| `components/file_uploader.py` | UI | — | Upload helpers + load mode definitions |
| `components/data_editor.py` | UI | — | Interactive row editing with whitelist-based column locking |
| `components/exporter.py` | UI | — | Export preview + download |
| `components/theme.py` | UI | — | CSS styling, header, status cards |
| `components/messages.py` | UI | — | Success/error/warning/info wrappers |
| `components/preview.py` | UI | — | DataFrame preview helpers |
| `components/project_selector.py` | UI | — | Project dropdown |
| `projects/*/config.py` | Project | — | Schema, tasks, pipelines, enrichment, sheet maps, editable columns |
| `projects/*/transforms.py` | Project | — | Business logic (transform/merge functions) |
| `projects/*/tests/` | Project | — | Project-specific tests + test data files |

---

## 14. Test Structure

```
tests/                                   # Platform-agnostic (40 tests)
├── conftest.py                          # Shared fixtures
├── test_validators.py                   # Column + config validation
├── test_archive_and_changes.py          # Archive naming + change detection
├── test_extract.py                      # Multi-sheet reader
└── test_smoke.py                        # Import checks + project discovery

projects/project_alpha/tests/            # Project-specific (19 tests)
├── __init__.py
├── test_transforms.py                   # build_master_roster logic
└── test_data/                           # Test Excel/CSV files
    ├── test_roster_week1.xlsx
    ├── test_roster_week2.xlsx
    ├── test_onhand_single.csv
    ├── test_inbound_single.csv
    └── test_outbound_single.csv
```

Run all: `python -m pytest tests/ projects/ -v`

See [TESTING_GUIDE.md](TESTING_GUIDE.md) for full details.

---

## Environment Configuration

| APP_ENV | Logging | Localhost DB | Placeholder Passwords | UI Badge | Schema Suffix |
|---------|---------|-------------|----------------------|----------|---------------|
| `dev` | DEBUG | Allowed | Allowed | Shows "DEV" | `_dev` |
| `test` | WARNING | Allowed | Allowed | Shows "TEST" | `_test` |
| `staging` | INFO | Blocked | Blocked | Shows "STAGING" | `_staging` |
| `prod` | WARNING | Blocked | Blocked | Hidden | *(none)* |

**Schema naming:** Each project's `SCHEMA_NAME` is suffixed by environment. For example, `project_alpha` becomes `project_alpha_dev` in dev and `project_alpha` in prod. This allows dev and production to share the same database without interfering. Driven by `settings.schema_suffix`.

Template: `.env.example` (committed). Real credentials: `.env` (gitignored).

---

## CLI Commands (manage.py)

| Command | Purpose |
|---------|---------|
| `python manage.py list-projects` | Show all registered projects |
| `python manage.py validate` | Validate all project configs |
| `python manage.py sync` | Validate + create schemas/tables |
| `python manage.py run-project <name>` | Run pipelines for one project |
| `python manage.py run-all` | Run pipelines for all projects |
| `python manage.py show-project <name>` | Display project config details |
