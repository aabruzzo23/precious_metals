# Annotated Source Trace — `main_app.py`

> A symbol-by-symbol trace of the Streamlit entrypoint. Every import, module-level
> call, cached object, session-state key, and function is documented with **what**
> it is, **why** it exists, **where** it's created, **what it's used for**, and a
> **trace map** of how it flows through the app.
>
> This is a *low-altitude* companion to `DEVELOPER.md` (which stays high-altitude).
> For the operational summary of this same flow, see `DEVELOPER.md` §5.

## Overview

`main_app.py` is the Streamlit entrypoint. Streamlit runs it **top-to-bottom on
every page load and every widget interaction** — so everything below executes
again on each click. State survives across those reruns only through
`st.session_state` (per-session server memory) and `@st.cache_resource`
(per-process singletons).

The file's job is narrow: **gate access, then route to a page.** It builds the
shared services, refuses to run if the environment is unsafe, makes the user pick
a project, checks access, verifies the project password, and only then hands
control to a page via `st.navigation`.

## How to read this document

- **Line numbers** (e.g. `line 51`) refer to the current `main_app.py`. Code moves;
  if a number looks off, trust the symbol name over the number.
- **Trace map** blocks show the data-flow path — where a value originates and every
  place it lands.
- Symbols imported from other modules are documented *here* only as far as
  `main_app.py` uses them; their own internals live in their own files.

---

# Section 1 — Module-level imports (lines 26–49)

Python executes these on import. Because `sys.modules` caches modules, each
imported module's *body* runs once per process, even though `main_app.py` itself
re-runs every rerun.

## `import streamlit as st` — line 26

- **What:** The Streamlit framework.
- **Why:** Provides every UI primitive the file uses — `st.set_page_config`,
  `st.sidebar`, `st.session_state`, `st.cache_resource`, `st.Page`,
  `st.navigation`, `st.info`, `st.stop`, `st.rerun`.
- **Stored in:** the module namespace as `st`.
- **Trace map:**
  ```
  pip install streamlit → streamlit package → import → st namespace
  ```

## `from settings import settings` — line 28

- **What:** The single `Settings` dataclass **instance** (not the class).
- **Where created:** `settings.py`, line 103 — `settings = Settings()`.
- **Constructed by:**
  - `load_dotenv()` (`settings.py` line 22) reads `.env` into `os.environ`.
  - Each field is populated via `os.getenv(...)` with a default (`db_host`,
    `db_port`, `db_name`, `db_user`, `db_password`, `app_env`, `log_level`,
    `secret_key`).
  - `database_uri` is computed in `__post_init__` from the individual DB fields.
- **Used in `main_app.py`:**
  - `settings.is_prod` — line 154, to decide whether to show the environment badge.
  - `settings.app_env` — line 155, for the badge label.
- **Why it matters:** Single source of truth for runtime config. `.env` changes
  take effect only on a Streamlit **restart** (the module is imported once).
- **Trace map:**
  ```
  .env
   └─ python-dotenv load_dotenv()  → os.environ
        └─ Settings dataclass field defaults (os.getenv)
             └─ settings singleton  → settings.is_prod / settings.app_env  (main line 154–155)
  ```

## `from project_discovery import ALL_PROJECTS` — line 29

- **What:** A `dict` mapping project keys → imported project **config modules**.
- **Where created:** `project_discovery.py`, at module load.
- **Constructed by:** importing each registered project's config
  (`from projects.project_alpha import config as project_alpha_config`, …) and
  assembling `ALL_PROJECTS = {"project_alpha": …, "precious_metals": …}`.
- **Used in `main_app.py`:**
  - Passed to all three services in `get_shared_services()` — lines 71–73.
  - Passed to `project_selector_component(ALL_PROJECTS)` in the sidebar — line 119.
  - Indexed to resolve the selected project module — line 130
    (`ALL_PROJECTS[selected_project_name]`).
- **Why it matters:** The central registry. Every service and every workflow
  receives it. **Adding a project is one entry here** (plus its config folder).
- **Trace map:**
  ```
  projects/*/config.py
   └─ project_discovery.py imports each
        └─ ALL_PROJECTS dict
             └─ main_app.py
                  ├─ SecurityManagement(all_projects=ALL_PROJECTS)   (line 71)
                  ├─ DataRegistry(all_projects=ALL_PROJECTS)         (line 72)
                  ├─ PipelineRunner(all_projects=ALL_PROJECTS)       (line 73)
                  └─ project_selector_component(ALL_PROJECTS)        (line 119)
  ```

## Service imports — lines 31–33

```python
from services.security_management import SecurityManagement
from services.data_registry import DataRegistry
from services.pipeline_runner import PipelineRunner
```

- **What:** Three service **classes** (not instances).
- **Where created:** their respective `services/*.py` files.
- **Used in `main_app.py`:** instantiated inside `get_shared_services()`
  (lines 71–73).
- **Why it matters:** The engine room. Each accepts `all_projects` as a runtime
  argument, which is exactly what keeps them generic — no project-specific code
  lives inside a service. (Details of each in Section 3.)

## Component imports — lines 35–41

```python
from components.project_selector import project_selector_component        # line 35
from components.theme import apply_theme, render_page_header              # line 36
from components.messages import show_info                                 # line 37
from components.auth import (                                             # line 38
    ensure_project_password_authentication,
    reset_project_auth_on_change,
)
```

| Symbol | What | Defined in | Called at |
|---|---|---|---|
| `project_selector_component` | Renders the sidebar project dropdown, returns the selected **key** (pure UI — no loading). | `components/project_selector.py` line 19 | line 119 |
| `apply_theme` | Injects the global CSS (`st.markdown(..., unsafe_allow_html=True)`). | `components/theme.py` line 22 | line 145 |
| `render_page_header` | Renders the branded `.app-header` HTML block. | `components/theme.py` line 414 | line 148 |
| `show_info` | Thin wrapper over `st.info` for consistent messaging. | `components/messages.py` line 43 | lines 123, 169 |
| `reset_project_auth_on_change` | Drops the new project's unlock if the selection changed. | `components/auth.py` line 23 | line 173 |
| `ensure_project_password_authentication` | The password gate; returns `True`/`False`. | `components/auth.py` line 49 | line 176 |

- **Why it matters:** These are the Streamlit UI's reusable pieces. `main_app.py`
  imports the *widgets and the auth flow* but contains none of their logic.

## Page imports — lines 43–47

```python
from app_pages.dashboard import page as dashboard_page
from app_pages.ingest import page as ingest_page
from app_pages.sync import page as sync_page
from app_pages.edit import page as edit_page
from app_pages.export import page as export_page
```

- **What:** Each page module's `page()` handler function.
- **Why the `as …` aliasing:** every page file exports a function named `page()`.
  Without aliasing they'd collide on import. The aliases give each a unique name so
  they can be handed to distinct `st.Page(...)` objects.
- **Used in `main_app.py`:** each is the first argument to `st.Page()` — lines
  188–194.
- **Why it matters:** These are *thin* handlers. Each `page()` calls
  `get_page_context()` and delegates to a `workflows/` function; no business logic
  lives in the page. (See Section 7, and `DEVELOPER.md` §5.)

## `from core.logging_config import configure_logging` — line 49

- **What:** A function that configures the root logger from `APP_ENV` / `LOG_LEVEL`.
- **Where used:** called at module level immediately — line 51 (see Section 2).
- **Constructed by (what it does):** picks a level (`_ENV_DEFAULTS[app_env]` unless
  `LOG_LEVEL` is set), attaches a stdout handler with a timestamped format,
  quiets `sqlalchemy.engine` / `streamlit` / `urllib3`, and **guards against
  duplicate handlers on reruns** (`if not root.handlers`, `logging_config.py`
  line 64) — important because `main_app.py` re-runs constantly.

---

# Section 2 — Module-level execution

These two calls run at import (and again each rerun, since they're top-level).

## `configure_logging()` — line 51

- **What:** One-time (idempotent) logging setup.
- **Why here — first:** logging must be configured before any other code logs, so
  every subsequent log call uses the right level and format.
- **Why it's safe on reruns:** the `if not root.handlers` guard means re-calling it
  doesn't stack duplicate handlers.

## `st.set_page_config(...)` — lines 57–62

```python
st.set_page_config(
    page_title="Curio",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)
```

- **What:** One-time Streamlit page-metadata call.
- **Arguments:**
  - `page_title="Curio"` — browser tab title.
  - `page_icon="📊"` — favicon.
  - `layout="wide"` — full-width layout.
  - `initial_sidebar_state="expanded"` — sidebar open on load.
- **Why it matters:** **Must be the first Streamlit command** in the script.
  Streamlit raises `StreamlitAPIException` if any other `st.*` renders first — which
  is why it sits at the top of the module, above `main()`.
- **Stored in:** Streamlit's internal runtime state (not accessible to your code).

---

# Section 3 — `get_shared_services()` (lines 68–74)

```python
@st.cache_resource
def get_shared_services():
    security        = SecurityManagement(all_projects=ALL_PROJECTS)   # line 71
    data_registry   = DataRegistry(all_projects=ALL_PROJECTS)         # line 72
    pipeline_runner = PipelineRunner(all_projects=ALL_PROJECTS)       # line 73
    return security, data_registry, pipeline_runner                   # line 74
```

## `@st.cache_resource` — line 68

- **What:** Streamlit's resource-level cache.
- **Why:** Streamlit reruns the whole script per interaction. Without caching,
  these services (and the DB engine inside `DataRegistry`) would be **rebuilt on
  every click** — expensive, and it breaks connection pooling.
- **Cache lifetime:** the entire Streamlit **process** (shared across all user
  sessions), cleared only on restart. Safe because the services are stateless
  request-wise (config + engine, no per-user state).

## `security: SecurityManagement` — line 71

- **Created by:** `SecurityManagement(all_projects=ALL_PROJECTS)`.
- **Constructor does:** stores `ALL_PROJECTS` as `self.all_projects`. **No DB
  connection**, no side effects.
- **Passed to (in `main()`):**
  - `render_environment_guard(security)` — line 161.
  - `render_sidebar_project_selection(security)` — line 165.
  - `ensure_project_password_authentication(security=…)` — line 176.
- **Used for:** access-control booleans — `can_access_project`, `can_run_task`,
  `project_requires_password`, `validate_project_password`,
  `validate_environment_safety`.
- **Trace map:**
  ```
  get_shared_services()  → (security, …)  →  main() line 158
       ├─ render_environment_guard(security)           line 161
       ├─ render_sidebar_project_selection(security)    line 165
       └─ ensure_project_password_authentication(...)   line 176
  ```

## `data_registry: DataRegistry` — line 72

- **Created by:** `DataRegistry(all_projects=ALL_PROJECTS)`.
- **Constructor does:**
  - stores `ALL_PROJECTS`.
  - calls `get_engine()` (`data_access/db.py`), which builds a SQLAlchemy engine
    **lazily** — `pool_pre_ping=True`, `future=True`, credentials passed via
    `connect_args`. No socket opens until the first query.
  - stores it as `self.engine`.
- **Used in `main_app.py`:** **not directly.** It's unpacked at line 158 but `main()`
  only ever uses `security`.
- **Why it's still built here:** intended as the shared registry. But see the note
  below — the pages don't actually use *this* instance.
- **⚠ Redundancy worth knowing:** `app_pages/context.py` defines its **own**
  `@st.cache_resource _get_shared_services()`. So the pages get a *separate* cached
  trio, and `main_app.py`'s `data_registry` (and `pipeline_runner`) are effectively
  unused. The process ends up with more than one `DataRegistry` / engine. Harmless
  (stateless, same config), but a real consolidation opportunity.

## `pipeline_runner: PipelineRunner` — line 73

- **Created by:** `PipelineRunner(all_projects=ALL_PROJECTS)`.
- **Constructor does:** stores `ALL_PROJECTS`, and creates **its own** internal
  `DataRegistry` (`self.data_registry = DataRegistry(all_projects=all_projects)`) —
  so there's yet another engine here.
- **Used for:** DAG resolution (`get_build_plan`, Kahn's algorithm) and pipeline
  execution — exercised by the **Sync Data** workflow, not by `main()` directly.
- **Used in `main_app.py`:** not directly (same as `data_registry`).

## Return-tuple destructuring — line 158 (in `main()`)

```python
security, data_registry, pipeline_runner = get_shared_services()
```

- **What:** tuple unpacking into three locals.
- **Why a tuple:** minimal, explicit, Python's native multiple-return idiom.
- **Reality:** only `security` is subsequently used in `main()`.

---

# Section 4 — `initialize_session_state()` (lines 80–90)

```python
def initialize_session_state():
    if "selected_project_name" not in st.session_state:
        st.session_state["selected_project_name"] = None
    if "previous_project_name" not in st.session_state:
        st.session_state["previous_project_name"] = None
    if "project_auth_status" not in st.session_state:
        st.session_state["project_auth_status"] = {}
    if "project_password_input" not in st.session_state:
        st.session_state["project_password_input"] = ""
    if "session_state_initialized" not in st.session_state:
        st.session_state["session_state_initialized"] = True
```

- **What:** seeds the session-state keys the rest of the app reads.
- **Where the values live:** `st.session_state` — **per-session server memory**,
  surviving reruns (this is what makes a multi-step gate hold together across
  clicks).
- **Called from:** `main()` line 141–142, guarded so it runs **once per session**.

**The keys:**

| Key | Type | Meaning | Written by |
|---|---|---|---|
| `selected_project_name` | `str \| None` | The active project key. | `render_sidebar_project_selection` (line 120) |
| `previous_project_name` | `str \| None` | Last selection — used to detect a project switch. | `reset_project_auth_on_change` (`auth.py` line 46) |
| `project_auth_status` | `dict[str,bool]` | Which projects are unlocked this session. | `ensure_project_password_authentication` on success (`auth.py` line 91) |
| `project_password_input` | `str` | The password box's current value across reruns. | `auth.py` lines 87, 93 |
| `session_state_initialized` | `bool` | Guard so this function runs once. | here (line 90) |

---

# Section 5 — `render_environment_guard()` (lines 96–102)

```python
def render_environment_guard(security: SecurityManagement):
    issues = security.validate_environment_safety()
    if issues:
        st.error("Environment configuration issues detected.")
        for issue in issues:
            st.error(issue)
        st.stop()
```

- **What:** the fail-closed safety gate.
- **Parameter:** `security` — the cached `SecurityManagement`.
- **What `validate_environment_safety()` returns:** a `list[str]` of problems (empty
  = safe). In staging/prod it flags a localhost DB, a placeholder/default DB
  password, a missing or sub-32-char `CURIO_SECRET_KEY`, and `DEBUG` logging.
- **`st.stop()`:** Streamlit's "abort this rerun" — **nothing below it renders**.
- **Called from:** `main()` line 161, right after services and **before** project
  selection — a misconfigured environment should permit nothing.
- **Trace map:**
  ```
  main() line 161
   └─ render_environment_guard(security)
        └─ security.validate_environment_safety()  → list[str]
             └─ if non-empty: st.error(...) ×N  +  st.stop()   (halts the rerun)
  ```

---

# Section 6 — `render_sidebar_project_selection()` (lines 108–133)

```python
def render_sidebar_project_selection(security: SecurityManagement):
    selected_project_name = None
    project_module = None
    with st.sidebar:
        st.header("Project")
        selected_project_name = project_selector_component(ALL_PROJECTS)   # line 119
        st.session_state["selected_project_name"] = selected_project_name  # line 120
        if not selected_project_name:
            show_info("Please select a project.")
            return None, None
        if not security.can_access_project(selected_project_name):         # line 126
            st.error("You are not authorized to access this project.")
            st.stop()
        project_module = ALL_PROJECTS[selected_project_name]               # line 130
        st.caption(f"Schema: {project_module.SCHEMA_NAME}")
    return selected_project_name, project_module
```

- **What:** renders the sidebar selector, resolves the project, checks access.
- **Returns:** `(selected_project_name, project_module)` or `(None, None)`.
- **Key steps:**
  - `project_selector_component(ALL_PROJECTS)` (line 119) — a `st.selectbox`
    returning the chosen **key** (pure UI; no loading/validation).
  - the key is written to `st.session_state["selected_project_name"]` (line 120) so
    pages can read it later via `get_page_context()`.
  - `security.can_access_project(key)` (line 126) — currently "does the project
    exist," a hook for future role/group checks. Fails → `st.error` + `st.stop()`.
  - `project_module = ALL_PROJECTS[key]` (line 130) — resolves the config module;
    `st.caption("Schema: …")` shows its schema.
- **Called from:** `main()` line 164–166.
- **Trace map:**
  ```
  main() line 164
   └─ render_sidebar_project_selection(security)
        ├─ project_selector_component(ALL_PROJECTS)  → key
        │    └─ st.session_state["selected_project_name"] = key
        ├─ security.can_access_project(key)   (else st.error + st.stop)
        └─ ALL_PROJECTS[key]  → project_module   → returned to main()
  ```

---

# Section 7 — `main()` (lines 139–199)

The whole file exists for this function. It runs top-to-bottom on every rerun as a
**security funnel** — each step can `return` or `st.stop()` to withhold everything
below it. Line by line:

| Line | Call | Purpose / gate behavior |
|---|---|---|
| 141–142 | `initialize_session_state()` | Seed session keys, once per session (Section 4). |
| 145 | `apply_theme()` | Inject the global CSS (`components/theme.py`). Runs every rerun (Streamlit rebuilds the DOM each time). |
| 148–151 | `render_page_header("Curio", "Curiosity, transformed into pipelines!")` | Render the branded header. |
| 154–155 | `if not settings.is_prod: st.caption(f"Environment: {settings.app_env.upper()}")` | Show the env badge outside prod. |
| 158 | `security, data_registry, pipeline_runner = get_shared_services()` | Build/load the cached services (Section 3). Only `security` is used below. |
| 161 | `render_environment_guard(security)` | **Gate:** unsafe env → `st.stop()`, whole rerun halts (Section 5). |
| 164–166 | `selected_project_name, project_module = render_sidebar_project_selection(security)` | **Gate:** pick a project + access check (Section 6). |
| 168–170 | `if not selected_project_name or not project_module: st.info(...); return` | **Gate:** no project → nothing below renders. |
| 173 | `reset_project_auth_on_change(selected_project_name)` | Drop the new project's unlock if the selection changed — auth never leaks across projects (`auth.py` line 23). |
| 176–181 | `if not ensure_project_password_authentication(security=…, selected_project_name=…, project_module=…): return` | **Gate:** verify the project password; not unlocked → show prompt + `return` (`auth.py` line 49). |
| 186–196 | build the `pages` dict of `st.Page(...)` objects | Declare the nav: **Overview** → Dashboard; **Data Operations** → Ingest, Sync, Edit, Export. Each `st.Page` wraps a `page()` handler (lines 188–194). |
| 198 | `nav = st.navigation(pages)` | Build the multi-page sidebar navigation. |
| 199 | `nav.run()` | **Dispatch:** run the currently-selected page's `page()` function — reached only after every gate passed. |

### The `pages` dict — lines 186–196

```python
pages = {
    "Overview": [
        st.Page(dashboard_page, title="Dashboard", icon=":material/dashboard:", default=True, url_path="dashboard"),
    ],
    "Data Operations": [
        st.Page(ingest_page, title="Ingest Data", icon=":material/upload:", url_path="ingest"),
        st.Page(sync_page,   title="Sync Data",   icon=":material/sync:",   url_path="sync"),
        st.Page(edit_page,   title="Edit Data",   icon=":material/edit:",   url_path="edit"),
        st.Page(export_page, title="Export Data", icon=":material/download:", url_path="export"),
    ],
}
```

- **What each `st.Page` is:** a binding of a `page()` handler → a nav entry (title,
  icon, URL path). `default=True` on Dashboard makes it the landing page.
- **Why it's reached last:** the funnel guarantees that by the time this dict is
  built, the environment is safe, a project is selected and accessible, and the
  password is verified. So **every `page()` may assume a valid, authenticated
  project** without re-checking the basics.

### What happens inside a page (the handoff)

```
nav.run()  → app_pages/<page>.py :: page()
                ├─ get_page_context()        (app_pages/context.py)
                │     → (security, data_registry, pipeline_runner, project_name, project_module)
                │       from context.py's OWN cache + st.session_state
                └─ run_<x>_workflow(security, data_registry, project_name, project_module)
                      → components/ (widgets) + core/ (rules) + DataRegistry → PostgreSQL
```

---

# Section 8 — The entry guard (lines 202–203)

```python
if __name__ == "__main__":
    main()
```

- **What:** the standard Python entry guard.
- **Why it fires:** `streamlit run main_app.py` executes the file **as the main
  module**, so `__name__ == "__main__"` is `True` and `main()` runs — on the initial
  load and on every rerun.

---

# Appendix A — `st.session_state` keys at a glance

| Key | Written by | Read by |
|---|---|---|
| `selected_project_name` | sidebar selection (line 120) | `get_page_context()`, every page |
| `previous_project_name` | `reset_project_auth_on_change` | `reset_project_auth_on_change` |
| `project_auth_status` | unlock success (`auth.py`) | `ensure_project_password_authentication` |
| `project_password_input` | password box (`auth.py`) | the password prompt |
| `session_state_initialized` | `initialize_session_state` | `initialize_session_state` guard |

# Appendix B — The cached-services redundancy

`main_app.py`'s `get_shared_services()` (line 68) and `app_pages/context.py`'s
`_get_shared_services()` are **two separate** `@st.cache_resource` functions. Each
builds `SecurityManagement` + `DataRegistry` + `PipelineRunner`, and
`PipelineRunner` builds *another* `DataRegistry`. So the process holds several
`DataRegistry` instances (several engines). It works — they're stateless and share
the same config — but a single shared factory would remove the duplication. This is
the same observation `DEVELOPER.md` §5 notes about the thin-page context lookup.

# Appendix C — The rerun lifecycle in one picture

```
every interaction ─► Streamlit re-executes main_app.py top-to-bottom
   module level:  configure_logging()  ·  st.set_page_config()   (idempotent)
   main():        initialize_session_state (once)
                  apply_theme · header · env badge
                  get_shared_services()            ← cached: built once, reused
                  ── the funnel (each can return / st.stop) ──
                  env guard → project select → access → password
                  st.navigation(pages).run() → the active page() → workflow → DB
```

*Trust the symbol names over the line numbers if the file has moved since this was
written.*
