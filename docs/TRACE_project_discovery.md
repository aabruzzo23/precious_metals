# Annotated Source Trace — `project_discovery.py`

> Symbol-by-symbol trace of the project registry. Same format as the other
> `TRACE_*.md` files. Low-altitude companion to `DEVELOPER.md` §2 (Registration).

## Overview

`project_discovery.py` is the **central registry**: it decides which projects the
platform knows about. It's tiny — a few imports and one dict — but it is the single
switchboard through which every service, both UIs, and the CLI discover projects.
**Registering a project is one entry here** (plus its config folder); unregistering
it is deleting one line.

The file is loaded once per process; its `ALL_PROJECTS` dict is passed by reference
into every service.

---

# Section 1 — Project config imports (lines 15–16)

```python
from projects.project_alpha import config as project_alpha_config      # line 15
from projects.precious_metals import config as precious_metals_config  # line 16
```

- **What:** each registered project's `config.py` **module**, aliased.
- **Where created:** `projects/<name>/config.py` — importing it runs that module's
  body (which imports its `transforms.py` / `dashboard.py`, evaluates
  `SCHEMA_NAME = f"…{settings.schema_suffix}"`, etc.).
- **Why the `as … _config` aliasing:** every project's module is named `config`;
  without aliases they'd collide. The alias gives each a unique local name for the
  dict below.
- **Import side effects worth knowing:** because importing a project config also
  imports its `dashboard.py` (via `DASHBOARD = build_dashboard`) and `transforms.py`
  (via `TRANSFORMATION_PIPELINES`), those modules must be **import-safe** — they may
  not import anything that leads back to `project_discovery` (a circular import).
  This is why the dashboards/transforms take the registry/services as *arguments*
  rather than importing them at module load.
- **Trace map:**
  ```
  projects/project_alpha/config.py      ┐
  projects/precious_metals/config.py    ┘─ imported here as *_config
       └─ each runs its module body (transforms, dashboard, SCHEMA_NAME)
  ```

---

# Section 2 — The unregistered stub (lines 18–25, comment)

```python
# project_beta is intentionally not registered: it is an incomplete stub (missing
# the required SCHEMA_MAP / USER_EDITABLE_DATASETS / TRANSFORMATION_PIPELINES) and
# was already special-cased out of the smoke tests. Registering it made every
# `manage.py sync` fail on its validation before reaching the other projects. The
# folder remains on disk; add it back here once its config is filled in.
```

- **What:** documents a deliberate omission.
- **Why it matters:** `projects/project_beta/` exists on disk but is **not**
  imported or added to `ALL_PROJECTS`. It's an incomplete stub; registering it would
  make `manage.py sync` / `validate` fail on its config before reaching the valid
  projects (the command validates all registered projects and **fail-fasts on the
  first invalid one**). Leaving it unregistered is how one broken project is
  prevented from blocking the platform. Re-add its import + dict entry once its
  config satisfies the required-attribute contract.

---

# Section 3 — `ALL_PROJECTS` (lines 27–30)

```python
ALL_PROJECTS = {
    "project_alpha": project_alpha_config,
    "precious_metals": precious_metals_config,
}
```

- **What:** the registry — a dict mapping a **stable project key** → its imported
  **config module**.
- **Keys:** the internal project identifiers used everywhere (`manage.py fetch
  precious_metals`, the sidebar dropdown value, the schema lookups). They are stable
  API — renaming a key changes every reference.
- **Values:** the config *modules* (not instances) — so `ALL_PROJECTS["project_alpha"].SCHEMA_MAP`
  reads that project's declared schema.
- **Why it matters:** this single dict is the platform's notion of "what projects
  exist." Every service receives it and stays generic *because* the project list is
  data, not code.
- **Trace map:**
  ```
  ALL_PROJECTS
   ├─ SecurityManagement(all_projects=ALL_PROJECTS)   ── access checks per project
   ├─ DataRegistry(all_projects=ALL_PROJECTS)         ── table create for all projects
   ├─ PipelineRunner(all_projects=ALL_PROJECTS)       ── pipeline lookup across projects
   ├─ main_app.py                                     ── sidebar selector + module lookup
   ├─ dash_app/services.py (get_security, …)          ── Dash UI's services
   └─ manage.py                                       ── every CLI command iterates it
  ```

---

# Appendix — Adding vs. removing a project

**To register a new project** (`projects/newthing/`):

```python
from projects.newthing import config as newthing_config   # add import
ALL_PROJECTS = {
    ...,
    "newthing": newthing_config,                          # add entry
}
```

Then `python manage.py validate` (checks the required attributes) and
`python manage.py sync` (creates its tables). It appears in both UIs automatically.

**To unregister** (like `project_beta`): delete its import and its dict entry. The
folder can stay on disk — nothing loads it once it's out of `ALL_PROJECTS`.

**Why this file is the only switchboard:** nothing else enumerates projects by
scanning the filesystem. If it isn't in `ALL_PROJECTS`, it does not exist to the
platform — no sidebar entry, no `sync`, no `validate`, no CLI target.

*Trust the symbol names over the line numbers if the file has moved.*
